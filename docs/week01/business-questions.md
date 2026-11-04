# 15 câu hỏi nghiệp vụ và SQL BigQuery

Phạm vi: DE/FR/ES, khoảng ngày đầu–cuối hiển thị giao với 01–31/10/2026.
Trạng thái ngày 04/11/2026: 15/15 câu qua dry run và đã chạy lấy số liệu thật trên cùng snapshot.
11/11 phép kiểm tra nhất quán đạt; xem [kết quả kiểm chứng](verification-results.md). Chưa đối chiếu local.

## Cách chạy

Ghép khối `WITH scoped` dưới đây với **một** câu `SELECT` Q01–Q15.
Khối chung lấy đúng bộ cột và điều kiện từ [source_scope.sql](../../sql/source_scope.sql).
Tham số: `regions` = ARRAY<STRING> DE/FR/ES; `start_date` = DATE 2026-10-01;
`end_date` = DATE 2026-10-31; `region` = STRING DE (có thể đổi FR hoặc ES).

```sql
WITH scoped AS (
-- GoogleSQL: lấy bản ghi vùng có khoảng first_shown–last_shown giao với kỳ chọn.
-- @start_date và @end_date đều bao gồm ngày biên.
SELECT
    cs.advertiser_id,
    cs.advertiser_disclosed_name,
    cs.advertiser_legal_name,
    cs.advertiser_location,
    cs.advertiser_verification_status,
    cs.creative_id,
    cs.creative_page_url,
    cs.ad_format_type,
    cs.topic,
    cs.is_funded_by_google_ad_grants,
    cs.ad_funded_by,
    rs.region_code,
    rs.first_shown,
    rs.last_shown,
    rs.times_shown_start_date,
    rs.times_shown_end_date,
    rs.times_shown_availability_date,
    rs.times_shown_lower_bound,
    rs.times_shown_upper_bound
FROM `bigquery-public-data.google_ads_transparency_center.creative_stats` AS cs
CROSS JOIN UNNEST(cs.region_stats) AS rs
WHERE rs.region_code IN UNNEST(@regions)
  AND SAFE.PARSE_DATE('%Y-%m-%d', rs.first_shown) <= @end_date
  AND SAFE.PARSE_DATE('%Y-%m-%d', rs.last_shown) >= @start_date
)
```

## Quy ước đếm

- Đếm ID khác nhau, bỏ qua ID NULL. Một creative có nhiều vùng chỉ tính một lần ở câu tổng; có thể được tính ở nhiều nhóm vùng.
- `ANY_VALUE` lấy tên đại diện; một ID có nhiều tên/vị trí/trạng thái cần kiểm tra tính nhất quán.
- Q12/Q13 nhóm theo ngày đầu/cuối được ghi nhận; không phải lượt hiển thị theo ngày hoặc bằng chứng quảng cáo đã dừng.
- Hai cận lượt hiển thị thuộc kỳ thống kê nguồn, không phải số riêng tháng 10. NULL không mặc định bằng 0/FALSE; không cộng EEA với từng nước.
- Q14 đếm bản ghi vùng. Q15 đếm creative từng nhóm cận dưới; cùng creative có thể nằm nhiều nhóm nếu nguồn có nhiều bản ghi.
- Dry run kiểm tra cú pháp/schema, chưa chứng minh đáp án đúng. Chạy thật cần giới hạn bytes và ghi kết quả đối chiếu; mẫu không đại diện toàn phạm vi.

## Q01. Có bao nhiêu nhà quảng cáo trong phạm vi?

```sql
SELECT COUNT(DISTINCT advertiser_id) AS total_advertisers
FROM scoped;
```

## Q02. Top 10 nhà quảng cáo có nhiều creative nhất trong phạm vi?

```sql
SELECT advertiser_id, ANY_VALUE(advertiser_disclosed_name) AS advertiser_name,
       COUNT(DISTINCT creative_id) AS total_creatives
FROM scoped
WHERE advertiser_id IS NOT NULL
GROUP BY advertiser_id
ORDER BY total_creatives DESC, advertiser_id
LIMIT 10;
```

## Q03. Phân bố nhà quảng cáo theo vị trí đăng ký trong phạm vi?

```sql
SELECT COALESCE(advertiser_location, 'UNKNOWN') AS location,
       COUNT(DISTINCT advertiser_id) AS total_advertisers
FROM scoped
GROUP BY location
ORDER BY total_advertisers DESC, location;
```

## Q04. Có bao nhiêu nhà quảng cáo theo từng trạng thái xác minh?

```sql
SELECT COALESCE(advertiser_verification_status, 'UNKNOWN') AS verification_status,
       COUNT(DISTINCT advertiser_id) AS total_advertisers
FROM scoped
GROUP BY verification_status
ORDER BY total_advertisers DESC, verification_status;
```

## Q05. Có bao nhiêu creative khác nhau trong phạm vi?

```sql
SELECT COUNT(DISTINCT creative_id) AS total_creatives
FROM scoped;
```

## Q06. Phân bố creative theo định dạng trong phạm vi?

```sql
SELECT COALESCE(ad_format_type, 'UNKNOWN') AS ad_format,
       COUNT(DISTINCT creative_id) AS total_creatives
FROM scoped
GROUP BY ad_format
ORDER BY total_creatives DESC, ad_format;
```

## Q07. Top 10 chủ đề có nhiều creative nhất trong phạm vi?

```sql
SELECT COALESCE(topic, 'UNKNOWN') AS topic,
       COUNT(DISTINCT creative_id) AS total_creatives
FROM scoped
GROUP BY topic
ORDER BY total_creatives DESC, topic
LIMIT 10;
```

## Q08. Bao nhiêu creative được đánh dấu tài trợ Google Ad Grants?

```sql
SELECT COUNT(DISTINCT IF(is_funded_by_google_ad_grants = TRUE,
                         creative_id, NULL)) AS funded_creatives,
       COUNT(DISTINCT creative_id) AS total_creatives
FROM scoped;
```

## Q09. Phân bố creative theo đơn vị tài trợ trong phạm vi?

```sql
SELECT COALESCE(ad_funded_by, 'UNKNOWN') AS funded_by,
       COUNT(DISTINCT creative_id) AS total_creatives
FROM scoped
GROUP BY funded_by
ORDER BY total_creatives DESC, funded_by;
```

## Q10. DE, FR hay ES có nhiều creative nhất trong phạm vi?

```sql
SELECT region_code, COUNT(DISTINCT creative_id) AS total_creatives
FROM scoped
GROUP BY region_code
ORDER BY total_creatives DESC, region_code;
```

## Q11. Top 10 nhà quảng cáo có nhiều creative nhất tại vùng được chọn?

```sql
SELECT advertiser_id, ANY_VALUE(advertiser_disclosed_name) AS advertiser_name,
       COUNT(DISTINCT creative_id) AS total_creatives
FROM scoped
WHERE region_code = @region AND advertiser_id IS NOT NULL
GROUP BY advertiser_id
ORDER BY total_creatives DESC, advertiser_id
LIMIT 10;
```

## Q12. Mỗi ngày tháng 10 có bao nhiêu creative được ghi nhận lần đầu tại vùng chọn?

```sql
SELECT SAFE.PARSE_DATE('%Y-%m-%d', first_shown) AS day,
       COUNT(DISTINCT creative_id) AS total_creatives
FROM scoped
WHERE region_code = @region
  AND SAFE.PARSE_DATE('%Y-%m-%d', first_shown) BETWEEN @start_date AND @end_date
GROUP BY day
ORDER BY day;
```

## Q13. Mỗi ngày tháng 10 có bao nhiêu creative mang ngày ghi nhận cuối tại vùng chọn?

```sql
SELECT SAFE.PARSE_DATE('%Y-%m-%d', last_shown) AS day,
       COUNT(DISTINCT creative_id) AS total_creatives
FROM scoped
WHERE region_code = @region
  AND SAFE.PARSE_DATE('%Y-%m-%d', last_shown) BETWEEN @start_date AND @end_date
GROUP BY day
ORDER BY day;
```

## Q14. Tỷ lệ bản ghi vùng đủ hai cận lượt hiển thị là bao nhiêu?

```sql
SELECT region_code, COUNT(*) AS total_region_records,
       COUNTIF(times_shown_lower_bound IS NOT NULL
               AND times_shown_upper_bound IS NOT NULL) AS records_with_bounds,
       ROUND(100 * SAFE_DIVIDE(
           COUNTIF(times_shown_lower_bound IS NOT NULL
                   AND times_shown_upper_bound IS NOT NULL), COUNT(*)), 2)
           AS availability_percent
FROM scoped
GROUP BY region_code
ORDER BY region_code;
```

## Q15. Phân bố creative theo nhóm cận dưới lượt hiển thị tại vùng chọn?

```sql
SELECT CASE
           WHEN times_shown_lower_bound IS NULL THEN 'UNKNOWN'
           WHEN times_shown_lower_bound < 0 THEN 'INVALID'
           WHEN times_shown_lower_bound < 1000 THEN '0-999'
           WHEN times_shown_lower_bound < 10000 THEN '1000-9999'
           WHEN times_shown_lower_bound < 100000 THEN '10000-99999'
           ELSE '100000+'
       END AS lower_bound_group,
       COUNT(DISTINCT creative_id) AS total_creatives
FROM scoped
WHERE region_code = @region
GROUP BY lower_bound_group
ORDER BY lower_bound_group;
```

## Kiểm tra

Chạy `.\.venv\Scripts\python.exe scripts/validate_business_queries.py` để dry run cả 15 câu.
Dry run: [business-query-validation.json](business-query-validation.json).
Kết quả thật: [source-verification.json](source-verification.json), xem nhanh tối đa 20 dòng/câu;
[bản nén đầy đủ](source-verification.full.json.gz) giữ toàn bộ kết quả.
Việc tuần 2: đối chiếu cùng phạm vi/mẫu dữ liệu local sau khi có crawler.
