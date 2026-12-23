"""Settings of the engine (nothing dataset-specific): data folder, BigQuery billing project, read-only sessions."""

import os

from common.settings import BQ_PROJECT, ROOT, load_env, pg_conninfo

from .naming import schema_name

DATA = ROOT / "data" / "datakit"         # Parquet snapshots (gitignored with data/)


def bq_project():
    """Project that pays for BigQuery calls (not the project that holds the source data)."""
    load_env()
    return os.environ.get("DATAKIT_BQ_PROJECT") or BQ_PROJECT


def readonly_conninfo(dataset, timeout=60):
    """Read-only session on the dataset schema (`sql` command, answer_sql when grading): PostgreSQL rejects writes,
    and search_path allows bare table names."""
    info = pg_conninfo()
    info["options"] = (f"-c default_transaction_read_only=on -c statement_timeout={int(timeout * 1000)} "
                       f"-c search_path={schema_name(dataset)} -c TimeZone=UTC")
    return info
