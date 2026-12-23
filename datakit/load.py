"""Load a Parquet snapshot into PostgreSQL, one schema ds_<dataset> per dataset.

Per entity: COPY into a temporary table -> check keys (NULL, or duplicates with different values = stop, never pick one)
-> UPSERT by key (fetched columns overwrite, NULL included). --replace drops the old tables first (columns changed in
the model, or rows gone from the source must disappear). Every load writes a load_log row: running -> success/failed.
"""

import io
import json
import time
from pathlib import Path

from . import snapshot as snap
from .conditions import PG_TYPES
from .naming import q, schema_name, table_sql

LOADED_AT = "_loaded_at"


class DataConflict(RuntimeError):
    """One key has several different rows in the snapshot, or a NULL key."""


class SchemaDrift(RuntimeError):
    """The table exists in the database with columns that differ from model.yaml."""


def create_table_sql(dataset, entity, ent):
    cols = [f"{q(c)} {PG_TYPES[t]}{' NOT NULL' if c in ent.key_columns else ''}" for c, t in ent.columns.items()]
    cols.append(f"{q(LOADED_AT)} timestamptz NOT NULL DEFAULT now()")
    return (f"CREATE TABLE IF NOT EXISTS {table_sql(dataset, entity)} (\n    " + ",\n    ".join(cols)
            + f",\n    PRIMARY KEY ({_key_list(ent)})\n)")


def _key_list(ent):
    return ", ".join(q(c) for c in ent.key_columns)


def staging_name(entity):
    return q(f"stg_{entity}")


def staging_sql(entity, ent):
    cols = ", ".join(f"{q(c)} {PG_TYPES[t]}" for c, t in ent.columns.items())
    return f"CREATE TEMP TABLE {staging_name(entity)} ({cols}) ON COMMIT DROP"


def check_sql(entity, ent):
    """-> (rows, NULL keys, keys with several different sets of values)."""
    row = "ROW(" + ", ".join(q(c) for c in ent.columns) + ")"
    stg, key = staging_name(entity), _key_list(ent)
    any_null = " OR ".join(f"{q(c)} IS NULL" for c in ent.key_columns)
    return (f"SELECT (SELECT COUNT(*) FROM {stg}), "
            f"(SELECT COUNT(*) FROM {stg} WHERE {any_null}), "
            f"(SELECT COUNT(*) FROM (SELECT {key} FROM {stg} WHERE NOT ({any_null}) "
            f"GROUP BY {key} HAVING COUNT(DISTINCT {row}) > 1) c)")


def _literal(text):
    return "'" + text.replace("'", "''") + "'"


def upsert_sql(dataset, entity, ent, null_strings=()):
    """null_strings: source strings that stand for NULL (source.yaml), turned into NULL in text columns."""
    cols = ", ".join(q(c) for c in ent.columns)
    nulls = ", ".join(_literal(s) for s in null_strings)
    values = ", ".join(f"CASE WHEN {q(c)} IN ({nulls}) THEN NULL ELSE {q(c)} END" if nulls and t == "text" else q(c)
                       for c, t in ent.columns.items())
    updates = [f"{q(c)} = EXCLUDED.{q(c)}" for c in ent.columns if c not in ent.key_columns]
    updates.append(f"{q(LOADED_AT)} = now()")
    return (f"INSERT INTO {table_sql(dataset, entity)} ({cols}) SELECT DISTINCT {values} FROM {staging_name(entity)} "
            f"ON CONFLICT ({_key_list(ent)}) DO UPDATE SET " + ", ".join(updates))


def index_sqls(dataset, model):
    """Indexes on foreign keys (joins) and on time dimension columns (date filters)."""
    wanted = [(r.from_entity, r.from_column) for r in model.relationships]
    wanted += [(d.entity, d.column) for d in model.dimensions.values() if d.type == "time"]
    out = []
    for entity, col in dict.fromkeys(wanted):
        out.append(f"CREATE INDEX IF NOT EXISTS {q(f'{entity}_{col}_idx')} ON {table_sql(dataset, entity)} ({q(col)})")
    return out


def orphan_sql(dataset, model, rel):
    """Rows whose foreign key points to a missing row (tables downloaded at different times, or incomplete data)."""
    target = model.entities[rel.to]
    return (f"SELECT COUNT(*) FROM {table_sql(dataset, rel.from_entity)} a WHERE a.{q(rel.from_column)} IS NOT NULL "
            f"AND NOT EXISTS (SELECT 1 FROM {table_sql(dataset, rel.to)} b "
            f"WHERE b.{q(target.key_columns[0])} = a.{q(rel.from_column)})")


def log_ddl(dataset):
    return f"""CREATE TABLE IF NOT EXISTS {table_sql(dataset, 'load_log')} (
    load_id BIGSERIAL PRIMARY KEY,
    snapshot TEXT NOT NULL,
    mode TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running', 'success', 'failed')),
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    source_created_at TIMESTAMPTZ,
    rows JSONB,
    orphans JSONB,
    error_message TEXT
)"""


def grant_sqls(dataset, model, role):
    """Read-only rights for the MCP role: schema and all tables of the dataset (granted after every load, because
    --replace recreates the tables).
    """
    schema = q(schema_name(dataset))
    tables = ", ".join(table_sql(dataset, t) for t in [*model.entities, "load_log"])
    return [f"GRANT USAGE ON SCHEMA {schema} TO {q(role)}", f"GRANT SELECT ON {tables} TO {q(role)}"]


def reader_role():
    """Read-only MCP role: DATAKIT_READER_ROLE, else MCP_PGUSER (e.g. ads_reader)."""
    import os

    from common.settings import load_env

    load_env()
    return os.environ.get("DATAKIT_READER_ROLE") or os.environ.get("MCP_PGUSER")


def batch_to_csv(batch):
    """pyarrow.RecordBatch -> CSV for COPY: values quoted, NULL empty without quotes (so it differs from '')."""
    import pyarrow.csv as pacsv

    buffer = io.BytesIO()
    pacsv.write_csv(batch, buffer, write_options=pacsv.WriteOptions(include_header=False,
                                                                     quoting_style="all_valid"))
    return buffer.getvalue()


def _existing_columns(cur, dataset, entity):
    cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = %s AND table_name = %s "
                "ORDER BY ordinal_position", (schema_name(dataset), entity))
    return [r[0] for r in cur.fetchall()]


def _load_entity(cur, dataset, entity, ent, parquet_path, null_strings=()):
    import pyarrow.parquet as pq

    existing = _existing_columns(cur, dataset, entity)
    expected = [*ent.columns, LOADED_AT]
    if existing and existing != expected:
        raise SchemaDrift(f"bảng {schema_name(dataset)}.{entity} có cột {existing}, model cần {expected}; "
                          "nạp lại với --replace")
    cur.execute(create_table_sql(dataset, entity, ent))
    cur.execute(staging_sql(entity, ent))
    cols = ", ".join(q(c) for c in ent.columns)
    with cur.copy(f"COPY {staging_name(entity)} ({cols}) FROM STDIN (FORMAT csv)") as copy:
        for batch in pq.ParquetFile(parquet_path).iter_batches(batch_size=50_000, columns=list(ent.columns)):
            copy.write(batch_to_csv(batch))
    cur.execute(check_sql(entity, ent))
    total, null_keys, conflicts = cur.fetchone()
    if null_keys or conflicts:
        raise DataConflict(f"{entity}: {null_keys} dòng khóa NULL, {conflicts} khóa có nhiều dòng khác nhau; "
                           "không tự chọn dòng nào, kiểm tra nguồn")
    cur.execute(upsert_sql(dataset, entity, ent, null_strings))
    return {"snapshot_rows": total, "upserted": cur.rowcount}


def load(dataset, model, snapshot_dir, conninfo, replace=False, progress=print, null_strings=()):
    """Load one snapshot. Data is loaded in one transaction: if anything fails, no table changes."""
    import psycopg

    snapshot_dir = Path(snapshot_dir)
    manifest = snap.read_manifest(snapshot_dir)
    errors = snap.check_manifest(manifest, model)
    if errors:
        raise SchemaDrift("; ".join(errors))
    schema = q(schema_name(dataset))
    with psycopg.connect(**conninfo, autocommit=True) as log_conn:
        log_conn.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        log_conn.execute(log_ddl(dataset))
        load_id = log_conn.execute(
            f"INSERT INTO {table_sql(dataset, 'load_log')} (snapshot, mode, status, source_created_at) "
            "VALUES (%s, %s, 'running', %s) RETURNING load_id",
            (snapshot_dir.name, "replace" if replace else "upsert", manifest["snapshot_at"])).fetchone()[0]
        started = time.perf_counter()
        try:
            rows, orphans = {}, {}
            with psycopg.connect(**conninfo) as conn, conn.cursor() as cur:
                if replace:
                    for entity in model.entities:
                        cur.execute(f"DROP TABLE IF EXISTS {table_sql(dataset, entity)} CASCADE")
                for entity, ent in model.entities.items():
                    progress(f"  nạp {entity} ...")
                    rows[entity] = _load_entity(cur, dataset, entity, ent, snapshot_dir / f"{entity}.parquet",
                                                null_strings)
                    progress(f"    {rows[entity]['snapshot_rows']:,} dòng snapshot, "
                             f"{rows[entity]['upserted']:,} dòng ghi")
                for sql in index_sqls(dataset, model):
                    cur.execute(sql)
                for rel in model.relationships:
                    cur.execute(orphan_sql(dataset, model, rel))
                    orphans[f"{rel.from_} → {rel.to}"] = cur.fetchone()[0]
                for entity in model.entities:
                    cur.execute(f"ANALYZE {table_sql(dataset, entity)}")
            log_conn.execute(
                f"UPDATE {table_sql(dataset, 'load_log')} SET status = 'success', finished_at = now(), "
                "rows = %s, orphans = %s WHERE load_id = %s", (json.dumps(rows), json.dumps(orphans), load_id))
            role = reader_role()
            granted = None
            if role and log_conn.execute("SELECT current_user <> %s AND EXISTS (SELECT 1 FROM pg_roles "
                                         "WHERE rolname = %s)", (role, role)).fetchone()[0]:
                for sql in grant_sqls(dataset, model, role):
                    log_conn.execute(sql)
                granted = role
                progress(f"  cấp quyền chỉ đọc cho {role}")
        except BaseException as exc:
            log_conn.execute(
                f"UPDATE {table_sql(dataset, 'load_log')} SET status = 'failed', finished_at = now(), "
                "error_message = %s WHERE load_id = %s", (f"{type(exc).__name__}: {exc}"[:2000], load_id))
            raise
    return {"load_id": load_id, "rows": rows, "orphans": orphans, "granted": granted,
            "seconds": round(time.perf_counter() - started, 1)}
