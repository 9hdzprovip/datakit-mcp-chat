-- Tuần 2: bổ sung phạm vi, số dòng và bytes cho crawl_log.
-- Chạy bằng tay trên database đã tồn tại (01_schema.sql chỉ chạy khi khởi tạo mới).
-- An toàn khi chạy lại nhiều lần.

ALTER TABLE crawl_log
    ADD COLUMN IF NOT EXISTS mode          TEXT,
    ADD COLUMN IF NOT EXISTS scope_regions TEXT[],
    ADD COLUMN IF NOT EXISTS period_start  DATE,
    ADD COLUMN IF NOT EXISTS period_end    DATE,
    ADD COLUMN IF NOT EXISTS rows_source   INTEGER,
    ADD COLUMN IF NOT EXISTS rows_invalid  INTEGER,
    ADD COLUMN IF NOT EXISTS bytes_billed  BIGINT;
