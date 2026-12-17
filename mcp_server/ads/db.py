"""Chạy SQL trên PostgreSQL local: chỉ đọc, có giới hạn thời gian, cache kết quả, nhớ câu vừa quá giờ."""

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

from crawler.settings import pg_conninfo

from .catalog import MAX_NAME_MATCHES
from .params import _like

# Client thường hủy yêu cầu sau khoảng 60 giây; ngắt sớm hơn để trả lỗi rõ ràng thay vì treo.
# Đọc được từ biến môi trường để test giả lập câu chậm (vd. ADS_STATEMENT_TIMEOUT_MS=5000).
STATEMENT_TIMEOUT_MS = int(os.environ.get("ADS_STATEMENT_TIMEOUT_MS", "50000"))
CACHE_SIZE = 64           # số kết quả ads_stats giữ trong bộ nhớ (theo lần dựng ad_facts)
SLOW_MEMO_SECONDS = 1800  # câu vừa quá thời gian: gọi lại trong 30 phút thì báo ngay, không chạy lại


def _json(value):
    """Đổi kiểu mà JSON không có: Decimal → float, date/datetime → chuỗi ISO."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, date):  # datetime là lớp con của date
        return value.isoformat()
    return value


class QueryTooSlow(ToolError):
    """Câu SQL bị ngắt vì quá STATEMENT_TIMEOUT_MS, hoặc vừa bị ngắt trong SLOW_MEMO_SECONDS gần đây."""


_lock = threading.Lock()   # server HTTP có thể chạy nhiều tool cùng lúc
_cache = OrderedDict()     # (sql, params, refreshed_at) -> rows; LRU, CACHE_SIZE mục
_slow = {}                 # (sql, params) -> time.time() lần bị ngắt


def _key(sql, params):
    return sql, repr(list(params))


def _conninfo():
    conninfo = pg_conninfo()
    conninfo["options"] = (f"-c default_transaction_read_only=on "
                           f"-c statement_timeout={STATEMENT_TIMEOUT_MS} -c lock_timeout=5000")
    return conninfo


def _refuse_if_just_timed_out(key):
    with _lock:
        failed_at = _slow.get(key)
    if failed_at is not None and time.time() - failed_at < SLOW_MEMO_SECONDS:
        raise QueryTooSlow(f"Câu truy vấn y hệt vừa bị ngắt vì quá {STATEMENT_TIMEOUT_MS // 1000} giây "
                           f"({round(time.time() - failed_at)} giây trước) nên không chạy lại.")


@contextmanager
def _friendly_errors(key):
    """Đổi lỗi PostgreSQL thành thông báo dễ hiểu; câu quá giờ được nhớ để không chạy lại ngay."""
    try:
        yield
    except psycopg.errors.QueryCanceled:
        with _lock:
            _slow[key] = time.time()
        raise QueryTooSlow(f"Truy vấn quá {STATEMENT_TIMEOUT_MS // 1000} giây nên bị ngắt.") from None
    except psycopg.errors.LockNotAvailable:
        raise ToolError("Bảng đang bị khóa, có thể crawler đang nạp dữ liệu. Thử lại sau.") from None
    except psycopg.errors.UndefinedTable:
        raise ToolError("Chưa có bảng ad_facts. Chạy: python scripts/crawl.py --refresh-facts") from None
    except psycopg.OperationalError as exc:
        raise ToolError(f"Không kết nối được PostgreSQL local: {exc}") from None


def run(sql, params=(), cache=False):
    """Chạy một câu SELECT, trả danh sách dict. Lỗi kết nối/timeout được đổi thành thông báo dễ hiểu.

    cache=True: dùng lại kết quả của đúng câu này nếu ad_facts chưa dựng lại (theo ad_facts_refresh).
    Câu vừa bị ngắt vì quá giờ thì gọi lại trong SLOW_MEMO_SECONDS bị từ chối ngay, không chạy lại.
    """
    key = _key(sql, params)
    _refuse_if_just_timed_out(key)
    version = None
    with _friendly_errors(key):
        with psycopg.connect(**_conninfo(), row_factory=dict_row) as conn:
            if cache:
                version = conn.execute("SELECT MAX(refreshed_at) AS v FROM ad_facts_refresh").fetchone()["v"]
                with _lock:
                    hit = _cache.get((*key, version))
                    if hit is not None:
                        _cache.move_to_end((*key, version))
                if hit is not None:
                    return [dict(row) for row in hit]
            conn.execute("SET work_mem = '128MB'")
            conn.execute("SET max_parallel_workers_per_gather = 8")
            rows = conn.execute(sql, params).fetchall()
    rows = [{k: _json(v) for k, v in row.items()} for row in rows]
    if cache and version is not None:
        with _lock:
            _cache[(*key, version)] = rows
            while len(_cache) > CACHE_SIZE:
                _cache.popitem(last=False)
        return [dict(row) for row in rows]
    return rows


def export_csv(sql, params, path):
    """Ghi kết quả một câu SELECT ra file CSV (UTF-8 có BOM để Excel đọc đúng dấu) bằng COPY, trả số dòng.

    Cùng điều kiện với run(): kết nối chỉ đọc, ngắt sau STATEMENT_TIMEOUT_MS, câu vừa quá giờ không chạy lại.
    Dữ liệu chảy thẳng từ PostgreSQL vào file, không giữ cả kết quả trong bộ nhớ.
    """
    key = _key(sql, params)
    _refuse_if_just_timed_out(key)
    try:
        with _friendly_errors(key), psycopg.connect(**_conninfo()) as conn, open(path, "wb") as out:
            conn.execute("SET work_mem = '128MB'")
            conn.execute("SET max_parallel_workers_per_gather = 8")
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


READ_TABLES = ("ad_facts", "ad_facts_refresh", "advertisers", "creatives", "crawl_log")


def access():
    """Tài khoản MCP đang dùng và nó có quyền ghi vào bảng nào không (nên là ads_reader, không ghi được)."""
    row = run("SELECT current_user AS db_user, COALESCE(array_agg(t) FILTER (WHERE has_table_privilege("
              "current_user, t, 'INSERT, UPDATE, DELETE, TRUNCATE')), '{}') AS writable "
              "FROM unnest(%s::text[]) AS t", [list(READ_TABLES)])[0]
    return {"db_user": row["db_user"], "read_only": not row["writable"], "writable_tables": row["writable"]}


def _ensure_facts():
    if not run("SELECT 1 FROM ad_facts_refresh"):
        raise ToolError("Chưa dựng bảng ad_facts. Chạy: python scripts/crawl.py --refresh-facts")


def _resolve_advertisers(name):
    """Tên → danh sách (id, tên) nhà quảng cáo khớp; quá nhiều thì yêu cầu hỏi cụ thể hơn."""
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
