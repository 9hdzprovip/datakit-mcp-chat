"""Bảng tổng hợp sẵn cho MCP tool (db/migrations/04_aggregates.sql).

Dữ liệu chỉ đổi khi crawler nạp lại, nên đếm một lần sau mỗi lần nạp; tool chỉ đọc vài trăm đến
vài nghìn dòng thay vì quét 37–45 triệu dòng (đo ngày 11/11/2026: 5/9 lần gọi vượt 50 giây).

Cách đếm giữ đúng nghĩa SQL gốc Q01–Q15 (docs/week01/business-questions.md):
- Theo từng vùng, mỗi creative có đúng một bản ghi (khóa creative_id, region_code), nên COUNT(*)
  bằng số creative khác nhau.
- 'ALL' đếm creative/nhà quảng cáo khác nhau trên toàn phạm vi, không cộng các vùng.
"""

import time

from crawler.settings import ROOT

DDL_PATH = ROOT / "db" / "migrations" / "04_aggregates.sql"
AGG_TABLES = ("agg_overview", "agg_advertiser_creatives", "agg_advertiser_dim",
              "agg_creative_dim", "agg_daily", "agg_lower_bound")

SCOPE = ("r.region_code = ANY(%(regions)s) AND r.first_shown <= %(end)s "
         "AND r.last_shown >= %(start)s")

# Bảng trung gian (UNLOGGED, xóa khi xong). agg_scoped: mỗi bản ghi vùng trong phạm vi kèm thuộc
# tính creative. agg_scoped_all: mỗi creative có ít nhất một bản ghi vùng trong phạm vi.
SCOPED_SQL = [
    "DROP TABLE IF EXISTS agg_scoped, agg_scoped_all",
    "CREATE UNLOGGED TABLE agg_scoped AS "
    "SELECT r.region_code, r.creative_id, c.advertiser_id, c.ad_format, c.topic, c.ad_funded_by, "
    "c.is_funded_by_google_ad_grants AS is_grant, r.first_shown, r.last_shown, "
    "r.times_shown_lower_bound AS lower_bound, "
    "(r.times_shown_lower_bound IS NOT NULL AND r.times_shown_upper_bound IS NOT NULL) AS has_bounds "
    f"FROM creative_regions r JOIN creatives c USING (creative_id) WHERE {SCOPE}",
    "CREATE UNLOGGED TABLE agg_scoped_all AS "
    "SELECT c.creative_id, c.advertiser_id, c.ad_format, c.topic, c.ad_funded_by, "
    "c.is_funded_by_google_ad_grants AS is_grant FROM creatives c "
    f"WHERE EXISTS (SELECT 1 FROM creative_regions r WHERE r.creative_id = c.creative_id AND {SCOPE})",
    "ANALYZE agg_scoped",
    "ANALYZE agg_scoped_all",
]

LOWER_BOUND_GROUP = (
    "CASE WHEN lower_bound IS NULL THEN 'UNKNOWN' WHEN lower_bound < 0 THEN 'INVALID' "
    "WHEN lower_bound < 1000 THEN '0-999' WHEN lower_bound < 10000 THEN '1000-9999' "
    "WHEN lower_bound < 100000 THEN '10000-99999' ELSE '100000+' END"
)

# Thứ tự quan trọng: agg_advertiser_dim và agg_overview đọc agg_advertiser_creatives.
FILL_SQL = [
    ("agg_advertiser_creatives",
     "INSERT INTO agg_advertiser_creatives "
     "SELECT region_code, advertiser_id, COUNT(*) FROM agg_scoped GROUP BY 1, 2 "
     "UNION ALL SELECT 'ALL', advertiser_id, COUNT(*) FROM agg_scoped_all GROUP BY 2"),
    ("agg_advertiser_dim",
     "INSERT INTO agg_advertiser_dim "
     "SELECT x.region_code, d.dim, d.value, COUNT(*) FROM agg_advertiser_creatives x "
     "JOIN advertisers a USING (advertiser_id) CROSS JOIN LATERAL (VALUES "
     "('location', COALESCE(a.advertiser_location, 'UNKNOWN')), "
     "('verification_status', COALESCE(a.verification_status, 'UNKNOWN'))) d(dim, value) "
     "GROUP BY 1, 2, 3"),
    ("agg_creative_dim",
     "INSERT INTO agg_creative_dim "
     "SELECT s.region_code, d.dim, d.value, COUNT(*) FROM ("
     "SELECT region_code, ad_format, topic, ad_funded_by FROM agg_scoped UNION ALL "
     "SELECT 'ALL', ad_format, topic, ad_funded_by FROM agg_scoped_all) s "
     "CROSS JOIN LATERAL (VALUES ('ad_format', COALESCE(s.ad_format, 'UNKNOWN')), "
     "('topic', COALESCE(s.topic, 'UNKNOWN')), ('funded_by', COALESCE(s.ad_funded_by, 'UNKNOWN'))) "
     "d(dim, value) GROUP BY 1, 2, 3"),
    ("agg_daily",
     "INSERT INTO agg_daily "
     "SELECT region_code, d.kind, d.day, COUNT(*) FROM agg_scoped CROSS JOIN LATERAL (VALUES "
     "('first_shown', first_shown), ('last_shown', last_shown)) d(kind, day) "
     "WHERE d.day IS NOT NULL GROUP BY 1, 2, 3"),
    ("agg_lower_bound",
     f"INSERT INTO agg_lower_bound SELECT region_code, {LOWER_BOUND_GROUP}, COUNT(*) "
     "FROM agg_scoped GROUP BY 1, 2"),
    ("agg_overview",
     "INSERT INTO agg_overview "
     "SELECT s.region_code, (SELECT COUNT(*) FROM agg_advertiser_creatives x "
     "WHERE x.region_code = s.region_code), s.creatives, s.grant_creatives, s.records, s.bounds FROM ("
     "SELECT region_code, COUNT(*) AS creatives, COUNT(*) FILTER (WHERE is_grant) AS grant_creatives, "
     "COUNT(*) AS records, COUNT(*) FILTER (WHERE has_bounds) AS bounds FROM agg_scoped GROUP BY 1 "
     "UNION ALL SELECT 'ALL', (SELECT COUNT(*) FROM agg_scoped_all), "
     "(SELECT COUNT(*) FROM agg_scoped_all WHERE is_grant), "
     "COUNT(*), COUNT(*) FILTER (WHERE has_bounds) FROM agg_scoped) s"),
]


def refresh_aggregates(conn, regions, start, end, crawl_id=None, log=print):
    """Tính lại toàn bộ bảng tổng hợp. Thay dữ liệu trong một transaction: tool đọc giữa chừng
    vẫn thấy bộ số cũ đầy đủ, hoặc chờ khóa (tool tự ngắt sau 5 giây với thông báo rõ)."""
    started = time.monotonic()
    params = {"regions": list(regions), "start": start, "end": end}
    conn.execute(DDL_PATH.read_text(encoding="utf-8"))
    conn.execute("SET work_mem = '256MB'")
    for sql in SCOPED_SQL:
        conn.execute(sql, params if "%(" in sql else None)
    log(f"  đã lọc phạm vi ({time.monotonic() - started:.0f}s)")
    counts = {}
    try:
        with conn.transaction():
            conn.execute(f"TRUNCATE {', '.join(AGG_TABLES)}")
            for table, sql in FILL_SQL:
                counts[table] = conn.execute(sql).rowcount
                log(f"  {table}: {counts[table]:,} dòng ({time.monotonic() - started:.0f}s)")
            conn.execute(
                "INSERT INTO agg_refresh (id, crawl_id, scope_regions, period_start, period_end, "
                "refreshed_at, seconds) VALUES (1, %(crawl_id)s, %(regions)s, %(start)s, %(end)s, NOW(), "
                "%(seconds)s) ON CONFLICT (id) DO UPDATE SET crawl_id = EXCLUDED.crawl_id, "
                "scope_regions = EXCLUDED.scope_regions, period_start = EXCLUDED.period_start, "
                "period_end = EXCLUDED.period_end, refreshed_at = EXCLUDED.refreshed_at, "
                "seconds = EXCLUDED.seconds",
                {**params, "crawl_id": crawl_id, "seconds": round(time.monotonic() - started)})
    finally:
        conn.execute("DROP TABLE IF EXISTS agg_scoped, agg_scoped_all")
    for table in AGG_TABLES:
        conn.execute(f"ANALYZE {table}")
    counts["seconds"] = round(time.monotonic() - started)
    return counts
