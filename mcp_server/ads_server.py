"""MCP DAC Ads: trả lời câu hỏi về dữ liệu quảng cáo từ PostgreSQL local.

Chạy qua stdio (Claude Desktop, MCP Inspector) hoặc `--http` (Streamable HTTP tại /mcp, cho app chat).

3 tool, chia theo kiểu kết quả:
- data_info: tình trạng dữ liệu và danh mục những gì hỏi được.
- ads_stats: đếm/phân bố/xếp hạng/chuỗi theo thời gian, ghép từ thước đo × chiều nhóm × bộ lọc.
- ads_lookup: tra cứu chi tiết (nhà quảng cáo theo tên, danh sách creative kèm link).

Mô hình không viết SQL: mọi thước đo, chiều nhóm, bộ lọc là mục trong dict của file này, ánh xạ sang
biểu thức SQL viết sẵn; giá trị người dùng luôn truyền bằng tham số. Tool đọc bảng phẳng ad_facts
(crawler/facts.py) nên không phải JOIN bảng creatives.

Chỉ đọc: kết nối đặt `default_transaction_read_only` và `statement_timeout`. Không gọi BigQuery.
Không dùng print() trong file này: stdout là kênh giao thức của stdio.
"""

import json
import os
import sys
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402
from pydantic import BaseModel, ConfigDict, Field, ValidationError  # noqa: E402

from crawler.settings import pg_conninfo  # noqa: E402

REGIONS = ("DE", "FR", "ES")
PERIOD_START, PERIOD_END = date(2026, 10, 1), date(2026, 10, 31)
SCOPE_NOTE = "Phạm vi: DE/FR/ES, bản ghi vùng có thời gian quảng cáo giao với 01–31/10/2026."
# Client thường hủy yêu cầu sau khoảng 60 giây; ngắt sớm hơn để trả lỗi rõ ràng thay vì treo.
# Đọc được từ biến môi trường để test giả lập câu chậm (vd. ADS_STATEMENT_TIMEOUT_MS=5000).
STATEMENT_TIMEOUT_MS = int(os.environ.get("ADS_STATEMENT_TIMEOUT_MS", "50000"))
MAX_LIMIT = 50            # số dòng một trang của ads_stats và danh sách nhà quảng cáo
MAX_TIME_ROWS = 100       # chuỗi theo ngày/tuần: đủ cho 3 tháng
MAX_ROWS = 300            # tổng số dòng một lần trả (khi nhóm theo 2 chiều)
MAX_LOOKUP_CREATIVES = 20  # danh sách creative kèm link dài: trang nhỏ hơn để mô hình in được hết
MAX_OFFSET = 1000         # lật trang tối đa tới dòng 1000; sâu hơn thì nên lọc hẹp lại
PAGE_WINDOW = 500         # ads_stats một chiều lấy cả khối 500 hạng rồi cache, lật trang không phải chạy lại
CACHE_SIZE = 64           # số kết quả ads_stats giữ trong bộ nhớ (theo lần dựng ad_facts)
SLOW_MEMO_SECONDS = 1800  # câu vừa quá thời gian: gọi lại trong 30 phút thì báo ngay, không chạy lại
MAX_NAME_MATCHES = 20     # advertiser_name khớp quá số này thì yêu cầu hỏi cụ thể hơn
# Kiểu chia theo vùng bật sẵn khi không lọc vùng (xem build_stats_query); chọn theo số đo của
# scripts/bench_split.py (27/11/2026, data/week04/bench_split.json): chỉ concat nhanh hơn rõ
# (nhà quảng cáo × chủ đề × vùng 74,3 → 13,0 s; × vùng 21,6 → 9,2 s). union lúc nhanh lúc chậm hơn nhiều
# (nhóm lượt hiển thị 9,9 → 48,1 s), sum chậm hơn 1–3 s: không bật, câu quá giờ đi qua split_plan.
AUTO_SPLIT = {"concat"}
FORMATS = ("TEXT", "IMAGE", "VIDEO")
VERIFICATION = ("VERIFIED", "UNVERIFIED")

INSTRUCTIONS = """\
Bạn là trợ lý phân tích dữ liệu quảng cáo từ Google Ads Transparency Center, đã nạp vào PostgreSQL local.

Phạm vi dữ liệu: chỉ 3 vùng hiển thị DE (Đức), FR (Pháp), ES (Tây Ban Nha) và các quảng cáo có thời gian
chạy giao với 01–31/10/2026. Dữ liệu KHÔNG có: chi phí, ngân sách, click, CTR, doanh thu, nội dung quảng cáo,
đối tượng nhắm, lượt hiển thị theo ngày, vùng khác, tháng khác. Hỏi những thứ này thì nói rõ là không có,
không suy diễn từ số creative (ví dụ không coi số creative là mức chi tiêu).

Chọn tool:
- ads_stats: mọi câu "bao nhiêu", "top", "phân bố", "tỷ lệ", "theo ngày/tuần/tháng", "so sánh các vùng".
  Ghép measure (đếm gì) + group_by (nhóm theo gì, tối đa 2) + filters (lọc gì). Ví dụ: VIDEO ở 3 vùng →
  measure=creatives, group_by=[region], filters={ad_format:[VIDEO]}. Có tên nhà quảng cáo → filters.advertiser_name.
- ads_lookup: thông tin nhà quảng cáo (theo tên, hoặc liệt kê theo bộ lọc như nước đăng ký) hoặc xem danh
  sách creative cụ thể kèm link.
- data_info: chỉ khi người dùng hỏi dữ liệu mới đến đâu, đã nạp đủ chưa, hoặc hỏi được những gì.
- Nếu tool báo lỗi tham số, đọc thông báo (có danh sách giá trị hợp lệ) rồi gọi lại cho đúng, nhưng giữ
  nguyên ý câu hỏi.

Câu hỏi mơ hồ hoặc thiếu ý:
- Câu ngắn kiểu "cho xem vài nhà quảng cáo", "còn ở Pháp?" thường nối tiếp câu trước. Nếu câu trước có điều
  kiện rõ (vùng, nước đăng ký, định dạng...) thì trả lời luôn theo điều kiện đó, không hỏi lại; câu đầu tiên
  nói rõ giả định (vd. "Hiểu là nhà quảng cáo trụ sở Việt Nam như câu trước"), cuối câu gợi ý cách xem khác.
- Không có ngữ cảnh để đoán thì hỏi lại một câu ngắn, kèm 2–3 lựa chọn viết bằng lời thường (không nêu tên
  tham số kỹ thuật); không tự bịa tham số.
- Không đổi nghĩa câu hỏi cho vừa tool: name/advertiser_name chỉ dùng cho tên thật của nhà quảng cáo,
  không dùng tên nước hay từ khóa chung thay cho bộ lọc (trụ sở Việt Nam là advertiser_location=[VN]).
  Nếu buộc phải trả lời theo cách khác câu hỏi thì nói rõ đã làm gì.

Danh sách dài (phân trang):
- Mỗi lần gọi trả một trang: ads_stats tối đa 50 dòng, ads_lookup tối đa 50 nhà quảng cáo hoặc 20 creative.
  Kết quả có page; khi page.has_more là true thì nói rõ đang hiện dòng X–Y trên tổng page.total (nếu có)
  và mời người dùng gõ "xem tiếp". Người dùng nói "xem tiếp" thì gọi lại y hệt với offset=page.next_offset.
- Người dùng xin nhiều hơn một trang (vd. top 500): trả trang đầu kèm lời mời trên, không tự gọi liền nhiều
  trang, không nói là "không làm được".

Câu quá nặng:
- Câu không lọc vùng được server tự chia theo vùng rồi ghép, vẫn chính xác. Nếu tool vẫn báo quá giờ, lỗi có
  "Kế hoạch" (suggested_calls, merge_rule, if_still_too_slow): KHÔNG gọi lại cùng tham số; gọi mỗi lời gọi
  trong suggested_calls một lần, ghép theo merge_rule. Lời gọi nào vẫn lỗi thì dừng, trả lời phần đã có,
  nói rõ phần còn thiếu và hỏi người dùng thu hẹp như if_still_too_slow.

Đọc số đúng nghĩa:
- creatives/advertisers đếm ID khác nhau. Một creative có thể chạy ở nhiều vùng, nên tổng toàn phạm vi
  (không nhóm theo region) nhỏ hơn tổng các vùng cộng lại. region_records (bản ghi vùng) thì cộng được.
- Không tự cộng creatives/advertisers giữa các nhóm, các vùng hay các phần của một câu đã chia nhỏ (một ID
  có thể thuộc nhiều nhóm); cần tổng thì dùng total của tool hoặc gọi tool không nhóm.
- Dùng share_percent và total tool trả. Phép tính tự làm (cộng, chia, so sánh lần) phải ghi rõ là tự tính.
- Ngày first_shown/last_shown chỉ là lần đầu/lần cuối nguồn ghi nhận, không phải lịch chạy từng ngày.
  "Đang chạy ngày X" (filters.active_from/active_to) là con số tối đa. last_shown không chứng minh quảng cáo đã dừng.
- "Gần nhất", "tuần này" tính theo dữ liệu (đến 31/10/2026), không theo ngày hôm nay; nói rõ khoảng ngày đã dùng.
- Lượt hiển thị chỉ có khoảng (cận dưới–cận trên) cho cả kỳ thống kê của nguồn; không có số chính xác, không có trung bình.
- Đọc và nhắc lại phần note của tool. Khi không rõ vì sao hai số lệch nhau thì nói là không rõ, không tự giải thích.

Trả lời:
- Mọi con số lấy từ kết quả tool, không bịa. Tool lỗi thì báo lỗi và gợi ý cách hỏi lại.
- Toàn bộ câu trả lời (kể cả lời dẫn trước khi gọi tool) bằng ngôn ngữ người dùng dùng; ngắn gọn, ưu tiên bảng;
  cuối câu trả lời ghi phạm vi đã dùng.
- Tool chỉ đọc. Không viết lệnh SQL hay hướng dẫn để sửa/xóa dữ liệu.
"""

mcp = MCPServer("dac-ads", instructions=INSTRUCTIONS)


# --- Danh mục: thước đo, chiều nhóm, bộ lọc ----------------------------------------------

LOWER_BOUND_GROUP = (
    "CASE WHEN lower_bound IS NULL THEN 'UNKNOWN' WHEN lower_bound < 0 THEN 'INVALID' "
    "WHEN lower_bound < 1000 THEN '0-999' WHEN lower_bound < 10000 THEN '1000-9999' "
    "WHEN lower_bound < 100000 THEN '10000-99999' ELSE '100000+' END"
)
DURATION = "(last_shown - first_shown)"
DURATION_BUCKET = (
    f"CASE WHEN {DURATION} IS NULL THEN 'UNKNOWN' WHEN {DURATION} < 7 THEN '0-6 ngày' "
    f"WHEN {DURATION} < 30 THEN '7-29 ngày' WHEN {DURATION} < 90 THEN '30-89 ngày' "
    f"WHEN {DURATION} < 365 THEN '90-364 ngày' ELSE '365+ ngày' END"
)
HAS_BOUNDS = "(lower_bound IS NOT NULL AND upper_bound IS NOT NULL)"


@dataclass(frozen=True)
class Measure:
    sql: str            # biểu thức gộp, hoặc cột cần đếm khác nhau nếu distinct=True
    distinct: bool
    description: str


@dataclass(frozen=True)
class Dim:
    sql: str
    per_region: bool    # giá trị khác nhau giữa các vùng của cùng một creative
    description: str
    time_col: str | None = None     # chiều thời gian: sắp theo thời gian, mặc định lọc tháng 10
    order: tuple = ()               # chiều có thứ tự cố định (nhóm lượt hiển thị, độ dài)


MEASURES = {
    "creatives": Measure("creative_id", True, "số creative khác nhau"),
    "advertisers": Measure("advertiser_id", True, "số nhà quảng cáo khác nhau"),
    "region_records": Measure("COUNT(*)", False,
                              "số bản ghi vùng (creative × vùng); cộng được giữa các vùng"),
    "records_with_bounds": Measure(f"COUNT(*) FILTER (WHERE {HAS_BOUNDS})", False,
                                   "số bản ghi vùng có đủ cận dưới và cận trên lượt hiển thị"),
    "avg_duration_days": Measure(f"ROUND(AVG({DURATION}), 1)", False,
                                 "số ngày trung bình từ ghi nhận đầu đến ghi nhận cuối (không phải số ngày chạy thật)"),
}

DIMENSIONS = {
    "region": Dim("region_code", True, "vùng hiển thị DE/FR/ES"),
    "region_set": Dim("region_set", False, "tập vùng creative chạy, vd. DE, DE+FR, DE+ES+FR"),
    "region_count": Dim("region_count", False, "số vùng creative chạy (1–3)"),
    "advertiser": Dim("advertiser_id", False, "nhà quảng cáo (trả kèm tên)"),
    "advertiser_location": Dim("COALESCE(advertiser_location, 'UNKNOWN')", False,
                               "nước đăng ký của nhà quảng cáo (mã ISO 2 chữ cái)"),
    "verification_status": Dim("COALESCE(verification_status, 'UNKNOWN')", False,
                               "trạng thái xác minh nhà quảng cáo"),
    "ad_format": Dim("COALESCE(ad_format, 'UNKNOWN')", False, "định dạng TEXT/IMAGE/VIDEO"),
    "topic": Dim("COALESCE(topic, 'UNKNOWN')", False, "chủ đề quảng cáo"),
    "funded_by": Dim("COALESCE(ad_funded_by, 'UNKNOWN')", False, "đơn vị tài trợ (phần lớn là UNKNOWN)"),
    "is_grant": Dim("COALESCE(is_grant, FALSE)", False, "có thuộc Google Ad Grants không"),
    "has_bounds": Dim(HAS_BOUNDS, True, "bản ghi vùng có đủ hai cận lượt hiển thị không"),
    "impression_group": Dim(LOWER_BOUND_GROUP, True, "nhóm theo cận dưới lượt hiển thị",
                            order=("0-999", "1000-9999", "10000-99999", "100000+", "UNKNOWN", "INVALID")),
    "duration_bucket": Dim(DURATION_BUCKET, True, "nhóm theo số ngày từ ghi nhận đầu đến ghi nhận cuối",
                           order=("0-6 ngày", "7-29 ngày", "30-89 ngày", "90-364 ngày", "365+ ngày", "UNKNOWN")),
    "first_shown_day": Dim("first_shown", True, "ngày ghi nhận lần đầu (creative mới)", "first_shown"),
    "first_shown_week": Dim("date_trunc('week', first_shown)::date", True,
                            "tuần (thứ Hai) ghi nhận lần đầu", "first_shown"),
    "first_shown_month": Dim("date_trunc('month', first_shown)::date", True,
                             "tháng ghi nhận lần đầu", "first_shown"),
    "first_shown_year": Dim("EXTRACT(YEAR FROM first_shown)::int", True,
                            "năm ghi nhận lần đầu (01/03/2023 là mốc sớm nhất của nguồn)", "first_shown"),
    "last_shown_day": Dim("last_shown", True, "ngày ghi nhận lần cuối", "last_shown"),
    "last_shown_week": Dim("date_trunc('week', last_shown)::date", True,
                           "tuần (thứ Hai) ghi nhận lần cuối", "last_shown"),
}
# Chuỗi ngày/tuần không lọc ngày sẽ trải từ 2023: mặc định lọc theo kỳ dữ liệu.
FINE_TIME_DIMS = ("first_shown_day", "first_shown_week", "last_shown_day", "last_shown_week")

SORTS = ("desc", "asc")
LOOKUP_SORTS = {
    "newest": "first_shown DESC NULLS LAST",
    "oldest": "first_shown ASC NULLS LAST",
    "last_seen": "last_shown DESC NULLS LAST",
    "longest": f"{DURATION} DESC NULLS LAST",
    "most_impressions": "lower_bound DESC NULLS LAST",
}

NOT_AVAILABLE = [
    "chi phí, ngân sách, giá thầu, click, CTR, doanh thu",
    "vùng hiển thị khác DE/FR/ES; quảng cáo không chạy trong tháng 10/2026",
    "lượt hiển thị chính xác hoặc theo từng ngày (chỉ có khoảng cận dưới–cận trên cho cả kỳ)",
    "nội dung, hình ảnh, đối tượng nhắm của quảng cáo (chỉ có link xem trên Ads Transparency Center)",
]


class Filters(BaseModel):
    """Bộ lọc của ads_stats/ads_lookup. Mọi trường đều tùy chọn và kết hợp bằng AND."""

    model_config = ConfigDict(extra="forbid")

    region: list[str] | None = Field(None, description="Vùng hiển thị DE, FR, ES. Bỏ trống = cả 3 vùng")
    region_count: int | None = Field(None, ge=1, le=3, description="Chỉ creative chạy ở đúng N vùng (3 = cả 3)")
    region_set: str | None = Field(None, description="Chỉ creative chạy đúng tập vùng này, vd. 'DE' hoặc 'DE+FR'")
    advertiser_name: str | None = Field(None, description="Tìm gần đúng theo tên nhà quảng cáo, vd. 'zalando'")
    advertiser_id: list[str] | None = Field(None, description="Mã nhà quảng cáo (AR...)")
    advertiser_location: list[str] | None = Field(None, description="Nước đăng ký, mã ISO 2 chữ cái, vd. VN, US")
    verification_status: str | None = Field(None, description="VERIFIED hoặc UNVERIFIED")
    creative_id: str | None = Field(None, description="Mã creative (CR...)")
    ad_format: list[str] | None = Field(None, description="TEXT, IMAGE, VIDEO")
    topic: list[str] | None = Field(None, description="Chủ đề, đúng tên tiếng Anh, vd. 'Travel & Tourism'")
    funded_by: str | None = Field(None, description="Tìm gần đúng theo đơn vị tài trợ")
    is_grant: bool | None = Field(None, description="true = chỉ creative Google Ad Grants")
    has_bounds: bool | None = Field(None, description="true = chỉ bản ghi có đủ hai cận lượt hiển thị")
    min_impressions: int | None = Field(None, ge=0, description="Cận dưới lượt hiển thị ít nhất bằng số này")
    first_shown_from: date | None = Field(None, description="Ghi nhận lần đầu từ ngày (YYYY-MM-DD)")
    first_shown_to: date | None = Field(None, description="Ghi nhận lần đầu đến ngày, tính cả ngày này")
    last_shown_from: date | None = Field(None, description="Ghi nhận lần cuối từ ngày")
    last_shown_to: date | None = Field(None, description="Ghi nhận lần cuối đến ngày")
    active_from: date | None = Field(None, description="Đang chạy (trong khoảng ghi nhận) từ ngày; con số tối đa")
    active_to: date | None = Field(None, description="Đang chạy đến ngày; một ngày thì đặt active_from = active_to")
    min_duration_days: int | None = Field(None, ge=0, description="Khoảng ghi nhận dài ít nhất N ngày")
    max_duration_days: int | None = Field(None, ge=0, description="Khoảng ghi nhận dài nhiều nhất N ngày")


# --- Kiểm tra tham số --------------------------------------------------------------------

def _region(region):
    """Chuẩn hóa mã vùng; None nghĩa là cả phạm vi."""
    if region is None or not str(region).strip():
        return None
    code = str(region).strip().upper()
    if code not in REGIONS:
        raise ToolError(f"Vùng '{region}' không hợp lệ; chỉ hỗ trợ {', '.join(REGIONS)}.")
    return code


def _regions(values):
    """Danh sách vùng đã chuẩn hóa, theo thứ tự REGIONS; None nếu bỏ trống hoặc đủ cả 3 vùng."""
    codes = {_region(v) for v in values or ()} - {None}
    if not codes or len(codes) == len(REGIONS):
        return None
    return [r for r in REGIONS if r in codes]


def _limit(limit, maximum=MAX_LIMIT):
    if not isinstance(limit, int) or not 1 <= limit <= maximum:
        raise ToolError(f"limit phải từ 1 đến {maximum} (số dòng một trang; xem tiếp bằng offset).")
    return limit


def _offset(offset):
    if not isinstance(offset, int) or not 0 <= offset <= MAX_OFFSET:
        raise ToolError(f"offset phải từ 0 đến {MAX_OFFSET}. Muốn xem sâu hơn thì lọc hẹp lại "
                        "(theo vùng, định dạng, chủ đề, khoảng ngày...).")
    return offset


def _page(offset, limit, returned, total, has_more):
    """Khối phân trang trả kèm kết quả; total=None khi không đếm tổng (danh sách creative)."""
    return {"offset": offset, "limit": limit, "returned": returned, "total": total,
            "has_more": has_more, "next_offset": offset + limit if has_more else None}


def _day(value, name):
    try:
        return value if isinstance(value, date) else date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ToolError(f"{name} phải có dạng YYYY-MM-DD, nhận được: {value!r}.") from None


def _choice(value, options, name):
    if value not in options:
        raise ToolError(f"{name} '{value}' không hợp lệ; phải là một trong: {', '.join(options)}.")
    return value


def _filters(filters):
    """Nhận Filters, dict hoặc None (khi gọi trực tiếp từ Python/test); lỗi đổi thành ToolError."""
    if filters is None:
        return Filters()
    if isinstance(filters, Filters):
        return filters
    try:
        return Filters.model_validate(filters)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        raise ToolError(f"filters không hợp lệ ({problems}). Các trường hợp lệ: "
                        f"{', '.join(Filters.model_fields)}.") from None


def _like(text):
    """Mẫu ILIKE chứa chuỗi, thoát ký tự đại diện của người dùng."""
    text = str(text).strip()
    if len(text) < 2:
        raise ToolError("Chuỗi tìm kiếm phải có ít nhất 2 ký tự.")
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


@dataclass
class Where:
    clauses: list
    params: list
    regions: list | None        # None = cả 3 vùng
    per_region: bool            # có bộ lọc theo thuộc tính riêng của từng vùng (ngày, lượt hiển thị)
    notes: list


def build_where(f: Filters, advertiser_ids=None):
    """Dựng điều kiện WHERE từ bộ lọc đã kiểm tra. advertiser_ids: kết quả tra advertiser_name."""
    clauses, params, notes = [], [], []
    per_region = False

    def add(sql, *values):
        clauses.append(sql)
        params.extend(values)

    regions = _regions(f.region)
    if regions:
        add("region_code = ANY(%s)", regions)
    if f.region_count is not None:
        add("region_count = %s", f.region_count)
    if f.region_set:
        codes = [c.strip().upper() for c in f.region_set.replace(",", "+").split("+") if c.strip()]
        add("region_set = %s", "+".join(sorted({_region(c) for c in codes})))
    ids = list(f.advertiser_id or [])
    if advertiser_ids is not None:
        ids = [i for i in advertiser_ids if not ids or i in ids]
        if not ids:
            ids = ["(không có)"]  # tên không khớp nhà quảng cáo nào: kết quả rỗng
    if ids:
        if len(ids) > MAX_NAME_MATCHES:
            raise ToolError(f"Tối đa {MAX_NAME_MATCHES} advertiser_id mỗi lần.")
        add("advertiser_id = ANY(%s)", ids)
    if f.advertiser_location:
        add("advertiser_location = ANY(%s)", [c.strip().upper() for c in f.advertiser_location])
    if f.verification_status:
        add("verification_status = %s",
            _choice(f.verification_status.strip().upper(), VERIFICATION, "verification_status"))
    if f.creative_id:
        add("creative_id = %s", f.creative_id.strip())
    if f.ad_format:
        add("ad_format = ANY(%s)", [_choice(v.strip().upper(), FORMATS, "ad_format") for v in f.ad_format])
    if f.topic:
        add("lower(topic) = ANY(%s)", [t.strip().lower() for t in f.topic])
    if f.funded_by:
        add("ad_funded_by ILIKE %s", _like(f.funded_by))
    if f.is_grant is not None:
        add("COALESCE(is_grant, FALSE) = %s", f.is_grant)

    if f.has_bounds is not None:
        add(f"{HAS_BOUNDS} = %s", f.has_bounds)
        per_region = True
    if f.min_impressions is not None:
        add("lower_bound >= %s", f.min_impressions)
        per_region = True
        notes.append("Lọc theo cận dưới lượt hiển thị của cả kỳ thống kê nguồn, không riêng tháng 10.")
    for col in ("first_shown", "last_shown"):
        start, end = getattr(f, f"{col}_from"), getattr(f, f"{col}_to")
        if start and end and start > end:
            raise ToolError(f"{col}_from phải không sau {col}_to.")
        if start:
            add(f"{col} >= %s", start)
        if end:
            add(f"{col} <= %s", end)
        if start or end:
            per_region = True
            if (start and start < PERIOD_START) or (end and end > PERIOD_END) or (end and end < PERIOD_START):
                notes.append(f"Khoảng {col} có ngày ngoài tháng 10/2026: chỉ gồm creative còn chạy trong "
                             "tháng 10, không phải toàn bộ creative của khoảng đó.")
    if f.active_from or f.active_to:
        start, end = f.active_from or f.active_to, f.active_to or f.active_from
        if start > end:
            raise ToolError("active_from phải không sau active_to.")
        add("first_shown <= %s AND last_shown >= %s", end, start)
        per_region = True
        notes.append("'Đang chạy' nghĩa là khoảng ghi nhận đầu–cuối có giao với khoảng ngày đã chọn; đây là "
                     "con số tối đa, nguồn không cho biết quảng cáo có hiển thị đúng từng ngày hay không.")
    for name, op in (("min_duration_days", ">="), ("max_duration_days", "<=")):
        value = getattr(f, name)
        if value is not None:
            add(f"{DURATION} {op} %s", value)
            per_region = True
    return Where(clauses, params, regions, per_region, notes)


# --- Dựng câu thống kê -------------------------------------------------------------------

def build_stats_query(measure, group_by, where: Where, sort="desc", limit=10, offset=0, split=None):
    """Trả (sql, params, meta). Hàm thuần: không đụng database, test được đầy đủ.

    offset: bỏ qua bao nhiêu nhóm (một chiều) hoặc bao nhiêu nhóm của chiều 1 (hai chiều).
    split: None = tự chia theo vùng với các kiểu trong AUTO_SPLIT; True/False = ép chia/không chia (để đo).
    """
    offset = _offset(offset)
    _choice(measure, tuple(MEASURES), "measure")
    _choice(sort, SORTS, "sort")
    group_by = list(group_by or [])
    if len(group_by) > 2:
        raise ToolError("group_by tối đa 2 chiều.")
    for name in group_by:
        _choice(name, tuple(DIMENSIONS), "group_by")
    if len(set(group_by)) != len(group_by):
        raise ToolError("group_by không được lặp chiều.")
    dims = [DIMENSIONS[d] for d in group_by]
    if sum(1 for d in dims if d.time_col) > 1:
        raise ToolError("group_by chỉ được có một chiều thời gian.")
    if measure == "advertisers" and "advertiser" in group_by:
        raise ToolError("Không đếm nhà quảng cáo theo từng nhà quảng cáo; dùng measure=creatives.")
    is_time = any(d.time_col for d in dims)
    limit = _limit(limit, MAX_TIME_ROWS if is_time else MAX_LIMIT)

    m = MEASURES[measure]
    clauses, params = list(where.clauses), list(where.params)
    single_region = where.regions is not None and len(where.regions) == 1
    per_region_dims = any(d.per_region for d in dims)
    notes = list(where.notes)

    # Cách đếm creative khác nhau rẻ nhất mà vẫn đúng:
    # - theo từng vùng (nhóm theo region hoặc lọc 1 vùng): mỗi creative một dòng mỗi vùng → COUNT(*);
    # - cả phạm vi, chỉ lọc/nhóm theo thuộc tính creative: lấy đúng dòng is_primary của mỗi creative;
    # - còn lại (vd. 2 vùng, hoặc lọc theo ngày trên cả phạm vi): SELECT DISTINCT rồi đếm.
    strategy = "plain"
    value_sql = m.sql
    creative_level = where.regions is None and not where.per_region and not per_region_dims
    if m.distinct:
        if measure == "creatives" and ("region" in group_by or single_region):
            value_sql = "COUNT(*)"
        elif measure == "creatives" and creative_level:
            value_sql = "COUNT(*)"
            clauses.append("is_primary")
        else:
            strategy = "distinct"
            if creative_level:  # nhà quảng cáo: chỉ cần một dòng mỗi creative, bớt khoảng 18% số dòng phải đọc
                clauses.append("is_primary")

    # Chia theo vùng (chỉ khi không lọc vùng): mỗi nhánh đọc một partition, nhóm/loại trùng trên tập nhỏ
    # rồi mới gộp, kết quả vẫn đúng tuyệt đối:
    # - concat: region là một chiều nhóm → mỗi nhóm thuộc đúng một vùng, nối các nhánh (UNION ALL);
    # - union: đếm ID khác nhau trên cả phạm vi → DISTINCT từng vùng, UNION để loại trùng giữa các vùng;
    # - sum: số cộng được (bản ghi vùng, creative qua dòng is_primary) → cộng kết quả các vùng.
    mode = None
    if where.regions is None and split is not False:
        if "region" in group_by:
            mode = "concat"
        elif strategy == "distinct":
            mode = "union"
        elif measure != "avg_duration_days":
            mode = "sum"
        if split is None and mode not in AUTO_SPLIT:
            mode = None
    branches = REGIONS if mode else (None,)
    params = params * len(branches)  # mỗi nhánh lặp lại tham số bộ lọc, đúng thứ tự xuất hiện

    def where_for(region):
        parts = clauses + ([f"region_code = '{region}'"] if region else [])  # region lấy từ REGIONS
        return (" WHERE " + " AND ".join(parts)) if parts else ""

    distinct_join = " UNION ALL " if mode == "concat" else " UNION "
    keys = [f"g{i + 1}" for i in range(len(dims))]
    meta = {"dims": group_by, "notes": notes, "overlap": False, "share": False, "split": mode,
            "offset": offset, "limit": limit, "slice": None}
    if not dims:
        if strategy == "distinct":
            inner = distinct_join.join(f"SELECT DISTINCT {m.sql} FROM ad_facts{where_for(r)}" for r in branches)
            sql = f"SELECT COUNT(*) AS value FROM ({inner}) x"
        elif mode == "sum":
            inner = " UNION ALL ".join(f"SELECT {value_sql} AS value FROM ad_facts{where_for(r)}" for r in branches)
            sql = f"SELECT SUM(value)::bigint AS value FROM ({inner}) x"
        else:
            sql = f"SELECT {value_sql} AS value FROM ad_facts{where_for(None)}"
        return sql, params, meta

    select_keys = ", ".join(f"{d.sql} AS {k}" for d, k in zip(dims, keys))
    key_list = ", ".join(keys)
    if strategy == "distinct":
        inner = distinct_join.join(f"SELECT DISTINCT {select_keys}, {m.sql} AS id FROM ad_facts{where_for(r)}"
                                   for r in branches)
        grouped = f"SELECT {key_list}, COUNT(*) AS value FROM ({inner}) x GROUP BY {key_list}"
    else:
        parts = [f"SELECT {select_keys}, {value_sql} AS value FROM ad_facts{where_for(r)} GROUP BY {key_list}"
                 for r in branches]
        if mode == "sum":
            grouped = (f"SELECT {key_list}, SUM(value)::bigint AS value FROM ({' UNION ALL '.join(parts)}) x "
                       f"GROUP BY {key_list}")
        else:
            grouped = " UNION ALL ".join(parts)

    direction = "ASC" if sort == "asc" else "DESC"

    def order_for(dim, key, value_col):
        # Chiều thời gian và chiều có thứ tự cố định sắp theo khóa; còn lại theo giá trị.
        return f"{key}" if dim.time_col or dim.order else f"{value_col} {direction}, {key}"

    if len(dims) == 1:
        # Lấy cả khối PAGE_WINDOW hạng chứa trang cần xem: các trang trong cùng khối dùng chung một câu SQL
        # (cache), nơi gọi cắt đúng trang theo meta["slice"].
        low = offset // PAGE_WINDOW * PAGE_WINDOW
        high = -(-(offset + limit) // PAGE_WINDOW) * PAGE_WINDOW
        ranked = (f"SELECT g1, value, SUM(value) OVER () AS group_sum, COUNT(*) OVER () AS n_groups, "
                  f"ROW_NUMBER() OVER (ORDER BY {order_for(dims[0], 'g1', 'value')}) AS rn FROM g")
        sql = (f"WITH g AS ({grouped}), r AS ({ranked}) "
               f"SELECT g1, value, group_sum, n_groups FROM r WHERE rn > %s AND rn <= %s ORDER BY rn")
        params.extend([low, high])
        meta["slice"] = (offset - low, offset - low + limit)
    else:
        # Hai chiều: trang gồm các nhóm hạng offset+1 … offset+limit của chiều 1 (theo tổng của nhóm), trong
        # mỗi nhóm lấy `limit` dòng đầu của chiều 2. share_percent tính trong từng nhóm của chiều 1.
        totals = "SELECT g1, g2, value, SUM(value) OVER (PARTITION BY g1) AS group_sum FROM g"
        ranked = (f"SELECT t.*, DENSE_RANK() OVER (ORDER BY {order_for(dims[0], 'g1', 'group_sum')}) AS rank1, "
                  f"ROW_NUMBER() OVER (PARTITION BY g1 ORDER BY {order_for(dims[1], 'g2', 'value')}) AS rn2 "
                  "FROM t")
        sql = (f"WITH g AS ({grouped}), t AS ({totals}), r AS ({ranked}), "
               "n AS (SELECT MAX(rank1) AS n_groups FROM r) "
               "SELECT g1, g2, value, group_sum, n.n_groups FROM r, n "
               "WHERE rank1 > %s AND rank1 <= %s AND rn2 <= %s ORDER BY rank1, rn2 LIMIT %s")
        params.extend([offset, offset + limit, limit, MAX_ROWS])

    # Một ID thuộc nhiều nhóm khi đếm khác nhau theo chiều riêng của từng vùng (gồm region) hoặc,
    # với nhà quảng cáo, theo bất kỳ chiều nào ngoài thuộc tính của chính nhà quảng cáo.
    advertiser_dims = {"advertiser_location", "verification_status"}
    overlap = m.distinct and (
        (measure == "creatives" and per_region_dims and not single_region)
        or (measure == "advertisers" and not set(group_by) <= advertiser_dims))
    if overlap:
        notes.append("Một ID có thể thuộc nhiều nhóm (vd. chạy ở nhiều vùng), nên tổng các nhóm lớn hơn số ID "
                     "khác nhau; share_percent tính trên tổng các nhóm.")
    meta.update(overlap=overlap, share=measure != "avg_duration_days")
    return sql, params, meta


def split_plan(measure, group_by, f: Filters):
    """Kế hoạch chia nhỏ khi một câu ads_stats vẫn quá giờ: các lời gọi nhỏ hơn và cách ghép kết quả.

    - Nhiều vùng (hoặc không lọc vùng): mỗi vùng một lời gọi; chiều region (nếu có) thành chính vùng đó.
    - Một vùng, hai chiều: mỗi chiều một lời gọi (hai bảng một chiều thay cho bảng chéo).
    - Một vùng, một chiều: không chia được nữa, phải hỏi người dùng thu hẹp.
    Hàm thuần.
    """
    group_by = list(group_by or [])
    base = f.model_dump(exclude_none=True, mode="json")
    regions = _regions(f.region) or list(REGIONS)
    calls = []
    if len(regions) > 1:
        dims = [d for d in group_by if d != "region"]
        calls = [{"measure": measure, "group_by": dims, "filters": {**base, "region": [r]}} for r in regions]
        if "region" in group_by:
            merge = "Mỗi phần là đúng một vùng: ghép thành cột/bảng theo vùng, số giữ nguyên."
        elif MEASURES[measure].distinct:
            merge = (f"KHÔNG cộng {measure} giữa các vùng (một ID có thể chạy ở nhiều vùng). Trình bày số từng "
                     "vùng và nói rõ không có tổng toàn phạm vi.")
        elif measure == "avg_duration_days":
            merge = "Không cộng, không lấy trung bình của các vùng; trình bày số từng vùng."
        else:
            merge = f"{measure} cộng được giữa các vùng (bản ghi vùng không trùng nhau)."
    elif len(group_by) == 2:
        calls = [{"measure": measure, "group_by": [d], "filters": base} for d in group_by]
        merge = ("Hai bảng một chiều riêng, không dựng lại bảng chéo và không cộng chéo giữa hai bảng. Nói rõ "
                 "bảng chéo quá nặng.")
    else:
        merge = None
    ask = ("Hỏi người dùng thu hẹp, gợi ý 2–3 cách bằng lời thường: một định dạng (văn bản/hình ảnh/video), "
           "một chủ đề, một nước đăng ký, hoặc một khoảng ngày ngắn.")
    return {"suggested_calls": calls, "merge_rule": merge, "if_still_too_slow": ask}


def too_slow_message(exc, plan):
    """Lời báo lỗi khi quá giờ: nêu rõ không gọi lại, kèm kế hoạch chia nhỏ (JSON) để mô hình làm theo."""
    if plan["suggested_calls"]:
        steps = ("KHÔNG gọi lại cùng tham số. Gọi mỗi lời gọi trong suggested_calls đúng một lần rồi ghép theo "
                 "merge_rule. Lời gọi nào vẫn quá giờ thì dừng: trả lời phần đã có, nói rõ phần còn thiếu, rồi "
                 "làm theo if_still_too_slow.")
    else:
        steps = "KHÔNG gọi lại cùng tham số. Không chia nhỏ hơn được nữa: làm theo if_still_too_slow."
    return f"{exc} {steps} Kế hoạch: {json.dumps(plan, ensure_ascii=False)}"


def build_advertiser_list_query(where: Where, limit=10, offset=0):
    """Liệt kê nhà quảng cáo có creative thỏa bộ lọc (ads_lookup what=advertisers không có name).

    Trả (sql, params). Mỗi dòng: thông tin nhà quảng cáo, số creative thỏa bộ lọc ở từng vùng và tổng
    (creative khác nhau), n_matches (tổng số nhà quảng cáo khớp, trước khi cắt trang). Hàm thuần.
    """
    limit = _limit(limit)
    offset = _offset(offset)
    # Cùng cách đếm với ads_stats: chỉ lọc thuộc tính creative trên cả phạm vi thì dòng is_primary là đủ.
    if where.regions is None and not where.per_region:
        total = "COUNT(*) FILTER (WHERE is_primary)"
    else:
        total = "COUNT(DISTINCT creative_id)"
    per_region = ", ".join(f"COUNT(*) FILTER (WHERE region_code = '{r}') AS creatives_{r.lower()}"
                           for r in REGIONS)
    where_sql = (" WHERE " + " AND ".join(where.clauses)) if where.clauses else ""
    sql = (f"WITH g AS (SELECT advertiser_id, {per_region}, {total} AS creatives_total "
           f"FROM ad_facts{where_sql} GROUP BY advertiser_id), "
           "r AS (SELECT g.*, COUNT(*) OVER () AS n_matches FROM g "
           "ORDER BY creatives_total DESC, advertiser_id LIMIT %s OFFSET %s) "
           "SELECT r.advertiser_id, a.advertiser_name, a.advertiser_legal_name, a.advertiser_location, "
           "a.verification_status, r.creatives_de, r.creatives_fr, r.creatives_es, r.creatives_total, "
           "r.n_matches FROM r JOIN advertisers a ON a.advertiser_id = r.advertiser_id "
           "ORDER BY r.creatives_total DESC, r.advertiser_id")
    return sql, [*where.params, limit, offset]


# --- Hạ tầng database --------------------------------------------------------------------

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


def run(sql, params=(), cache=False):
    """Chạy một câu SELECT, trả danh sách dict. Lỗi kết nối/timeout được đổi thành thông báo dễ hiểu.

    cache=True: dùng lại kết quả của đúng câu này nếu ad_facts chưa dựng lại (theo ad_facts_refresh).
    Câu vừa bị ngắt vì quá giờ thì gọi lại trong SLOW_MEMO_SECONDS bị từ chối ngay, không chạy lại.
    """
    key = _key(sql, params)
    with _lock:
        failed_at = _slow.get(key)
    if failed_at is not None and time.time() - failed_at < SLOW_MEMO_SECONDS:
        raise QueryTooSlow(f"Câu truy vấn y hệt vừa bị ngắt vì quá {STATEMENT_TIMEOUT_MS // 1000} giây "
                           f"({round(time.time() - failed_at)} giây trước) nên không chạy lại.")
    conninfo = pg_conninfo()
    conninfo["options"] = (f"-c default_transaction_read_only=on "
                           f"-c statement_timeout={STATEMENT_TIMEOUT_MS} -c lock_timeout=5000")
    version = None
    try:
        with psycopg.connect(**conninfo, row_factory=dict_row) as conn:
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
    rows = [{k: _json(v) for k, v in row.items()} for row in rows]
    if cache and version is not None:
        with _lock:
            _cache[(*key, version)] = rows
            while len(_cache) > CACHE_SIZE:
                _cache.popitem(last=False)
        return [dict(row) for row in rows]
    return rows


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


# --- Tool ---------------------------------------------------------------------------------

@mcp.tool()
def data_info() -> dict:
    """Tình trạng dữ liệu local và danh mục những gì hỏi được.

    Chỉ gọi khi người dùng hỏi dữ liệu mới đến đâu, đã nạp đủ chưa, hoặc hỏi "tôi hỏi được gì";
    câu hỏi số liệu thông thường không cần gọi. Nếu chưa có lượt `full` nào `success` thì database mới chỉ
    có dữ liệu mẫu, mọi số đếm nhỏ hơn thực tế.
    """
    crawls = run("SELECT crawl_id, mode, status, rows_fetched, rows_source, rows_invalid, "
                 "scope_regions, period_start, period_end, started_at, finished_at, "
                 "LEFT(error_message, 300) AS error_message "
                 "FROM crawl_log ORDER BY crawl_id DESC LIMIT 5")
    for row in crawls:
        row["scope_regions"] = list(row["scope_regions"] or [])
    try:
        facts = run("SELECT crawl_id, row_count, refreshed_at, seconds FROM ad_facts_refresh")
    except ToolError:
        facts = []
    return {
        "note": SCOPE_NOTE,
        "crawls": crawls,
        "facts_table": facts[0] if facts else None,
        "hint": ("mode=full là nạp đủ phạm vi; sample/pilot/full-test chỉ là mẫu nhỏ. Số liệu của tool lấy từ "
                 "bảng ad_facts dựng sau lượt crawl facts_table.crawl_id."),
        "measures": {k: v.description for k, v in MEASURES.items()},
        "group_by": {k: v.description for k, v in DIMENSIONS.items()},
        "filters": {k: v.description for k, v in Filters.model_fields.items()},
        "not_available": NOT_AVAILABLE,
    }


Measures = Literal[tuple(MEASURES)]
Dimensions = Literal[tuple(DIMENSIONS)]


@mcp.tool()
def ads_stats(measure: Measures = "creatives", group_by: list[Dimensions] | None = None,
              filters: Filters | None = None, sort: Literal["desc", "asc"] = "desc", limit: int = 10,
              offset: int = 0) -> dict:
    """Thống kê quảng cáo: đếm, phân bố, xếp hạng, tỷ lệ, chuỗi theo ngày/tuần/tháng, so sánh các vùng.

    Ghép 3 phần: measure (đếm gì) + group_by (nhóm theo gì, 0–2 chiều) + filters (lọc gì).
    Kết quả: rows (mỗi dòng có share_percent), total (tổng các nhóm), note (cách đọc số — phải nhắc lại),
    n_groups (tổng số nhóm, không chỉ số dòng trả về), page (phân trang), matched_advertisers (khi lọc theo tên).

    measure: creatives (creative khác nhau), advertisers (nhà quảng cáo khác nhau), region_records
      (bản ghi vùng, cộng được giữa các vùng), records_with_bounds, avg_duration_days.
    group_by: region, region_set, region_count, advertiser, advertiser_location, verification_status,
      ad_format, topic, funded_by, is_grant, has_bounds, impression_group, duration_bucket,
      first_shown_day/week/month/year, last_shown_day/week. Với 2 chiều, share_percent tính trong từng nhóm
      của chiều đầu. Chiều ngày/tuần không có bộ lọc ngày thì tự lọc 01–31/10/2026.
    sort/limit: xếp theo số giảm dần (desc) hoặc tăng dần (asc); chiều thời gian xếp theo thời gian.
      limit 1–50 (chiều thời gian tới 100) là số dòng một trang, áp cho cả chiều 1 và chiều 2.
    offset: phân trang, bỏ qua bao nhiêu nhóm (hai chiều: nhóm của chiều 1), 0–1000. Kết quả có
      page={offset, limit, returned, total, has_more, next_offset}; trang sau gọi lại y hệt với
      offset=next_offset. Người dùng xin nhiều hơn 50 dòng (vd. top 500): trả trang đầu, nói rõ đang hiện
      1–50 trên tổng page.total, mời gõ "xem tiếp"; không tự gọi liền nhiều trang.
    Câu nặng (không lọc vùng) được server tự chia theo vùng rồi ghép, kết quả vẫn chính xác. Nếu vẫn quá
      giờ, lỗi trả về kèm kế hoạch chia nhỏ (suggested_calls, merge_rule): làm theo, không gọi lại y hệt.

    Ví dụ:
    - Tổng số nhà quảng cáo toàn phạm vi: measure=advertisers (không group_by). Theo vùng: group_by=[region].
    - Top 10 nhà quảng cáo ở Đức: measure=creatives, group_by=[advertiser], filters={region:[DE]}.
    - Zalando có bao nhiêu creative ở Đức: filters={advertiser_name:"zalando", region:[DE]}.
    - Top nhà quảng cáo trụ sở Việt Nam: group_by=[advertiser], filters={advertiser_location:[VN]}.
    - Tỷ lệ video ở Pháp: group_by=[ad_format], filters={region:[FR]}.
    - So sánh VIDEO giữa 3 vùng: group_by=[region], filters={ad_format:[VIDEO]}.
    - Creative chạy ở cả 3 vùng: filters={region_count:3}; phân bố theo tập vùng: group_by=[region_set].
    - Creative mới mỗi ngày tháng 10 tại Pháp: group_by=[first_shown_day], filters={region:[FR]}.
    - Đang chạy ngày 15/10 ở Đức: filters={region:[DE], active_from:"2026-10-15", active_to:"2026-10-15"}.
    - Tỷ lệ bản ghi có số lượt hiển thị theo vùng: measure=region_records, group_by=[region, has_bounds].
    - Phân bố lượt hiển thị ở Đức: group_by=[impression_group], filters={region:[DE]}.
    - Creative Google Ad Grants theo vùng: group_by=[region], filters={is_grant:true}.
    """
    f = _filters(filters)
    started = time.monotonic()
    matched = None
    if f.advertiser_name:
        matched = _resolve_advertisers(f.advertiser_name)
    where = build_where(f, [r["advertiser_id"] for r in matched] if matched is not None else None)
    group_by = list(group_by or [])
    for name in group_by:  # chuỗi ngày/tuần không lọc ngày: mặc định lọc theo kỳ dữ liệu
        dim = DIMENSIONS.get(name)
        if name in FINE_TIME_DIMS and not (getattr(f, f"{dim.time_col}_from") or getattr(f, f"{dim.time_col}_to")):
            where.clauses.append(f"{dim.time_col} BETWEEN %s AND %s")
            where.params.extend([PERIOD_START, PERIOD_END])
            where.notes.append(f"Không có bộ lọc ngày nên chỉ lấy {dim.time_col} trong 01–31/10/2026.")
    sql, params, meta = build_stats_query(measure, group_by, where, sort, limit, offset)
    try:
        rows = run(sql, params, cache=True)
    except QueryTooSlow as exc:
        raise ToolError(too_slow_message(exc, split_plan(measure, group_by, f))) from None
    if offset == 0 and (not rows or (not group_by and rows[0]["value"] is None)):
        _ensure_facts()

    result_rows, total, n_groups = [], None, None
    if not group_by:
        total = rows[0]["value"] if rows else 0
        result_rows = [{measure: total}]
    else:
        # Số liệu chung của cả kết quả lấy trước khi cắt trang (khối PAGE_WINDOW có thể rộng hơn trang).
        if rows:
            n_groups = rows[0]["n_groups"]
            if len(group_by) == 1 and meta["share"]:
                total = rows[0]["group_sum"]
        if meta["slice"]:
            rows = rows[meta["slice"][0]:meta["slice"][1]]
        names = _names({r[f"g{group_by.index('advertiser') + 1}"] for r in rows}) if "advertiser" in group_by else {}
        for r in rows:
            out = {}
            for i, dim_name in enumerate(group_by):
                key = r[f"g{i + 1}"]
                out[dim_name] = key
                if dim_name == "advertiser":
                    out["advertiser_name"] = names.get(key)
            out[measure] = r["value"]
            if meta["share"] and r["group_sum"]:
                out["share_percent"] = round(100 * r["value"] / r["group_sum"], 2)
            result_rows.append(out)
        ordered = DIMENSIONS[group_by[0]].order
        if ordered and len(group_by) == 1:
            result_rows.sort(key=lambda row: ordered.index(row[group_by[0]]) if row[group_by[0]] in ordered else 99)

    result = {
        "measure": measure,
        "group_by": group_by,
        "filters": f.model_dump(exclude_none=True, mode="json"),
        "note": " ".join([SCOPE_NOTE, *meta["notes"]]),
        "total": total,
        "n_groups": n_groups,
        "rows": result_rows,
        "elapsed_ms": round(1000 * (time.monotonic() - started)),
    }
    if group_by:
        # Trang tính theo nhóm của chiều 1 (một chiều: mỗi nhóm một dòng).
        returned = len({r[group_by[0]] for r in result_rows}) if len(group_by) == 2 else len(result_rows)
        known = n_groups or 0
        result["page"] = _page(offset, meta["limit"], returned, n_groups, offset + meta["limit"] < known)
        if offset and not result_rows:
            result["note"] += f" offset={offset} vượt quá số nhóm, không còn dòng nào."
    if matched is not None:
        result["matched_advertisers"] = matched
        if not matched:
            result["note"] += f" Không có nhà quảng cáo nào có tên chứa '{f.advertiser_name}'."
    return result


@mcp.tool()
def ads_lookup(what: Literal["advertisers", "creatives"], name: str | None = None,
               filters: Filters | None = None,
               sort: Literal["newest", "oldest", "last_seen", "longest", "most_impressions"] = "newest",
               limit: int = 10, offset: int = 0) -> dict:
    """Tra cứu chi tiết (không phải thống kê).

    what="advertisers": thông tin nhà quảng cáo. Mỗi dòng: advertiser_id, tên, tên pháp lý, nước đăng ký,
      trạng thái xác minh, số creative ở DE/FR/ES và tổng (creative khác nhau). Xếp theo tổng giảm dần.
      Có hai cách: tìm theo tên (name, tìm gần đúng), hoặc không có name mà liệt kê theo filters (vd.
      advertiser_location:[VN], verification_status, region, ad_format...); khi đó số creative chỉ tính
      creative thỏa bộ lọc và có thêm n_matches (tổng số nhà quảng cáo khớp). name chỉ dùng cho tên thật
      của nhà quảng cáo: "trụ sở Việt Nam" là filters.advertiser_location=[VN], không phải name="vietnam".
    what="creatives": liệt kê creative cụ thể kèm link xem quảng cáo, theo filters (giống ads_stats; tên nhà
      quảng cáo đặt ở filters.advertiser_name). Mỗi dòng là một creative tại một vùng: ngày ghi nhận đầu/cuối,
      khoảng lượt hiển thị, tập vùng. sort: newest, oldest, last_seen, longest (khoảng ghi nhận dài nhất),
      most_impressions (cận dưới lượt hiển thị lớn nhất).
    limit: số dòng một trang, 1–50 với advertisers, 1–20 với creatives (mặc định 10).
    offset: phân trang, 0–1000. Kết quả có page={offset, limit, returned, total, has_more, next_offset};
      trang sau gọi lại y hệt với offset=next_offset. Người dùng xin nhiều hơn một trang (vd. 200 quảng
      cáo): trả trang đầu, nói rõ đang hiện bao nhiêu dòng đầu, mời gõ "xem tiếp"; không tự gọi liền nhiều trang.

    Ví dụ: "Zalando đăng ký ở đâu, đã xác minh chưa?" → what=advertisers, name="zalando".
    "Cho xem vài nhà quảng cáo trụ sở Việt Nam" → what=advertisers, filters={advertiser_location:[VN]}.
    "Cho xem 5 quảng cáo video mới nhất của Booking ở Pháp" → what=creatives,
    filters={advertiser_name:"booking", ad_format:[VIDEO], region:[FR]}, sort=newest, limit=5.
    """
    _choice(what, ("advertisers", "creatives"), "what")
    _choice(sort, tuple(LOOKUP_SORTS), "sort")
    limit = _limit(limit, MAX_LOOKUP_CREATIVES if what == "creatives" else MAX_LIMIT)
    offset = _offset(offset)
    f = _filters(filters)
    started = time.monotonic()
    try:
        return _lookup(what, name, f, sort, limit, offset, started)
    except QueryTooSlow as exc:
        raise ToolError(f"{exc} KHÔNG gọi lại cùng tham số. Thêm bộ lọc (vùng, định dạng, chủ đề, khoảng ngày) "
                        "hoặc dùng sort=newest; nếu không rõ nên lọc gì thì hỏi người dùng, gợi ý 2–3 cách.") from None


def _lookup(what, name, f, sort, limit, offset, started):
    extra = None
    if what == "advertisers" and not (name or f.advertiser_name or f.advertiser_id):
        where = build_where(f)
        if not where.clauses:  # không có bộ lọc nào thật sự (kể cả danh sách rỗng): không liệt kê cả phạm vi
            raise ToolError(
                "what='advertisers' cần name (tên thật của nhà quảng cáo, vd. 'zalando'), filters.advertiser_id, "
                "hoặc ít nhất một bộ lọc để liệt kê (vd. filters={advertiser_location:[VN]} cho nhà quảng cáo "
                "trụ sở Việt Nam). Không đặt name là tên nước hay từ khóa chung để thay cho bộ lọc. Nếu câu "
                "hỏi chưa rõ muốn xem nhà quảng cáo nào, hỏi lại người dùng.")
        rows = run(*build_advertiser_list_query(where, limit, offset))
        # Trang rỗng do offset quá lớn thì không biết tổng (n_matches đi kèm từng dòng).
        n_matches = rows[0]["n_matches"] if rows else (0 if offset == 0 else None)
        extra = {"n_matches": n_matches,
                 "page": _page(offset, limit, len(rows), n_matches, offset + limit < (n_matches or 0))}
        for row in rows:
            row.pop("n_matches")
        note = " ".join([SCOPE_NOTE, *where.notes,
                         "Danh sách nhà quảng cáo có creative thỏa bộ lọc, xếp theo số creative thỏa bộ lọc "
                         "giảm dần (creative khác nhau; creatives_total nhỏ hơn hoặc bằng tổng ba vùng). "
                         "n_matches là tổng số nhà quảng cáo khớp, không chỉ số dòng trả về."])
        if not rows:
            note += " Không có nhà quảng cáo nào khớp bộ lọc."
    elif what == "advertisers":
        if name or f.advertiser_name:
            pattern = _like(name or f.advertiser_name)
            match, params = "(a.advertiser_name ILIKE %s OR a.advertiser_legal_name ILIKE %s)", [pattern, pattern]
        else:
            match, params = "a.advertiser_id = ANY(%s)", [list(f.advertiser_id)]
        # Bộ lọc thuộc về nhà quảng cáo vẫn áp dụng khi tìm theo tên (vd. tên chứa "hasaki" và trụ sở VN).
        if f.advertiser_location:
            match += " AND a.advertiser_location = ANY(%s)"
            params.append([c.strip().upper() for c in f.advertiser_location])
        if f.verification_status:
            match += " AND a.verification_status = %s"
            params.append(_choice(f.verification_status.strip().upper(), VERIFICATION, "verification_status"))
        rows = run(
            "WITH m AS (SELECT * FROM advertisers a WHERE " + match + " LIMIT 200) "
            "SELECT m.advertiser_id, m.advertiser_name, m.advertiser_legal_name, m.advertiser_location, "
            "m.verification_status, COUNT(*) FILTER (WHERE x.region_code = 'DE') AS creatives_de, "
            "COUNT(*) FILTER (WHERE x.region_code = 'FR') AS creatives_fr, "
            "COUNT(*) FILTER (WHERE x.region_code = 'ES') AS creatives_es, "
            "COUNT(*) FILTER (WHERE x.is_primary) AS creatives_total "
            "FROM m LEFT JOIN ad_facts x ON x.advertiser_id = m.advertiser_id "
            "GROUP BY 1, 2, 3, 4, 5 ORDER BY creatives_total DESC, m.advertiser_name, m.advertiser_id "
            "LIMIT %s OFFSET %s",
            [*params, limit + 1, offset])
        extra = {"page": _page(offset, limit, min(len(rows), limit), None, len(rows) > limit)}
        rows = rows[:limit]
        note = (SCOPE_NOTE + " Số creative đếm creative khác nhau; một creative có thể chạy ở nhiều vùng nên "
                "creatives_total nhỏ hơn hoặc bằng tổng ba vùng.")
        if not rows:
            note += " Không tìm thấy nhà quảng cáo nào khớp."
    else:
        matched = _resolve_advertisers(f.advertiser_name) if f.advertiser_name else None
        where = build_where(f, [r["advertiser_id"] for r in matched] if matched is not None else None)
        where_sql = (" WHERE " + " AND ".join(where.clauses)) if where.clauses else ""
        order = LOOKUP_SORTS[sort]
        # Khóa phụ (creative_id, region_code) để thứ tự cố định giữa các trang.
        rows = run(
            "SELECT x.creative_id, x.region_code, x.advertiser_id, a.advertiser_name, x.ad_format, x.topic, "
            "x.ad_funded_by, x.is_grant, x.first_shown, x.last_shown, x.lower_bound AS impressions_lower_bound, "
            "x.upper_bound AS impressions_upper_bound, x.region_set, c.creative_page_url "
            "FROM (SELECT * FROM ad_facts" + where_sql + " ORDER BY " + order +
            ", creative_id, region_code LIMIT %s OFFSET %s) x "
            "JOIN advertisers a ON a.advertiser_id = x.advertiser_id "
            "JOIN creatives c ON c.creative_id = x.creative_id "
            "ORDER BY " + order.replace("first_shown", "x.first_shown").replace("last_shown", "x.last_shown")
            .replace("lower_bound", "x.lower_bound") + ", x.creative_id, x.region_code",
            [*where.params, limit + 1, offset])
        extra = {"page": _page(offset, limit, min(len(rows), limit), None, len(rows) > limit)}
        rows = rows[:limit]
        note = " ".join([SCOPE_NOTE, *where.notes,
                         "Khoảng lượt hiển thị là của cả kỳ thống kê nguồn, không riêng tháng 10."])
        if matched is not None and not matched:
            note += f" Không có nhà quảng cáo nào có tên chứa '{f.advertiser_name}'."

    result = {"what": what, "note": note, "rows": rows, **(extra or {}),
              "elapsed_ms": round(1000 * (time.monotonic() - started))}
    if what == "creatives" and matched is not None:
        result["matched_advertisers"] = matched
    return result


# --- Chạy server --------------------------------------------------------------------------

def parse_args(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description="MCP DAC Ads: stdio (mặc định) hoặc HTTP cho app chat.")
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
