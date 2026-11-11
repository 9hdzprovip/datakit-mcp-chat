"""MCP DAC Ads: trả lời câu hỏi nghiệp vụ (Q01–Q15) từ PostgreSQL local.

Chạy qua stdio (Claude Desktop, MCP Inspector) hoặc `--http` (Streamable HTTP tại /mcp, cho LibreChat).

Chỉ đọc: kết nối đặt `default_transaction_read_only` và `statement_timeout`, nên tool không thể
ghi hay treo database. Không gọi BigQuery. Phạm vi cố định như crawl v1: DE/FR/ES, tháng 10/2026,
tức bản ghi vùng có `first_shown`–`last_shown` giao với kỳ (giống `sql/source_scope.sql`).

Cấu hình kết nối lấy từ `.env` (xem crawler/settings.py), nên Claude Desktop không cần truyền mật khẩu.
Không dùng print() trong file này: stdout là kênh giao thức của stdio.
"""

import os
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from crawler.settings import pg_conninfo  # noqa: E402

REGIONS = ("DE", "FR", "ES")
PERIOD = (date(2026, 10, 1), date(2026, 10, 31))
SCOPE_NOTE = "Phạm vi: DE/FR/ES, bản ghi vùng có thời gian quảng cáo giao với 01–31/10/2026."
# Claude Desktop hủy yêu cầu sau khoảng 60 giây; ngắt sớm hơn để trả lỗi rõ ràng thay vì treo.
STATEMENT_TIMEOUT_MS = 50_000
MAX_LIMIT = 50

# Hướng dẫn gửi kèm server: client như LibreChat (serverInstructions) đưa vào system prompt của mô hình.
INSTRUCTIONS = """\
Bạn là trợ lý phân tích dữ liệu quảng cáo từ Google Ads Transparency Center, đã nạp vào PostgreSQL local.

Phạm vi dữ liệu: chỉ 3 vùng DE (Đức), FR (Pháp), ES (Tây Ban Nha) và các bản ghi vùng có thời gian
quảng cáo giao với 01–31/10/2026. Câu hỏi ngoài phạm vi (vùng khác, tháng khác, doanh thu, chi phí,
lượt click) thì nói rõ là dữ liệu không có, không đoán.

Quy tắc:
- Mọi con số phải lấy từ kết quả tool; không tự tính thêm hay bịa số. Nếu tool lỗi, báo lỗi và gợi ý cách hỏi lại.
- Khi người dùng hỏi về độ mới hoặc độ đầy đủ của dữ liệu, gọi data_status trước.
- Chọn tool theo câu hỏi: tổng quan → scope_overview; top nhà quảng cáo → top_advertisers;
  vị trí/trạng thái xác minh nhà quảng cáo → advertiser_breakdown; định dạng/chủ đề/đơn vị tài trợ
  của creative → creative_breakdown; theo ngày → daily_creatives; lượt hiển thị → lower_bound_distribution.
- Số trên dòng TỔNG đếm ID khác nhau nên không bằng tổng các vùng; giải thích điều này khi so sánh.
- Lượt hiển thị chỉ có khoảng (cận dưới/cận trên) của nguồn, không phải số chính xác.
- Trả lời bằng ngôn ngữ người dùng dùng, ngắn gọn, ưu tiên bảng; cuối câu trả lời ghi phạm vi đã dùng.
"""

mcp = MCPServer("dac-ads", instructions=INSTRUCTIONS)


# --- Hạ tầng -----------------------------------------------------------------------------

def _region(region):
    """Chuẩn hóa mã vùng; None nghĩa là cả phạm vi."""
    if region is None or not str(region).strip():
        return None
    code = str(region).strip().upper()
    if code not in REGIONS:
        raise ToolError(f"Vùng '{region}' không hợp lệ; chỉ hỗ trợ {', '.join(REGIONS)}.")
    return code


def _limit(limit):
    if not 1 <= limit <= MAX_LIMIT:
        raise ToolError(f"limit phải từ 1 đến {MAX_LIMIT}.")
    return limit


def _day(value, name):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ToolError(f"{name} phải có dạng YYYY-MM-DD, nhận được: {value!r}.") from None


def _choice(value, options, name):
    if value not in options:
        raise ToolError(f"{name} phải là một trong: {', '.join(options)}.")
    return value


def _json(value):
    """Đổi kiểu mà JSON không có: Decimal → float, date/datetime → chuỗi ISO."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, date):  # datetime là lớp con của date
        return value.isoformat()
    return value


def run(sql, params=()):
    """Chạy một câu SELECT, trả danh sách dict. Lỗi kết nối/timeout được đổi thành thông báo dễ hiểu."""
    conninfo = pg_conninfo()
    conninfo["options"] = (f"-c default_transaction_read_only=on "
                           f"-c statement_timeout={STATEMENT_TIMEOUT_MS} -c lock_timeout=5000")
    try:
        with psycopg.connect(**conninfo, row_factory=dict_row) as conn:
            conn.execute("SET work_mem = '128MB'")
            rows = conn.execute(sql, params).fetchall()
    except psycopg.errors.QueryCanceled:
        raise ToolError(f"Truy vấn quá {STATEMENT_TIMEOUT_MS // 1000} giây nên bị ngắt. "
                           "Thử thu hẹp theo vùng hoặc kiểm tra database có đang nạp dữ liệu.") from None
    except psycopg.errors.LockNotAvailable:
        raise ToolError("Bảng đang bị khóa, có thể crawler đang nạp dữ liệu. Thử lại sau.") from None
    except psycopg.OperationalError as exc:
        raise ToolError(f"Không kết nối được PostgreSQL local: {exc}") from None
    return [{k: _json(v) for k, v in row.items()} for row in rows]


def in_scope(region):
    """Mệnh đề EXISTS: creative `c` có ít nhất một bản ghi vùng trong phạm vi (và vùng chọn nếu có).

    Dùng EXISTS thay JOIN để mỗi creative chỉ tính một lần, không cần COUNT(DISTINCT).
    """
    regions = [region] if region else list(REGIONS)
    sql = ("EXISTS (SELECT 1 FROM creative_regions r WHERE r.creative_id = c.creative_id "
           "AND r.region_code = ANY(%s) AND r.first_shown <= %s AND r.last_shown >= %s)")
    return sql, [regions, PERIOD[1], PERIOD[0]]


def _result(rows, region=None, **extra):
    return {"region": region or "ALL", "note": SCOPE_NOTE, **extra, "rows": rows}


# --- Tool ---------------------------------------------------------------------------------

@mcp.tool()
def data_status() -> dict:
    """Cho biết dữ liệu local đã nạp đến đâu: các lượt crawl gần nhất (trạng thái, số dòng, thời gian).

    Gọi tool này trước khi tin vào số liệu: nếu chưa có lượt `full` nào `success` thì database
    mới chỉ có dữ liệu mẫu (pilot), mọi số đếm sẽ nhỏ hơn thực tế.
    """
    rows = run("SELECT crawl_id, mode, status, rows_fetched, rows_source, rows_invalid, "
               "scope_regions, period_start, period_end, started_at, finished_at, "
               "LEFT(error_message, 300) AS error_message "
               "FROM crawl_log ORDER BY crawl_id DESC LIMIT 5")
    for row in rows:
        row["scope_regions"] = list(row["scope_regions"] or [])
    return _result(rows, hint="mode=full là nạp đủ phạm vi; pilot/full-test chỉ là mẫu.")


@mcp.tool()
def scope_overview() -> dict:
    """Số liệu tổng quan toàn phạm vi và theo từng vùng DE/FR/ES (Q01, Q05, Q08, Q10, Q14).

    Mỗi dòng: số nhà quảng cáo, số creative, số creative tài trợ Google Ad Grants, số bản ghi vùng
    và tỷ lệ bản ghi có đủ hai cận lượt hiển thị. Dòng region = "TỔNG" đếm ID khác nhau
    nên KHÔNG bằng tổng các vùng (một creative có thể chạy ở nhiều vùng). Có thể chậm khi dữ liệu đầy đủ.
    """
    rows = run(
        "SELECT COALESCE(r.region_code, 'TỔNG') AS region, "
        "COUNT(DISTINCT c.advertiser_id) AS advertisers, "
        "COUNT(DISTINCT r.creative_id) AS creatives, "
        "COUNT(DISTINCT r.creative_id) FILTER (WHERE c.is_funded_by_google_ad_grants) AS grant_creatives, "
        "COUNT(*) AS region_records, "
        "COUNT(*) FILTER (WHERE r.times_shown_lower_bound IS NOT NULL "
        "AND r.times_shown_upper_bound IS NOT NULL) AS records_with_bounds "
        "FROM creative_regions r JOIN creatives c USING (creative_id) "
        "WHERE r.region_code = ANY(%s) AND r.first_shown <= %s AND r.last_shown >= %s "
        "GROUP BY ROLLUP(r.region_code) ORDER BY (r.region_code IS NULL), r.region_code",
        [list(REGIONS), PERIOD[1], PERIOD[0]])
    for row in rows:
        row["bounds_available_percent"] = (
            round(100 * row["records_with_bounds"] / row["region_records"], 2) if row["region_records"] else None)
    return _result(rows)


@mcp.tool()
def top_advertisers(region: str | None = None, limit: int = 10) -> dict:
    """Top nhà quảng cáo có nhiều creative nhất (Q02 toàn phạm vi, Q11 khi chọn vùng).

    Args:
        region: DE, FR hoặc ES; bỏ trống để tính toàn phạm vi.
        limit: số dòng trả về, 1–50 (mặc định 10).
    """
    region, limit = _region(region), _limit(limit)
    cond, params = in_scope(region)
    rows = run(
        f"SELECT c.advertiser_id, a.advertiser_name, COUNT(*) AS total_creatives "
        f"FROM creatives c LEFT JOIN advertisers a USING (advertiser_id) WHERE {cond} "
        f"GROUP BY c.advertiser_id, a.advertiser_name "
        f"ORDER BY total_creatives DESC, c.advertiser_id LIMIT %s", params + [limit])
    return _result(rows, region)


@mcp.tool()
def advertiser_breakdown(by: str, region: str | None = None) -> dict:
    """Phân bố nhà quảng cáo (đếm ID khác nhau) theo vị trí đăng ký (Q03) hoặc trạng thái xác minh (Q04).

    Args:
        by: "location" (vị trí đăng ký) hoặc "verification_status" (trạng thái xác minh).
        region: DE, FR hoặc ES; bỏ trống để tính toàn phạm vi.
    """
    column = {"location": "advertiser_location", "verification_status": "verification_status"}
    _choice(by, tuple(column), "by")
    region = _region(region)
    cond, params = in_scope(region)
    rows = run(
        f"SELECT COALESCE(a.{column[by]}, 'UNKNOWN') AS {by}, COUNT(*) AS total_advertisers "
        f"FROM advertisers a WHERE a.advertiser_id IN ("
        f"SELECT c.advertiser_id FROM creatives c WHERE {cond}) "
        f"GROUP BY 1 ORDER BY total_advertisers DESC, 1", params)
    return _result(rows, region, by=by)


@mcp.tool()
def creative_breakdown(by: str, region: str | None = None, limit: int = 10) -> dict:
    """Phân bố creative theo định dạng (Q06), chủ đề (Q07) hoặc đơn vị tài trợ (Q09).

    Args:
        by: "ad_format" (định dạng), "topic" (chủ đề) hoặc "funded_by" (đơn vị tài trợ).
        region: DE, FR hoặc ES; bỏ trống để tính toàn phạm vi.
        limit: số nhóm lớn nhất trả về, 1–50 (mặc định 10).
    """
    column = {"ad_format": "ad_format", "topic": "topic", "funded_by": "ad_funded_by"}
    _choice(by, tuple(column), "by")
    region, limit = _region(region), _limit(limit)
    cond, params = in_scope(region)
    rows = run(
        f"SELECT COALESCE(c.{column[by]}, 'UNKNOWN') AS {by}, COUNT(*) AS total_creatives "
        f"FROM creatives c WHERE {cond} GROUP BY 1 "
        f"ORDER BY total_creatives DESC, 1 LIMIT %s", params + [limit])
    return _result(rows, region, by=by)


@mcp.tool()
def daily_creatives(region: str, kind: str = "first_shown",
                    start_date: str = "2026-10-01", end_date: str = "2026-10-31") -> dict:
    """Số creative theo ngày được ghi nhận lần đầu (Q12) hoặc ngày ghi nhận cuối (Q13) tại một vùng.

    Đây là ngày đầu/cuối nguồn ghi nhận, không phải lượt hiển thị theo ngày và không chứng minh
    quảng cáo đã dừng. Chỉ ngày có ít nhất một creative mới xuất hiện trong kết quả.

    Args:
        region: DE, FR hoặc ES (bắt buộc).
        kind: "first_shown" (ngày ghi nhận lần đầu) hoặc "last_shown" (ngày ghi nhận cuối).
        start_date: ngày bắt đầu YYYY-MM-DD (mặc định 2026-10-01).
        end_date: ngày kết thúc YYYY-MM-DD, tính cả ngày này (mặc định 2026-10-31).
    """
    _choice(kind, ("first_shown", "last_shown"), "kind")
    region = _region(region)
    if region is None:
        raise ToolError("region là bắt buộc (DE, FR hoặc ES).")
    start, end = _day(start_date, "start_date"), _day(end_date, "end_date")
    if start > end:
        raise ToolError("start_date phải không sau end_date.")
    rows = run(
        f"SELECT r.{kind} AS day, COUNT(DISTINCT r.creative_id) AS total_creatives "
        f"FROM creative_regions r WHERE r.region_code = %s "
        f"AND r.first_shown <= %s AND r.last_shown >= %s "
        f"AND r.{kind} BETWEEN %s AND %s GROUP BY 1 ORDER BY 1",
        [region, PERIOD[1], PERIOD[0], start, end])
    return _result(rows, region, kind=kind, start_date=start.isoformat(), end_date=end.isoformat())


@mcp.tool()
def lower_bound_distribution(region: str) -> dict:
    """Phân bố creative theo nhóm cận dưới lượt hiển thị tại một vùng (Q15).

    Nhóm: UNKNOWN (thiếu cận dưới), 0-999, 1000-9999, 10000-99999, 100000+, INVALID (số âm).
    Cận dưới thuộc kỳ thống kê của nguồn, không phải riêng tháng 10. Mỗi creative có đúng một bản ghi
    ở mỗi vùng (khóa creative_id, region_code), nên mỗi creative chỉ thuộc một nhóm.

    Args:
        region: DE, FR hoặc ES (bắt buộc).
    """
    region = _region(region)
    if region is None:
        raise ToolError("region là bắt buộc (DE, FR hoặc ES).")
    rows = run(
        "SELECT CASE WHEN r.times_shown_lower_bound IS NULL THEN 'UNKNOWN' "
        "WHEN r.times_shown_lower_bound < 0 THEN 'INVALID' "
        "WHEN r.times_shown_lower_bound < 1000 THEN '0-999' "
        "WHEN r.times_shown_lower_bound < 10000 THEN '1000-9999' "
        "WHEN r.times_shown_lower_bound < 100000 THEN '10000-99999' "
        "ELSE '100000+' END AS lower_bound_group, "
        "COUNT(DISTINCT r.creative_id) AS total_creatives "
        "FROM creative_regions r WHERE r.region_code = %s "
        "AND r.first_shown <= %s AND r.last_shown >= %s GROUP BY 1 ORDER BY 1",
        [region, PERIOD[1], PERIOD[0]])
    return _result(rows, region)


def parse_args(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description="MCP DAC Ads: stdio (mặc định) hoặc HTTP cho LibreChat.")
    parser.add_argument("--http", action="store_true", help="chạy Streamable HTTP thay vì stdio")
    parser.add_argument("--host", default=os.environ.get("MCP_HOST", "127.0.0.1"),
                        help="địa chỉ lắng nghe; trong Docker dùng 0.0.0.0 (mặc định 127.0.0.1)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("MCP_PORT", "8000")))
    return parser.parse_args(argv)


def http_security(extra_hosts=()):
    """Chống DNS rebinding: chỉ nhận Host header của máy local và tên dịch vụ trong Docker."""
    hosts = ["127.0.0.1", "localhost", "[::1]", "host.docker.internal", "ads-mcp", *extra_hosts]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[f"{h}:*" for h in hosts],
        allowed_origins=[f"http://{h}:*" for h in hosts],
    )


if __name__ == "__main__":
    args = parse_args()
    if args.http:
        extra = [h.strip() for h in os.environ.get("MCP_ALLOWED_HOSTS", "").split(",") if h.strip()]
        mcp.run(transport="streamable-http", host=args.host, port=args.port,
                transport_security=http_security(extra))
    else:
        mcp.run(transport="stdio")
