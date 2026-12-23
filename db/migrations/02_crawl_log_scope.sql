-- Week 2: add scope, row counts and bytes to crawl_log.
-- Run by hand on an existing database (01_schema.sql only runs on a fresh init).
-- Safe to run more than once.

ALTER TABLE crawl_log
    ADD COLUMN IF NOT EXISTS mode          TEXT,
    ADD COLUMN IF NOT EXISTS scope_regions TEXT[],
    ADD COLUMN IF NOT EXISTS period_start  DATE,
    ADD COLUMN IF NOT EXISTS period_end    DATE,
    ADD COLUMN IF NOT EXISTS rows_source   INTEGER,
    ADD COLUMN IF NOT EXISTS rows_invalid  INTEGER,
    ADD COLUMN IF NOT EXISTS bytes_billed  BIGINT;
