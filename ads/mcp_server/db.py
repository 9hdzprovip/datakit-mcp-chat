"""Database access for the ads tools: read-only runner settings and small lookups.

Tests replace `run` and `export_csv`, so tools must call them through this module.
"""

import os

import psycopg
from mcp.server.mcpserver.exceptions import ToolError

from common.readonly_db import QueryTooSlow, ReadOnlyDb  # noqa: F401  (tools use db.QueryTooSlow)
from common.settings import pg_conninfo

from .catalog import MAX_NAME_MATCHES
from .params import _like

# MCP clients usually give up after about 60 seconds; stop earlier to return a clear error instead of hanging.
# Set ADS_STATEMENT_TIMEOUT_MS=5000 to simulate slow queries.
STATEMENT_TIMEOUT_MS = int(os.environ.get("ADS_STATEMENT_TIMEOUT_MS", "50000"))
CACHE_SIZE = 64
FACTS_VERSION_SQL = "SELECT MAX(refreshed_at) AS v FROM ad_facts_refresh"   # changes when ad_facts is rebuilt
REFRESH_FACTS = "python -m scripts.ads.crawl --refresh-facts"

reader = ReadOnlyDb(
    pg_conninfo, STATEMENT_TIMEOUT_MS, CACHE_SIZE,
    setup=("SET work_mem = '128MB'", "SET max_parallel_workers_per_gather = 8"),
    errors=[
        (psycopg.errors.LockNotAvailable, "Bảng đang bị khóa, có thể crawler đang nạp dữ liệu. Thử lại sau."),
        (psycopg.errors.UndefinedTable, f"Chưa có bảng ad_facts. Chạy: {REFRESH_FACTS}"),
        (psycopg.OperationalError, "Không kết nối được PostgreSQL local: {exc}"),
    ])


def run(sql, params=(), cache=False):
    """Run one SELECT -> list[dict]. cache=True reuses the rows until ad_facts is rebuilt."""
    return reader.run(sql, params, FACTS_VERSION_SQL if cache else None)


def export_csv(sql, params, path):
    return reader.export_csv(sql, params, path)


READ_TABLES = ("ad_facts", "ad_facts_refresh", "advertisers", "creatives", "crawl_log")


def access():
    """Database user of the MCP server and the tables it can write (it should be ads_reader, which can write none)."""
    row = run("SELECT current_user AS db_user, COALESCE(array_agg(t) FILTER (WHERE has_table_privilege("
              "current_user, t, 'INSERT, UPDATE, DELETE, TRUNCATE')), '{}') AS writable "
              "FROM unnest(%s::text[]) AS t", [list(READ_TABLES)])[0]
    return {"db_user": row["db_user"], "read_only": not row["writable"], "writable_tables": row["writable"]}


def _ensure_facts():
    if not run("SELECT 1 FROM ad_facts_refresh"):
        raise ToolError("Chưa dựng bảng ad_facts. Chạy: " + REFRESH_FACTS)


def _resolve_advertisers(name):
    """Name -> matching advertisers [{advertiser_id, advertiser_name}]; too many matches: ask for a longer name."""
    pattern = _like(name)
    rows = run("SELECT advertiser_id, advertiser_name FROM advertisers "
               "WHERE advertiser_name ILIKE %s OR advertiser_legal_name ILIKE %s "
               "ORDER BY advertiser_name LIMIT %s", [pattern, pattern, MAX_NAME_MATCHES + 1])
    if len(rows) > MAX_NAME_MATCHES:
        raise ToolError(f"Tên '{name}' khớp hơn {MAX_NAME_MATCHES} nhà quảng cáo. Dùng tên cụ thể hơn, hoặc "
                        "ads_lookup(what='advertisers') để xem danh sách rồi lọc theo advertiser_id.")
    return rows


def _names(ids):
    if not ids:
        return {}
    rows = run("SELECT advertiser_id, advertiser_name FROM advertisers WHERE advertiser_id = ANY(%s)", [list(ids)])
    return {r["advertiser_id"]: r["advertiser_name"] for r in rows}
