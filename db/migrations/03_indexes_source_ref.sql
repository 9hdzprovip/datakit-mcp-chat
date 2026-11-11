-- Tuần 2: index theo 15 câu hỏi và nguồn của mỗi lượt crawl.
-- Chạy bằng tay trên database đã tồn tại; an toàn khi chạy lại.

-- Bảng snapshot hoặc nguồn mà lượt crawl đã đọc.
ALTER TABLE crawl_log ADD COLUMN IF NOT EXISTS source_ref TEXT;

-- Cột cũ creatives.first_shown luôn NULL nên index này chỉ tốn chỗ.
DROP INDEX IF EXISTS idx_creatives_first_shown;

-- Q11–Q13, Q15 lọc theo vùng rồi theo ngày; index ghép vẫn dùng được khi chỉ lọc vùng.
DROP INDEX IF EXISTS idx_regions_region_code;
CREATE INDEX IF NOT EXISTS idx_regions_region_first ON creative_regions (region_code, first_shown);
CREATE INDEX IF NOT EXISTS idx_regions_region_last  ON creative_regions (region_code, last_shown);
