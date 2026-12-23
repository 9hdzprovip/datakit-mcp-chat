
-- =====================================================
-- DAC INTERNSHIP - WEEK 01
-- Local PostgreSQL Database Schema
-- Source: Google Ads Transparency Center (BigQuery)
-- Database: ads_local
-- PostgreSQL Version: 17
-- =====================================================


-- =====================================================
-- 1. ADVERTISERS
-- Stores advertiser information from BigQuery
-- =====================================================

CREATE TABLE advertisers (
    advertiser_id TEXT PRIMARY KEY,

    advertiser_name TEXT,
    advertiser_legal_name TEXT,
    advertiser_location TEXT,
    verification_status TEXT,

    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);


-- =====================================================
-- 2. CREATIVES
-- Stores advertising creative information
-- =====================================================

CREATE TABLE creatives (
    creative_id TEXT PRIMARY KEY,

    advertiser_id TEXT NOT NULL,

    creative_page_url TEXT,
    ad_format TEXT,
    topic TEXT,

    is_funded_by_google_ad_grants BOOLEAN,
    ad_funded_by TEXT,

    -- Legacy columns: kept for compatibility; the crawler leaves them NULL.
    -- Source dates are stored in creative_regions.
    first_shown DATE,
    last_shown DATE,

    updated_at TIMESTAMPTZ DEFAULT NOW(),

    CONSTRAINT fk_creative_advertiser
        FOREIGN KEY (advertiser_id)
        REFERENCES advertisers(advertiser_id)
);


-- =====================================================
-- 3. CREATIVE_REGIONS
-- Stores regional statistics for each creative
-- BigQuery source: region_stats (REPEATED RECORD)
-- =====================================================

CREATE TABLE creative_regions (
    creative_id TEXT NOT NULL,
    region_code TEXT NOT NULL,

    first_shown DATE,
    last_shown DATE,

    times_shown_start_date DATE,
    times_shown_end_date DATE,
    times_shown_availability_date DATE,

    times_shown_lower_bound BIGINT,
    times_shown_upper_bound BIGINT,

    CONSTRAINT pk_creative_regions
        PRIMARY KEY (creative_id, region_code),

    CONSTRAINT fk_region_creative
        FOREIGN KEY (creative_id)
        REFERENCES creatives(creative_id)
        ON DELETE CASCADE
);


-- =====================================================
-- 4. CRAWL_LOG
-- Tracks BigQuery-to-PostgreSQL crawling executions
-- =====================================================

CREATE TABLE crawl_log (
    crawl_id BIGINT GENERATED ALWAYS AS IDENTITY
        PRIMARY KEY,

    started_at TIMESTAMPTZ DEFAULT NOW(),
    finished_at TIMESTAMPTZ,

    status TEXT NOT NULL DEFAULT 'running',

    rows_fetched INTEGER DEFAULT 0,
    error_message TEXT,

    -- Scope and counts of each crawl run (also in db/migrations/02_crawl_log_scope.sql)
    mode TEXT,
    scope_regions TEXT[],
    period_start DATE,
    period_end DATE,
    rows_source INTEGER,
    rows_invalid INTEGER,
    bytes_billed BIGINT,
    source_ref TEXT,   -- snapshot/source table that was read (db/migrations/03_indexes_source_ref.sql)

    CONSTRAINT chk_crawl_status
        CHECK (
            status IN ('running', 'success', 'failed')
        )
);


-- =====================================================
-- 5. INDEXES
-- Improve performance for frequent query patterns
-- =====================================================

-- Find creatives by advertiser
CREATE INDEX idx_creatives_advertiser
    ON creatives(advertiser_id);

-- Filter region records by region, then by date (Q11–Q13, Q15).
-- Also serves region-only filters. creatives.first_shown is a legacy
-- always-NULL column, so it has no index.
CREATE INDEX idx_regions_region_first
    ON creative_regions(region_code, first_shown);

CREATE INDEX idx_regions_region_last
    ON creative_regions(region_code, last_shown);

-- Search crawl execution history
CREATE INDEX idx_crawl_log_started_at
    ON crawl_log(started_at);


-- =====================================================
-- END OF SCHEMA
-- =====================================================
