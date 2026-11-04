
-- 1. Advertisers
CREATE TABLE advertisers (
    advertiser_id TEXT PRIMARY KEY,
    advertiser_name TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- 2. Creatives
CREATE TABLE creatives (
    creative_id TEXT PRIMARY KEY,
    advertiser_id TEXT NOT NULL,
    ad_format TEXT,
    first_shown DATE,
    last_shown DATE,
    updated_at TIMESTAMPTZ DEFAULT NOW(),

    CONSTRAINT fk_creative_advertiser
        FOREIGN KEY (advertiser_id)
        REFERENCES advertisers(advertiser_id)
);

-- 3. Creative Regions
CREATE TABLE creative_regions (
    creative_id TEXT NOT NULL,
    region_code TEXT NOT NULL,

    PRIMARY KEY (creative_id, region_code),

    CONSTRAINT fk_region_creative
        FOREIGN KEY (creative_id)
        REFERENCES creatives(creative_id)
        ON DELETE CASCADE
);

-- 4. Crawl Log
CREATE TABLE crawl_log (
    crawl_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    started_at TIMESTAMPTZ DEFAULT NOW(),
    finished_at TIMESTAMPTZ,
    status TEXT NOT NULL DEFAULT 'running',
    rows_fetched INTEGER DEFAULT 0,
    error_message TEXT,

    CONSTRAINT chk_crawl_status
        CHECK (status IN ('running', 'success', 'failed'))
);

-- 5. Indexes
CREATE INDEX idx_creatives_advertiser
    ON creatives(advertiser_id);

CREATE INDEX idx_creatives_first_shown
    ON creatives(first_shown);

CREATE INDEX idx_regions_region_code
    ON creative_regions(region_code);

CREATE INDEX idx_crawl_log_started_at
    ON crawl_log(started_at);
