-- Flat table for the MCP tools (ads/crawler/facts.py): one row per in-scope region record, with the creative
-- and advertiser attributes copied in, so tools can count/filter/group freely without joining creatives
-- (9.8 GB). Rebuilt completely after each load, never UPSERTed.
-- Partitioned by region because almost every question filters or groups by region.
-- Run once on an existing database; the crawler also runs this file before building the table.

CREATE TABLE IF NOT EXISTS ad_facts (
    region_code         TEXT NOT NULL,
    creative_id         TEXT NOT NULL,
    advertiser_id       TEXT NOT NULL,
    advertiser_location TEXT,
    verification_status TEXT,
    ad_format           TEXT,
    topic               TEXT,
    ad_funded_by        TEXT,
    is_grant            BOOLEAN,
    first_shown         DATE,
    last_shown          DATE,
    lower_bound         BIGINT,
    upper_bound         BIGINT,
    -- Number of in-scope regions the creative ran in, and the set (e.g. 'DE+FR'), to ask "ran in all 3 regions".
    region_count        SMALLINT NOT NULL,
    region_set          TEXT NOT NULL,
    -- TRUE on exactly one row per creative (the first region in region_set): counts distinct creatives over
    -- the whole scope with COUNT(*) instead of COUNT(DISTINCT) when only creative attributes are filtered.
    is_primary          BOOLEAN NOT NULL,
    PRIMARY KEY (region_code, creative_id)
) PARTITION BY LIST (region_code);

CREATE TABLE IF NOT EXISTS ad_facts_de PARTITION OF ad_facts FOR VALUES IN ('DE');
CREATE TABLE IF NOT EXISTS ad_facts_fr PARTITION OF ad_facts FOR VALUES IN ('FR');
CREATE TABLE IF NOT EXISTS ad_facts_es PARTITION OF ad_facts FOR VALUES IN ('ES');
-- Other regions (if the scope grows later) go here instead of failing the load.
CREATE TABLE IF NOT EXISTS ad_facts_other PARTITION OF ad_facts DEFAULT;

-- Latest rebuild (one row), so data_info can tell which crawl run the numbers come from.
CREATE TABLE IF NOT EXISTS ad_facts_refresh (
    id            SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    crawl_id      INTEGER,
    scope_regions TEXT[] NOT NULL,
    period_start  DATE NOT NULL,
    period_end    DATE NOT NULL,
    row_count     BIGINT NOT NULL,
    refreshed_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    seconds       INTEGER
);
