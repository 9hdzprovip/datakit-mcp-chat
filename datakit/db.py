"""Database access for the MCP tools: read-only runner settings, one runner per dataset.

Connects with MCP_PG* when set (read-only role), otherwise PG*. In the containers, compose sets PG*.
Tests replace `run` and `export_csv`, so tools must call them through this module.
"""

import os
from functools import lru_cache

import psycopg

from common.readonly_db import QueryTooSlow, ReadOnlyDb  # noqa: F401  (tools use db.QueryTooSlow)
from common.settings import load_env, pg_conninfo

from .naming import table_sql

STATEMENT_TIMEOUT_MS = int(os.environ.get("DATAKIT_STATEMENT_TIMEOUT_MS", "45000"))
CACHE_SIZE = 128


def conninfo():
    load_env()
    return pg_conninfo("MCP_PG" if os.environ.get("MCP_PGUSER") else "PG")


@lru_cache(maxsize=None)
def reader(dataset):
    load = f"python -m datakit load {dataset}"
    return ReadOnlyDb(
        lambda: conninfo(), STATEMENT_TIMEOUT_MS, CACHE_SIZE, options="-c work_mem=64MB -c TimeZone=UTC",
        errors=[
            (psycopg.errors.LockNotAvailable, "Bảng đang bị khóa, có thể đang nạp dữ liệu. Thử lại sau."),
            ((psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName),
             f"Chưa nạp dataset '{dataset}'. Chạy: {load}"),
            (psycopg.errors.InsufficientPrivilege,
             f"Tài khoản database chưa được cấp quyền đọc dataset '{dataset}'. "
             f"Chạy lại: {load} (bước nạp cấp quyền đọc)."),
            (psycopg.OperationalError, "Không kết nối được PostgreSQL: {exc}"),
        ])


def run(dataset, sql, params=(), cache=False):
    """Run one SELECT -> list[dict]. cache=True reuses the rows until the dataset is loaded again."""
    version_sql = (f"SELECT MAX(load_id) AS v FROM {table_sql(dataset, 'load_log')} WHERE status = 'success'"
                   if cache else None)
    return reader(dataset).run(sql, params, version_sql)


def export_csv(dataset, sql, params, path):
    return reader(dataset).export_csv(sql, params, path)
