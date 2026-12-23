"""Precomputed totals for the week 2 MCP tools (db/migrations/04_aggregates.sql), now kept for comparison only.

The data only changes when the crawler loads it, so counting once per load lets a tool read hundreds or thousands
of rows instead of scanning 37-45 million (measured 11/11/2026: 5 of 9 calls took more than 50 seconds).

Counts keep the exact meaning of the Q01-Q15 SQL (docs/week01/business-questions.md):
- Per region, each creative has exactly one record (key creative_id, region_code), so COUNT(*) equals the number of
  distinct creatives.
- 'ALL' counts distinct creatives/advertisers over the whole scope; it is not the sum of the regions.
"""

import time

from common.settings import ROOT

DDL_PATH = ROOT / "db" / "migrations" / "04_aggregates.sql"
AGG_TABLES = ("agg_overview", "agg_advertiser_creatives", "agg_advertiser_dim",
              "agg_creative_dim", "agg_daily", "agg_lower_bound")

SCOPE = ("r.region_code = ANY(%(regions)s) AND r.first_shown <= %(end)s "
         "AND r.last_shown >= %(start)s")

# Temporary tables (UNLOGGED, dropped at the end). agg_scoped: every region record in scope with its creative
# attributes. agg_scoped_all: every creative with at least one region record in scope.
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

# Order matters: agg_advertiser_dim and agg_overview read agg_advertiser_creatives.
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
    """Rebuild every aggregate table. Data is replaced in one transaction: a tool reading meanwhile either sees the
    complete old numbers or waits for the lock (and gives up after 5 seconds with a clear message).
    """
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
