"""Bảng phẳng ad_facts cho MCP tool (db/migrations/05_facts.sql).

Mỗi dòng là một bản ghi vùng trong phạm vi, kèm thuộc tính creative và nhà quảng cáo. Tool lọc/nhóm
trực tiếp trên bảng này nên không phải JOIN bảng creatives (9,8 GB): đó là phần làm câu hỏi chậm
20–30 giây khi đọc bảng gốc (đo ngày 13/11/2026).

Dữ liệu chỉ đổi khi crawler nạp lại, nên dựng lại toàn bộ sau mỗi lần nạp, trong một transaction:
tool đọc giữa chừng phải chờ khóa và tự ngắt sau 5 giây với thông báo rõ ràng.
"""

import time

from crawler.settings import ROOT

DDL_PATH = ROOT / "db" / "migrations" / "05_facts.sql"

# Giống crawler/aggregates.py và sql/source_scope.sql: bản ghi vùng giao với kỳ [start, end].
SCOPE = ("r.region_code = ANY(%(regions)s) AND r.first_shown <= %(end)s "
         "AND r.last_shown >= %(start)s")

# Tập vùng của mỗi creative trong phạm vi (vd. 'DE+FR'), tính trước để INSERT chỉ cần JOIN theo khóa.
REGION_SETS_SQL = [
    "DROP TABLE IF EXISTS facts_region_sets",
    "CREATE UNLOGGED TABLE facts_region_sets AS "
    "SELECT creative_id, COUNT(*)::SMALLINT AS region_count, "
    "string_agg(region_code, '+' ORDER BY region_code) AS region_set "
    f"FROM creative_regions r WHERE {SCOPE} GROUP BY creative_id",
    "ALTER TABLE facts_region_sets ADD PRIMARY KEY (creative_id)",
    "ANALYZE facts_region_sets",
]

FACT_COLUMNS = (
    "region_code", "creative_id", "advertiser_id", "advertiser_location", "verification_status",
    "ad_format", "topic", "ad_funded_by", "is_grant", "first_shown", "last_shown", "lower_bound",
    "upper_bound", "region_count", "region_set", "is_primary",
)

INSERT_SQL = (
    f"INSERT INTO ad_facts ({', '.join(FACT_COLUMNS)}) SELECT r.region_code, r.creative_id, c.advertiser_id, "
    "a.advertiser_location, a.verification_status, c.ad_format, c.topic, c.ad_funded_by, "
    "c.is_funded_by_google_ad_grants, r.first_shown, r.last_shown, "
    "r.times_shown_lower_bound, r.times_shown_upper_bound, s.region_count, s.region_set, "
    "r.region_code = split_part(s.region_set, '+', 1) "
    "FROM creative_regions r JOIN creatives c USING (creative_id) "
    "JOIN advertisers a ON a.advertiser_id = c.advertiser_id "
    f"JOIN facts_region_sets s ON s.creative_id = r.creative_id WHERE {SCOPE}"
)

# Index phụ, tạo sau khi nạp (nhanh hơn cập nhật index từng dòng). Khóa chính có sẵn trong DDL.
INDEXES = {
    "idx_ad_facts_first_shown": "(first_shown)",
    "idx_ad_facts_last_shown": "(last_shown)",
    "idx_ad_facts_advertiser": "(advertiser_id)",
}


def refresh_facts(conn, regions, start, end, crawl_id=None, log=print):
    """Dựng lại ad_facts từ creative_regions/creatives/advertisers. Trả số dòng và thời gian."""
    started = time.monotonic()
    params = {"regions": list(regions), "start": start, "end": end}

    def step(message):
        log(f"  {message} ({time.monotonic() - started:.0f}s)")

    conn.execute(DDL_PATH.read_text(encoding="utf-8"))
    conn.execute("SET work_mem = '512MB'")
    conn.execute("SET maintenance_work_mem = '1GB'")
    for sql in REGION_SETS_SQL:
        conn.execute(sql, params if "%(" in sql else None)
    step("đã tính tập vùng của từng creative")
    try:
        with conn.transaction():
            conn.execute("TRUNCATE ad_facts")
            for name in INDEXES:
                conn.execute(f"DROP INDEX IF EXISTS {name}")
            rows = conn.execute(INSERT_SQL, params).rowcount
            step(f"đã nạp {rows:,} dòng")
            for name, cols in INDEXES.items():
                conn.execute(f"CREATE INDEX {name} ON ad_facts {cols}")
            step("đã tạo index")
            conn.execute(
                "INSERT INTO ad_facts_refresh (id, crawl_id, scope_regions, period_start, period_end, "
                "row_count, refreshed_at, seconds) VALUES (1, %(crawl_id)s, %(regions)s, %(start)s, "
                "%(end)s, %(rows)s, NOW(), %(seconds)s) ON CONFLICT (id) DO UPDATE SET "
                "crawl_id = EXCLUDED.crawl_id, scope_regions = EXCLUDED.scope_regions, "
                "period_start = EXCLUDED.period_start, period_end = EXCLUDED.period_end, "
                "row_count = EXCLUDED.row_count, refreshed_at = EXCLUDED.refreshed_at, "
                "seconds = EXCLUDED.seconds",
                {**params, "crawl_id": crawl_id, "rows": rows,
                 "seconds": round(time.monotonic() - started)})
    finally:
        conn.execute("DROP TABLE IF EXISTS facts_region_sets")
    conn.execute("ANALYZE ad_facts")
    step("đã ANALYZE")
    return {"rows": rows, "seconds": round(time.monotonic() - started)}
