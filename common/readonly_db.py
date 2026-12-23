"""Run read-only SQL for MCP tools: statement timeout, result cache, slow-query memo, CSV export.

Each MCP server creates one ReadOnlyDb with its own limits and error messages.
"""

import os
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from datetime import date
from decimal import Decimal

import psycopg
from mcp.server.mcpserver.exceptions import ToolError
from psycopg.rows import dict_row

SLOW_MEMO_SECONDS = 1800    # a query that just timed out is refused for 30 minutes instead of running again


class QueryTooSlow(ToolError):
    """The query hit the statement timeout, now or within the last SLOW_MEMO_SECONDS."""


def to_json(value):
    """Convert types JSON lacks: Decimal -> float, date/datetime -> ISO string."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, date):     # datetime is a subclass of date
        return value.isoformat()
    return value


class ReadOnlyDb:
    """conninfo: function returning psycopg arguments, called for every connection.
    options: extra `-c name=value` server options.
    setup: statements run before each query (not on a cache hit).
    errors: ordered [(exception class or tuple, message)]; `{exc}` in a message is replaced by the original error.
    """

    def __init__(self, conninfo, timeout_ms, cache_size, options="", setup=(), errors=()):
        self.conninfo, self.timeout_ms, self.cache_size = conninfo, timeout_ms, cache_size
        self.options, self.setup, self.errors = options, setup, errors
        self._lock = threading.Lock()   # an HTTP server can run several tools at once
        self._cache = OrderedDict()     # (sql, params, data version) -> rows, LRU
        self._slow = {}                 # (sql, params) -> time.time() of the timeout

    def _connect(self, **kwargs):
        info = dict(self.conninfo())
        info["options"] = (f"-c default_transaction_read_only=on -c statement_timeout={self.timeout_ms} "
                           f"-c lock_timeout=5000 {self.options}").strip()
        return psycopg.connect(**info, **kwargs)

    def _refuse_if_just_timed_out(self, key):
        with self._lock:
            failed_at = self._slow.get(key)
        if failed_at is not None and time.time() - failed_at < SLOW_MEMO_SECONDS:
            raise QueryTooSlow(f"Câu truy vấn y hệt vừa bị ngắt vì quá {self.timeout_ms // 1000} giây "
                               f"({round(time.time() - failed_at)} giây trước) nên không chạy lại.")

    @contextmanager
    def _friendly_errors(self, key):
        """Turn PostgreSQL errors into readable messages and remember queries that timed out."""
        try:
            yield
        except psycopg.errors.QueryCanceled:
            with self._lock:
                self._slow[key] = time.time()
            raise QueryTooSlow(f"Truy vấn quá {self.timeout_ms // 1000} giây nên bị ngắt.") from None
        except psycopg.Error as exc:
            for classes, message in self.errors:
                if isinstance(exc, classes):
                    raise ToolError(message.replace("{exc}", str(exc))) from None
            raise

    def run(self, sql, params=(), version_sql=None):
        """Run one SELECT -> list[dict].

        version_sql: query returning the current data version as `v`. When given, rows are cached and reused until
        that version changes.
        """
        key = (sql, repr(list(params)))
        self._refuse_if_just_timed_out(key)
        version = None
        with self._friendly_errors(key), self._connect(row_factory=dict_row) as conn:
            if version_sql:
                version = conn.execute(version_sql).fetchone()["v"]
                with self._lock:
                    hit = self._cache.get((*key, version))
                    if hit is not None:
                        self._cache.move_to_end((*key, version))
                if hit is not None:
                    return [dict(row) for row in hit]
            for statement in self.setup:
                conn.execute(statement)
            rows = conn.execute(sql, params).fetchall()
        rows = [{k: to_json(v) for k, v in row.items()} for row in rows]
        if version is not None:
            with self._lock:
                self._cache[(*key, version)] = rows
                while len(self._cache) > self.cache_size:
                    self._cache.popitem(last=False)
            return [dict(row) for row in rows]
        return rows

    def export_csv(self, sql, params, path):
        """Write a SELECT to a CSV file (UTF-8 with BOM, so Excel reads accents) through COPY; return the row count.

        Same limits as run(). Rows stream from PostgreSQL to the file and are never all held in memory.
        """
        key = (sql, repr(list(params)))
        self._refuse_if_just_timed_out(key)
        try:
            with self._friendly_errors(key), self._connect() as conn, open(path, "wb") as out:
                for statement in self.setup:
                    conn.execute(statement)
                out.write("\ufeff".encode())
                with conn.cursor() as cur:
                    with cur.copy(f"COPY ({sql}) TO STDOUT WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')",
                                  params) as copy:
                        for chunk in copy:
                            out.write(chunk)
                    return max(cur.rowcount, 0)
        except BaseException:
            if os.path.exists(path):
                os.remove(path)     # never leave a partial file behind
            raise
