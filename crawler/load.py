"""Ghi dữ liệu vào PostgreSQL: crawl_log và UPSERT 3 bảng trong một transaction."""

TABLES = ("advertisers", "creatives", "creative_regions")

UPSERT_ADVERTISER = """
INSERT INTO advertisers (advertiser_id, advertiser_name, advertiser_legal_name,
                         advertiser_location, verification_status)
VALUES (%s, %s, %s, %s, %s)
ON CONFLICT (advertiser_id) DO UPDATE SET
    advertiser_name       = EXCLUDED.advertiser_name,
    advertiser_legal_name = EXCLUDED.advertiser_legal_name,
    advertiser_location   = EXCLUDED.advertiser_location,
    verification_status   = EXCLUDED.verification_status,
    updated_at            = NOW()
"""

# Không đụng first_shown/last_shown của creatives: cột cũ, crawler để NULL.
UPSERT_CREATIVE = """
INSERT INTO creatives (creative_id, advertiser_id, creative_page_url, ad_format, topic,
                       is_funded_by_google_ad_grants, ad_funded_by)
VALUES (%s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (creative_id) DO UPDATE SET
    advertiser_id                 = EXCLUDED.advertiser_id,
    creative_page_url             = EXCLUDED.creative_page_url,
    ad_format                     = EXCLUDED.ad_format,
    topic                         = EXCLUDED.topic,
    is_funded_by_google_ad_grants = EXCLUDED.is_funded_by_google_ad_grants,
    ad_funded_by                  = EXCLUDED.ad_funded_by,
    updated_at                    = NOW()
"""

UPSERT_REGION = """
INSERT INTO creative_regions (creative_id, region_code, first_shown, last_shown,
                              times_shown_start_date, times_shown_end_date,
                              times_shown_availability_date,
                              times_shown_lower_bound, times_shown_upper_bound)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (creative_id, region_code) DO UPDATE SET
    first_shown                   = EXCLUDED.first_shown,
    last_shown                    = EXCLUDED.last_shown,
    times_shown_start_date        = EXCLUDED.times_shown_start_date,
    times_shown_end_date          = EXCLUDED.times_shown_end_date,
    times_shown_availability_date = EXCLUDED.times_shown_availability_date,
    times_shown_lower_bound       = EXCLUDED.times_shown_lower_bound,
    times_shown_upper_bound       = EXCLUDED.times_shown_upper_bound
"""


def start_crawl(conn, mode, regions, start, end):
    row = conn.execute(
        "INSERT INTO crawl_log (status, mode, scope_regions, period_start, period_end) "
        "VALUES ('running', %s, %s, %s, %s) RETURNING crawl_id",
        (mode, list(regions), start, end),
    ).fetchone()
    return row[0]


def finish_crawl(conn, crawl_id, status, stats, error=None):
    conn.execute(
        "UPDATE crawl_log SET status = %s, finished_at = NOW(), rows_fetched = %s, "
        "rows_source = %s, rows_invalid = %s, bytes_billed = %s, error_message = %s "
        "WHERE crawl_id = %s",
        (status, stats.get("rows_loaded", 0), stats.get("rows_source", 0),
         stats.get("rows_invalid", 0), stats.get("bytes_billed", 0),
         (error or "")[:2000] or None, crawl_id),
    )


def table_counts(conn):
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}


def upsert(conn, extracted):
    """Nạp theo thứ tự cha → con. Gọi bên trong transaction."""
    with conn.cursor() as cur:
        cur.executemany(UPSERT_ADVERTISER, [(k, *v) for k, v in extracted.advertisers.items()])
        cur.executemany(UPSERT_CREATIVE, [(k, *v) for k, v in extracted.creatives.items()])
        cur.executemany(UPSERT_REGION, [(c, r, *v) for (c, r), v in extracted.regions.items()])
