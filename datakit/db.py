"""Chạy SQL cho tool MCP: chỉ đọc, giới hạn thời gian, cache theo lần nạp, nhớ câu vừa quá giờ.

Kết nối: MCP_PG* nếu có (tài khoản chỉ đọc, vd. ads_reader), không thì PG*. Trong container compose truyền PG*.
"""

import os
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from datetime import date
from decimal import Decimal

from mcp.server.mcpserver.exceptions import ToolError

from .load import q, schema_name
from .settings import load_env, pg_conninfo

STATEMENT_TIMEOUT_MS = int(os.environ.get("DATAKIT_STATEMENT_TIMEOUT_MS", "45000"))
CACHE_SIZE = 128
SLOW_MEMO_SECONDS = 1800


class QueryTooSlow(ToolError):
    """Câu SQL bị ngắt vì quá STATEMENT_TIMEOUT_MS (hoặc vừa bị ngắt gần đây)."""


_lock = threading.Lock()
_cache = OrderedDict()
_slow = {}


def _json(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


def conninfo():
    load_env()
    return pg_conninfo("MCP_PG" if os.environ.get("MCP_PGUSER") else "PG")


def _read_only_conninfo():
    info = conninfo()
    info["options"] = (f"-c default_transaction_read_only=on -c statement_timeout={STATEMENT_TIMEOUT_MS} "
                       "-c lock_timeout=5000 -c work_mem=64MB -c TimeZone=UTC")
    return info


def _refuse_if_just_timed_out(key):
    with _lock:
        failed_at = _slow.get(key)
    if failed_at is not None and time.time() - failed_at < SLOW_MEMO_SECONDS:
        raise QueryTooSlow(f"Câu y hệt vừa bị ngắt vì quá {STATEMENT_TIMEOUT_MS // 1000} giây "
                           f"({round(time.time() - failed_at)} giây trước) nên không chạy lại.")


@contextmanager
def _friendly_errors(dataset, key):
    """Đổi lỗi PostgreSQL thành thông báo dễ hiểu; câu quá giờ được nhớ để không chạy lại ngay."""
    import psycopg

    try:
        yield
    except psycopg.errors.QueryCanceled:
        with _lock:
            _slow[key] = time.time()
        raise QueryTooSlow(f"Truy vấn quá {STATEMENT_TIMEOUT_MS // 1000} giây nên bị ngắt.") from None
    except psycopg.errors.LockNotAvailable:
        raise ToolError("Bảng đang bị khóa, có thể đang nạp dữ liệu. Thử lại sau.") from None
    except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
        raise ToolError(f"Chưa nạp dataset '{dataset}'. Chạy: python -m datakit load {dataset}") from None
    except psycopg.errors.InsufficientPrivilege:
        raise ToolError(f"Tài khoản database chưa được cấp quyền đọc dataset '{dataset}'. "
                        f"Chạy lại: python -m datakit load {dataset} (bước nạp cấp quyền đọc).") from None
    except psycopg.OperationalError as exc:
        raise ToolError(f"Không kết nối được PostgreSQL: {exc}") from None


def run(dataset, sql, params=(), cache=False):
    """Chạy một câu SELECT → list[dict]. cache=True: dùng lại kết quả nếu chưa có lần nạp mới."""
    import psycopg
    from psycopg.rows import dict_row

    key = (sql, repr(list(params)))
    _refuse_if_just_timed_out(key)
    version = None
    with _friendly_errors(dataset, key):
        with psycopg.connect(**_read_only_conninfo(), row_factory=dict_row) as conn:
            if cache:
                version = conn.execute(f"SELECT MAX(load_id) AS v FROM {q(schema_name(dataset))}.load_log "
                                       "WHERE status = 'success'").fetchone()["v"]
                with _lock:
                    hit = _cache.get((*key, version))
                    if hit is not None:
                        _cache.move_to_end((*key, version))
                if hit is not None:
                    return [dict(r) for r in hit]
            rows = conn.execute(sql, params).fetchall()
    rows = [{k: _json(v) for k, v in r.items()} for r in rows]
    if cache and version is not None:
        with _lock:
            _cache[(*key, version)] = rows
            while len(_cache) > CACHE_SIZE:
                _cache.popitem(last=False)
        return [dict(r) for r in rows]
    return rows


def export_csv(dataset, sql, params, path):
    """Ghi kết quả một câu SELECT ra file CSV (UTF-8 có BOM để Excel đọc đúng dấu) bằng COPY, trả số dòng.

    Cùng điều kiện với run(): kết nối chỉ đọc, ngắt sau STATEMENT_TIMEOUT_MS, câu vừa quá giờ không chạy lại.
    Dữ liệu chảy thẳng từ PostgreSQL vào file, không giữ cả kết quả trong bộ nhớ.
    """
    import psycopg

    key = (sql, repr(list(params)))
    _refuse_if_just_timed_out(key)
    try:
        with _friendly_errors(dataset, key), psycopg.connect(**_read_only_conninfo()) as conn, \
                open(path, "wb") as out:
            out.write("\ufeff".encode())
            with conn.cursor() as cur:
                with cur.copy(f"COPY ({sql}) TO STDOUT WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')",
                              params) as copy:
                    for chunk in copy:
                        out.write(chunk)
                return max(cur.rowcount, 0)
    except BaseException:
        if os.path.exists(path):
            os.remove(path)  # không để lại file dở dang
        raise
