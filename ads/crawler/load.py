"""Write to PostgreSQL: crawl_log and UPSERT of the 3 tables.

UPSERT rules (docs/week01/database-design.md): update by key; fetched fields replace old values, NULL included;
`updated_at` is set explicitly; creatives.first_shown/last_shown (legacy columns) are left alone.
"""

TABLES = ("advertisers", "creatives", "creative_regions")

ADVERTISER_COLS = ("advertiser_id", "advertiser_name", "advertiser_legal_name",
                   "advertiser_location", "verification_status")
CREATIVE_COLS = ("creative_id", "advertiser_id", "creative_page_url", "ad_format", "topic",
                 "is_funded_by_google_ad_grants", "ad_funded_by")
REGION_COLS = ("creative_id", "region_code", "first_shown", "last_shown",
               "times_shown_start_date", "times_shown_end_date", "times_shown_availability_date",
               "times_shown_lower_bound", "times_shown_upper_bound")

# (table, columns, key, has updated_at), parents first
TARGETS = (
    ("advertisers", ADVERTISER_COLS, ("advertiser_id",), True),
    ("creatives", CREATIVE_COLS, ("creative_id",), True),
    ("creative_regions", REGION_COLS, ("creative_id", "region_code"), False),
)


def upsert_sql(table, cols, key, touch_updated_at, source=None):
    """INSERT ... ON CONFLICT DO UPDATE. `source` defaults to VALUES (%s, ...)."""
    source = source or "VALUES (" + ", ".join(["%s"] * len(cols)) + ")"
    updates = [f"{c} = EXCLUDED.{c}" for c in cols if c not in key]
    if touch_updated_at:
        updates.append("updated_at = NOW()")
    return (f"INSERT INTO {table} ({', '.join(cols)}) {source} "
            f"ON CONFLICT ({', '.join(key)}) DO UPDATE SET {', '.join(updates)}")


def start_crawl(conn, mode, regions, start, end, source_ref=None):
    row = conn.execute(
        "INSERT INTO crawl_log (status, mode, scope_regions, period_start, period_end, source_ref) "
        "VALUES ('running', %s, %s, %s, %s, %s) RETURNING crawl_id",
        (mode, list(regions), start, end, source_ref),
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
    """Load a pilot result (ads.crawler.transform.Extracted). Call it inside a transaction."""
    data = {
        "advertisers": [(k, *v) for k, v in extracted.advertisers.items()],
        "creatives": [(k, *v) for k, v in extracted.creatives.items()],
        "creative_regions": [(c, r, *v) for (c, r), v in extracted.regions.items()],
    }
    with conn.cursor() as cur:
        for table, cols, key, touch in TARGETS:
            cur.executemany(upsert_sql(table, cols, key, touch), data[table])
