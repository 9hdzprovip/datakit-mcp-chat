-- Week 2: indexes for the 15 questions, and the source of each crawl run.
-- Run by hand on an existing database; safe to run again.

-- Snapshot or source table that the crawl run read.
ALTER TABLE crawl_log ADD COLUMN IF NOT EXISTS source_ref TEXT;

-- The legacy column creatives.first_shown is always NULL, so this index only wastes space.
DROP INDEX IF EXISTS idx_creatives_first_shown;

-- Q11-Q13 and Q15 filter by region, then by date; the composite index still helps when only region is filtered.
DROP INDEX IF EXISTS idx_regions_region_code;
CREATE INDEX IF NOT EXISTS idx_regions_region_first ON creative_regions (region_code, first_shown);
CREATE INDEX IF NOT EXISTS idx_regions_region_last  ON creative_regions (region_code, last_shown);
