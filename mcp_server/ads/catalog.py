"""Danh mục: phạm vi dữ liệu, giới hạn trả về, thước đo, chiều nhóm và bộ lọc.

Mô hình không viết SQL: mỗi thước đo, chiều nhóm, bộ lọc là một mục ở đây, ánh xạ sang biểu thức SQL viết
sẵn; giá trị người dùng luôn truyền bằng tham số (xem queries.build_where).
"""

from dataclasses import dataclass
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

REGIONS = ("DE", "FR", "ES")
PERIOD_START, PERIOD_END = date(2026, 10, 1), date(2026, 10, 31)
SCOPE_NOTE = "Phạm vi: DE/FR/ES, bản ghi vùng có thời gian quảng cáo giao với 01–31/10/2026."
MAX_LIMIT = 50            # số dòng một trang của ads_stats và danh sách nhà quảng cáo
MAX_TIME_ROWS = 100       # chuỗi theo ngày/tuần: đủ cho 3 tháng
MAX_ROWS = 300            # tổng số dòng một lần trả (khi nhóm theo 2 chiều)
MAX_LOOKUP_CREATIVES = 20  # danh sách creative kèm link dài: trang nhỏ hơn để mô hình in được hết
MAX_OFFSET = 1000         # lật trang tối đa tới dòng 1000; sâu hơn thì nên lọc hẹp lại
PAGE_WINDOW = 500         # ads_stats một chiều lấy cả khối 500 hạng rồi cache, lật trang không phải chạy lại
MAX_NAME_MATCHES = 20     # advertiser_name khớp quá số này thì yêu cầu hỏi cụ thể hơn
# ads_export: cần nhiều hơn MAX_OFFSET dòng (cả danh sách, hạng ở giữa/cuối bảng) thì xuất file CSV thay vì lật trang.
MAX_EXPORT_ROWS = 1_000_000   # giới hạn dòng của Excel là 1.048.576
EXPORT_TTL_HOURS = 24         # file cũ hơn thì bị xóa ở lần xuất sau, link hết hạn
# Kiểu chia theo vùng bật sẵn khi không lọc vùng (xem build_stats_query); chọn theo số đo của
# scripts/bench_split.py (27/11/2026, data/week04/bench_split.json): chỉ concat nhanh hơn rõ
# (nhà quảng cáo × chủ đề × vùng 74,3 → 13,0 s; × vùng 21,6 → 9,2 s). union lúc nhanh lúc chậm hơn nhiều
# (nhóm lượt hiển thị 9,9 → 48,1 s), sum chậm hơn 1–3 s: không bật, câu quá giờ đi qua split_plan.
AUTO_SPLIT = {"concat"}
# Tổ hợp (measure, group_by) đã đo là quá 50 giây khi chạy cả phạm vi, không bộ lọc (cùng file đo ở trên, cột
# "gộp"). Đúng điều kiện đó thì không chạy thử (khỏi chờ 50 giây vô ích) mà trả ngay kế hoạch chia phần. Có bộ lọc
# thì chưa đo nên vẫn chạy bình thường; quá giờ thì cũng ra kế hoạch chia phần như mọi câu khác.
KNOWN_HEAVY = {
    ("advertisers", frozenset({"duration_bucket", "impression_group"})): "82,8 giây",
    ("advertisers", frozenset({"duration_bucket"})): "58,7 giây",
    ("creatives", frozenset({"impression_group"})): "quá 120 giây",
    ("creatives", frozenset({"first_shown_year", "advertiser"})): "quá 120 giây",
}
REGION_NAMES = {"DE": "Đức (DE)", "FR": "Pháp (FR)", "ES": "Tây Ban Nha (ES)"}
FORMATS = ("TEXT", "IMAGE", "VIDEO")
VERIFICATION = ("VERIFIED", "UNVERIFIED")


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
