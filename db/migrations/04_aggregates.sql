-- Precomputed aggregates for the MCP tools: data only changes when the crawler reloads, so count once
-- (ads/crawler/aggregates.py) instead of scanning 37-45 million rows on every tool call.
-- region_code = 'ALL' is the whole scope; it counts distinct IDs, so it is not the sum of the regions.
-- Run once on an existing database; a new database created from 01_schema.sql already has these tables.

CREATE TABLE IF NOT EXISTS agg_refresh (
    id            SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    crawl_id      INTEGER,
    scope_regions TEXT[] NOT NULL,
    period_start  DATE NOT NULL,
    period_end    DATE NOT NULL,
    refreshed_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    seconds       INTEGER
);

-- Q01, Q05, Q08, Q10, Q14
CREATE TABLE IF NOT EXISTS agg_overview (
    region_code         TEXT PRIMARY KEY,
    advertisers         BIGINT NOT NULL,
    creatives           BIGINT NOT NULL,
    grant_creatives     BIGINT NOT NULL,
    region_records      BIGINT NOT NULL,
    records_with_bounds BIGINT NOT NULL
);

-- Q02, Q11: creatives per advertiser and region
CREATE TABLE IF NOT EXISTS agg_advertiser_creatives (
    region_code     TEXT NOT NULL,
    advertiser_id   TEXT NOT NULL,
    total_creatives BIGINT NOT NULL,
    PRIMARY KEY (region_code, advertiser_id)
);
CREATE INDEX IF NOT EXISTS idx_agg_advertiser_top
    ON agg_advertiser_creatives (region_code, total_creatives DESC, advertiser_id);

-- Q03, Q04: dim = location | verification_status
CREATE TABLE IF NOT EXISTS agg_advertiser_dim (
    region_code       TEXT NOT NULL,
    dim               TEXT NOT NULL,
    value             TEXT NOT NULL,
    total_advertisers BIGINT NOT NULL,
    PRIMARY KEY (region_code, dim, value)
);

-- Q06, Q07, Q09: dim = ad_format | topic | funded_by
CREATE TABLE IF NOT EXISTS agg_creative_dim (
    region_code     TEXT NOT NULL,
    dim             TEXT NOT NULL,
    value           TEXT NOT NULL,
    total_creatives BIGINT NOT NULL,
    PRIMARY KEY (region_code, dim, value)
);

-- Q12, Q13: kind = first_shown | last_shown; per region only
CREATE TABLE IF NOT EXISTS agg_daily (
    region_code     TEXT NOT NULL,
    kind            TEXT NOT NULL,
    day             DATE NOT NULL,
    total_creatives BIGINT NOT NULL,
    PRIMARY KEY (region_code, kind, day)
);

-- Q15: per region only
CREATE TABLE IF NOT EXISTS agg_lower_bound (
    region_code       TEXT NOT NULL,
    lower_bound_group TEXT NOT NULL,
    total_creatives   BIGINT NOT NULL,
    PRIMARY KEY (region_code, lower_bound_group)
);
