"""Load the full scope from the Parquet snapshot: COPY into a staging table, check with SQL, then bulk UPSERT.

Conflicts are checked in PostgreSQL because 43.5 million rows do not fit in Python's memory.
"""

import glob
import io
import os
import shutil
import subprocess
import sys
from pathlib import Path

from ads.crawler.load import TARGETS, upsert_sql
from common.settings import pg_conninfo
from ads.crawler.transform import DataConflict

URL_PREFIX = "https://adstransparency.google.com/advertiser/"

# Column order must match ads.crawler.snapshot.SNAPSHOT_COLUMNS; names follow the target tables.
STAGING_DDL = """
CREATE UNLOGGED TABLE stg_scope (
    advertiser_id TEXT, advertiser_name TEXT, advertiser_legal_name TEXT,
    advertiser_location TEXT, verification_status TEXT,
    creative_id TEXT, creative_page_url_override TEXT, ad_format TEXT, topic TEXT,
    is_funded_by_google_ad_grants BOOLEAN, ad_funded_by TEXT,
    region_code TEXT, first_shown DATE, last_shown DATE,
    times_shown_start_date DATE, times_shown_end_date DATE, times_shown_availability_date DATE,
    times_shown_lower_bound BIGINT, times_shown_upper_bound BIGINT,
    dates_valid BOOLEAN, invalid_raw_dates TEXT
)
"""

_TEXT_COLS = ("advertiser_id", "advertiser_name", "advertiser_legal_name", "advertiser_location",
              "verification_status", "creative_id", "ad_format", "topic", "ad_funded_by", "region_code")
_OTHER_COLS = ("is_funded_by_google_ad_grants", "first_shown", "last_shown", "times_shown_start_date",
               "times_shown_end_date", "times_shown_availability_date",
               "times_shown_lower_bound", "times_shown_upper_bound")

# Rebuild the full URL (see sql/snapshot_scope.sql): NULL = standard pattern, '' = no URL in the source.
_URL_EXPR = (
    "CASE WHEN creative_page_url_override IS NULL "
    f"THEN NULLIF(TRIM('{URL_PREFIX}' || advertiser_id || '/creative/' || creative_id), '') "
    "ELSE NULLIF(TRIM(creative_page_url_override), '') END AS creative_page_url"
)

# Valid rows: main dates parse and all 3 keys are present; empty strings count as NULL (like transform.clean).
OK_VIEW = (
    "CREATE TEMP VIEW stg_ok AS SELECT * FROM (SELECT "
    + ", ".join(f"NULLIF(TRIM({c}), '') AS {c}" for c in _TEXT_COLS) + ", "
    + _URL_EXPR + ", "
    + ", ".join(_OTHER_COLS)
    + " FROM stg_scope WHERE dates_valid) s "
    "WHERE creative_id IS NOT NULL AND advertiser_id IS NOT NULL AND region_code IS NOT NULL"
)

STATS_SQL = """
SELECT COUNT(*),
       COUNT(*) FILTER (WHERE NOT dates_valid),
       COUNT(*) FILTER (WHERE dates_valid AND invalid_raw_dates IS NOT NULL),
       COUNT(*) FILTER (WHERE dates_valid AND (NULLIF(TRIM(creative_id), '') IS NULL
                                           OR NULLIF(TRIM(advertiser_id), '') IS NULL
                                           OR NULLIF(TRIM(region_code), '') IS NULL)),
       COUNT(*) FILTER (WHERE creative_page_url_override IS NOT NULL
                          AND TRIM(creative_page_url_override) <> '')
FROM stg_scope
"""

# Quality warnings: counted and logged, rows are kept (week 1 measured 0 cases).
WARNINGS_SQL = """
SELECT COUNT(*) FILTER (WHERE first_shown > last_shown),
       COUNT(*) FILTER (WHERE times_shown_lower_bound > times_shown_upper_bound),
       COUNT(*) FILTER (WHERE times_shown_lower_bound < 0 OR times_shown_upper_bound < 0),
       COUNT(*) FILTER (WHERE times_shown_lower_bound IS NULL OR times_shown_upper_bound IS NULL)
FROM stg_ok
"""


def conflict_sql(cols, key):
    """Number of keys with more than one distinct set of values."""
    values = [c for c in cols if c not in key]
    return (f"SELECT COUNT(*) FROM (SELECT 1 FROM stg_ok GROUP BY {', '.join(key)} "
            f"HAVING COUNT(DISTINCT ROW({', '.join(values)})::text) > 1) x")


SECONDARY_INDEXES_SQL = """
SELECT i.indexrelid::regclass::text, pg_get_indexdef(i.indexrelid)
FROM pg_index i
JOIN pg_class t ON t.oid = i.indrelid
WHERE t.relname = ANY(%s) AND t.relnamespace = 'public'::regnamespace
  AND NOT EXISTS (SELECT 1 FROM pg_constraint c WHERE c.conindid = i.indexrelid)
"""


def batch_to_csv(batch):
    """pyarrow.RecordBatch -> CSV for COPY: values are quoted, NULL is empty without quotes."""
    import pyarrow.csv as pacsv

    buffer = io.BytesIO()
    pacsv.write_csv(batch, buffer, write_options=pacsv.WriteOptions(
        include_header=False, quoting_style="all_valid"))
    return buffer.getvalue()


COPY_COMMAND = r"\copy stg_scope FROM STDIN WITH (FORMAT csv)"
DOCKER_CONTAINER = "dac-postgres"  # container name in compose.yaml


def find_psql():
    """Find psql for COPY -> (base command, uses_docker) or None.

    Order: PSQL_CMD variable, psql on PATH, the PostgreSQL install on Windows, then psql inside the project's
    Docker container.
    """
    custom = os.environ.get("PSQL_CMD")
    if custom:
        parts = custom.split()
        return parts, parts[0] == "docker"
    found = shutil.which("psql")
    if not found:
        installed = sorted(glob.glob(r"C:\Program Files\PostgreSQL\*\bin\psql.exe"),
                           key=lambda p: int(Path(p).parts[-3]) if Path(p).parts[-3].isdigit() else 0)
        found = installed[-1] if installed else None
    if found:
        return [found], False
    if shutil.which("docker"):
        try:
            names = subprocess.run(["docker", "ps", "--format", "{{.Names}}"], capture_output=True,
                                   text=True, timeout=20).stdout.split()
        except (OSError, subprocess.TimeoutExpired):
            names = []
        if DOCKER_CONTAINER in names:
            return ["docker", "exec", "-i", DOCKER_CONTAINER, "psql"], True
    return None


def psql_args(base, conninfo, via_docker):
    """Arguments for psql \\copy. Inside the container it uses the local socket, so no host/port."""
    args = list(base)
    if not via_docker:
        args += ["-h", conninfo["host"], "-p", str(conninfo["port"])]
    return args + ["-U", conninfo["user"], "-d", conninfo["dbname"],
                   "-v", "ON_ERROR_STOP=1", "-q", "-c", COPY_COMMAND]


def copy_to_staging(conn, batches, progress=None):
    """COPY into stg_scope (UNLOGGED: no WAL, but it survives if the process is interrupted).

    Prefer psql (written in C): it holds about 150,000 rows/s. COPY through psycopg on Windows slows down (from about
    110,000 to under 10,000 rows/s after a few million rows), so it is only the fallback.
    """
    conn.execute("DROP TABLE IF EXISTS stg_scope")
    conn.execute(STAGING_DDL)
    total = 0
    psql = find_psql()
    if psql is None:
        print("  Không tìm thấy psql, dùng psycopg (chậm hơn nhiều)", file=sys.stderr, flush=True)
        with conn.cursor() as cur, cur.copy("COPY stg_scope FROM STDIN (FORMAT csv)") as copy:
            for batch in batches:
                copy.write(batch_to_csv(batch))
                total += batch.num_rows
                if progress:
                    progress(total)
        return total

    base, via_docker = psql
    info = pg_conninfo()
    env = {**os.environ, "PGPASSWORD": info["password"]}
    proc = subprocess.Popen(psql_args(base, info, via_docker), stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env)
    try:
        for batch in batches:
            proc.stdin.write(batch_to_csv(batch))
            total += batch.num_rows
            if progress:
                progress(total)
        proc.stdin.close()
    except BrokenPipeError:
        pass  # psql already exited with an error; its message is read below
    error = proc.stderr.read().decode("utf-8", errors="replace")
    if proc.wait() != 0:
        raise RuntimeError(f"psql \\copy thất bại: {error.strip()[:500]}")
    return total


def load_from_staging(conn):
    """Check stg_scope, then UPSERT from it. Returns statistics; raises DataConflict on conflicting rows."""
    conn.execute("SET work_mem = '256MB'")
    conn.execute("SET maintenance_work_mem = '1GB'")
    conn.execute(OK_VIEW)
    rows_source, invalid_main, invalid_optional, missing_id, url_overrides = conn.execute(STATS_SQL).fetchone()
    stats = {"rows_source": rows_source, "invalid_main_dates": invalid_main,
             "invalid_optional_dates": invalid_optional, "missing_id_rows": missing_id,
             "rows_invalid": invalid_main + missing_id, "url_not_matching_pattern": url_overrides,
             "bytes_billed": 0}
    first_after_last, lower_above_upper, negative_bounds, missing_bounds = conn.execute(WARNINGS_SQL).fetchone()
    stats["warnings"] = {"first_after_last": first_after_last, "lower_above_upper": lower_above_upper,
                         "negative_bounds": negative_bounds, "missing_bounds": missing_bounds}

    conflicts = {table: conn.execute(conflict_sql(cols, key)).fetchone()[0]
                 for table, cols, key, _ in TARGETS}
    stats["conflicts"] = conflicts
    if any(conflicts.values()):
        raise DataConflict(f"Khóa có nhiều bản ghi khác nhau: {conflicts}")

    with conn.transaction():
        indexes = conn.execute(SECONDARY_INDEXES_SQL, ([t for t, *_ in TARGETS],)).fetchall()
        for name, _ in indexes:
            conn.execute(f"DROP INDEX {name}")
        for table, cols, key, touch in TARGETS:
            source = f"SELECT DISTINCT {', '.join(cols)} FROM stg_ok"
            stats[f"upserted_{table}"] = conn.execute(upsert_sql(table, cols, key, touch, source)).rowcount
        for _, definition in indexes:
            conn.execute(definition)
    stats["rows_loaded"] = stats["upserted_creative_regions"]
    stats["recreated_indexes"] = [name for name, _ in indexes]
    for table, *_ in TARGETS:
        conn.execute(f"ANALYZE {table}")
    conn.execute("DROP VIEW stg_ok")
    conn.execute("DROP TABLE stg_scope")
    return stats
