-- GoogleSQL: lấy phạm vi crawl, quét nguồn đúng 1 lần; kết quả được tải về máy thành Parquet.
-- Điều kiện vùng/kỳ phải khớp sql/source_scope.sql, khác ở 3 điểm:
--   1. Ngày đã đổi sang DATE; chuỗi gốc lưu ở invalid_raw_dates khi có ngày parse lỗi.
--   2. Giữ cả bản ghi vùng có first_shown/last_shown lỗi (dates_valid = FALSE) để đếm dòng lỗi
--      mà không phải quét lại nguồn; crawler bỏ các dòng này khi nạp.
--   3. URL creative gần như luôn là .../advertiser/<advertiser_id>/creative/<creative_id>, nên chỉ
--      giữ URL khác mẫu (creative_page_url_override). NULL = đúng mẫu, '' = nguồn không có URL.
--      Crawler tạo lại URL đầy đủ khi nạp; không mất dữ liệu, kết quả nhỏ hơn khoảng 4 GB.
-- Tham số: @regions ARRAY<STRING>, @start_date DATE, @end_date DATE (bao gồm ngày biên).
WITH parsed AS (
    SELECT
        cs.advertiser_id,
        cs.advertiser_disclosed_name,
        cs.advertiser_legal_name,
        cs.advertiser_location,
        cs.advertiser_verification_status,
        cs.creative_id,
        CASE
            WHEN cs.creative_page_url = CONCAT('https://adstransparency.google.com/advertiser/',
                                               cs.advertiser_id, '/creative/', cs.creative_id) THEN NULL
            WHEN cs.creative_page_url IS NULL OR TRIM(cs.creative_page_url) = '' THEN ''
            ELSE cs.creative_page_url
        END AS creative_page_url_override,
        cs.ad_format_type,
        cs.topic,
        cs.is_funded_by_google_ad_grants,
        cs.ad_funded_by,
        rs.region_code,
        NULLIF(TRIM(rs.first_shown), '') AS raw_first_shown,
        NULLIF(TRIM(rs.last_shown), '') AS raw_last_shown,
        NULLIF(TRIM(rs.times_shown_start_date), '') AS raw_start_date,
        NULLIF(TRIM(rs.times_shown_end_date), '') AS raw_end_date,
        NULLIF(TRIM(rs.times_shown_availability_date), '') AS raw_availability_date,
        SAFE.PARSE_DATE('%Y-%m-%d', rs.first_shown) AS first_shown,
        SAFE.PARSE_DATE('%Y-%m-%d', rs.last_shown) AS last_shown,
        SAFE.PARSE_DATE('%Y-%m-%d', rs.times_shown_start_date) AS times_shown_start_date,
        SAFE.PARSE_DATE('%Y-%m-%d', rs.times_shown_end_date) AS times_shown_end_date,
        SAFE.PARSE_DATE('%Y-%m-%d', rs.times_shown_availability_date) AS times_shown_availability_date,
        rs.times_shown_lower_bound,
        rs.times_shown_upper_bound
    FROM `bigquery-public-data.google_ads_transparency_center.creative_stats` AS cs
    CROSS JOIN UNNEST(cs.region_stats) AS rs
    WHERE rs.region_code IN UNNEST(@regions)
)
SELECT
    * EXCEPT (raw_first_shown, raw_last_shown, raw_start_date, raw_end_date, raw_availability_date),
    first_shown IS NOT NULL AND last_shown IS NOT NULL AS dates_valid,
    IF((raw_first_shown IS NOT NULL AND first_shown IS NULL)
        OR (raw_last_shown IS NOT NULL AND last_shown IS NULL)
        OR (raw_start_date IS NOT NULL AND times_shown_start_date IS NULL)
        OR (raw_end_date IS NOT NULL AND times_shown_end_date IS NULL)
        OR (raw_availability_date IS NOT NULL AND times_shown_availability_date IS NULL),
       TO_JSON_STRING(STRUCT(raw_first_shown, raw_last_shown, raw_start_date,
                             raw_end_date, raw_availability_date)),
       NULL) AS invalid_raw_dates
FROM parsed
WHERE first_shown IS NULL
   OR last_shown IS NULL
   OR (first_shown <= @end_date AND last_shown >= @start_date);
