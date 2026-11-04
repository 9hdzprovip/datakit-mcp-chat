# 15 câu hỏi nghiệp vụ và SQL BigQuery

Trạng thái: bản nháp; chưa có kết quả kiểm chứng từng câu trong repo.
Nguồn: `bigquery-public-data.google_ads_transparency_center.creative_stats`.

Các SQL dưới đây giữ ví dụ khảo sát nguồn ban đầu: Q11–Q13 và Q15 dùng PL.
Cần đổi sang DE/FR/ES và thêm phạm vi thời gian sau khi chốt crawl scope.
Kết quả toàn nguồn khác kết quả trên phần dữ liệu local đã crawl.

## Quy ước

- Đếm advertiser/creative bằng ID khác nhau; `UNNEST` có thể nhân số dòng.
- Tên lấy bằng `ANY_VALUE` chỉ là tên đại diện. Một ID có nhiều vị trí/trạng thái/nhóm có thể được đếm ở nhiều nhóm.
- Ngày đầu/cuối thuộc từng vùng; ngày cuối không chứng minh quảng cáo đã bị gỡ.
- Hai cận lượt hiển thị không phải số chính xác. NULL không mặc định bằng 0 hoặc FALSE; không cộng trùng EEA với từng nước.
- Q14 đo độ đầy đủ của bản ghi vùng; Q15 chỉ nhóm theo cận dưới, một creative có thể thuộc nhiều nhóm nếu nguồn có nhiều bản ghi.
- Q12–Q13 đang giả định ngày có dạng `YYYY-MM-DD`; kiểm tra mẫu trước khi dùng.
- Dry run và đặt `maximum_bytes_billed` trước khi chạy thật. Mỗi câu cần ghi phạm vi, kết quả, bytes và trạng thái kiểm chứng; mẫu lấy thử chỉ cho kết quả gần đúng.

## Q01. Có bao nhiêu nhà quảng cáo khác nhau?

```sql
SELECT
    COUNT(DISTINCT advertiser_id) AS total_advertisers
FROM
    `bigquery-public-data.google_ads_transparency_center.creative_stats`;
```

## Q02. Top 10 nhà quảng cáo có nhiều creative nhất?

```sql
SELECT
    advertiser_id,
    ANY_VALUE(advertiser_disclosed_name) AS advertiser_name,
    COUNT(DISTINCT creative_id) AS total_creatives
FROM
    `bigquery-public-data.google_ads_transparency_center.creative_stats`
WHERE advertiser_id IS NOT NULL
GROUP BY advertiser_id
ORDER BY total_creatives DESC
LIMIT 10;
```

## Q03. Phân bố số lượng advertiser theo vị trí đăng ký?

```sql
SELECT
    COALESCE(advertiser_location, 'UNKNOWN') AS location,
    COUNT(DISTINCT advertiser_id) AS total_advertisers
FROM
    `bigquery-public-data.google_ads_transparency_center.creative_stats`
GROUP BY location
ORDER BY total_advertisers DESC
LIMIT 20;
```

## Q04. Có bao nhiêu advertiser theo từng trạng thái xác minh?

```sql
SELECT
    COALESCE(
        advertiser_verification_status,
        'UNKNOWN'
    ) AS verification_status,
    COUNT(DISTINCT advertiser_id) AS total_advertisers
FROM
    `bigquery-public-data.google_ads_transparency_center.creative_stats`
GROUP BY verification_status
ORDER BY total_advertisers DESC;
```

## Q05. Có bao nhiêu creative khác nhau?

```sql
SELECT
    COUNT(DISTINCT creative_id) AS total_creatives
FROM
    `bigquery-public-data.google_ads_transparency_center.creative_stats`;
```

## Q06. Có bao nhiêu creative thuộc VIDEO, IMAGE và các định dạng khác?

```sql
SELECT
    COALESCE(ad_format_type, 'UNKNOWN') AS ad_format,
    COUNT(DISTINCT creative_id) AS total_creatives
FROM
    `bigquery-public-data.google_ads_transparency_center.creative_stats`
GROUP BY ad_format
ORDER BY total_creatives DESC;
```

## Q07. Top 10 chủ đề quảng cáo phổ biến nhất?

```sql
SELECT
    COALESCE(topic, 'UNKNOWN') AS topic,
    COUNT(DISTINCT creative_id) AS total_creatives
FROM
    `bigquery-public-data.google_ads_transparency_center.creative_stats`
GROUP BY topic
ORDER BY total_creatives DESC
LIMIT 10;
```

## Q08. Bao nhiêu creative được đánh dấu tài trợ bởi Google Ad Grants?

```sql
SELECT
    COUNT(DISTINCT IF(
        is_funded_by_google_ad_grants = TRUE,
        creative_id,
        NULL
    )) AS funded_creatives,
    COUNT(DISTINCT creative_id) AS total_creatives
FROM
    `bigquery-public-data.google_ads_transparency_center.creative_stats`;
```

## Q09. Phân bố creative theo thông tin đơn vị tài trợ?

```sql
SELECT
    COALESCE(ad_funded_by, 'UNKNOWN') AS funded_by,
    COUNT(DISTINCT creative_id) AS total_creatives
FROM
    `bigquery-public-data.google_ads_transparency_center.creative_stats`
GROUP BY funded_by
ORDER BY total_creatives DESC
LIMIT 20;
```

## Q10. Khu vực nào có nhiều creative nhất?

```sql
SELECT
    rs.region_code,
    COUNT(DISTINCT cs.creative_id) AS total_creatives
FROM
    `bigquery-public-data.google_ads_transparency_center.creative_stats` AS cs
CROSS JOIN UNNEST(cs.region_stats) AS rs
WHERE rs.region_code IS NOT NULL
GROUP BY rs.region_code
ORDER BY total_creatives DESC
LIMIT 20;
```

## Q11. Top 10 advertiser có nhiều creative xuất hiện tại PL?

```sql
SELECT
    cs.advertiser_id,
    ANY_VALUE(cs.advertiser_disclosed_name) AS advertiser_name,
    COUNT(DISTINCT cs.creative_id) AS total_creatives
FROM
    `bigquery-public-data.google_ads_transparency_center.creative_stats` AS cs
CROSS JOIN UNNEST(cs.region_stats) AS rs
WHERE rs.region_code = 'PL'
  AND cs.advertiser_id IS NOT NULL
GROUP BY cs.advertiser_id
ORDER BY total_creatives DESC
LIMIT 10;
```

## Q12. Số creative xuất hiện lần đầu tại PL theo từng tháng?

```sql
WITH regional_creatives AS (
    SELECT
        cs.creative_id,
        SAFE.PARSE_DATE('%Y-%m-%d', rs.first_shown) AS first_shown_date
    FROM
        `bigquery-public-data.google_ads_transparency_center.creative_stats` AS cs
    CROSS JOIN UNNEST(cs.region_stats) AS rs
    WHERE rs.region_code = 'PL'
)
SELECT
    DATE_TRUNC(first_shown_date, MONTH) AS month,
    COUNT(DISTINCT creative_id) AS total_creatives
FROM regional_creatives
WHERE first_shown_date IS NOT NULL
GROUP BY month
ORDER BY month;
```

## Q13. Có bao nhiêu creative có ngày xuất hiện cuối cùng thuộc từng tháng tại PL?

```sql
WITH regional_creatives AS (
    SELECT
        cs.creative_id,
        SAFE.PARSE_DATE('%Y-%m-%d', rs.last_shown) AS last_shown_date
    FROM
        `bigquery-public-data.google_ads_transparency_center.creative_stats` AS cs
    CROSS JOIN UNNEST(cs.region_stats) AS rs
    WHERE rs.region_code = 'PL'
)
SELECT
    DATE_TRUNC(last_shown_date, MONTH) AS month,
    COUNT(DISTINCT creative_id) AS total_creatives
FROM regional_creatives
WHERE last_shown_date IS NOT NULL
GROUP BY month
ORDER BY month;
```

## Q14. Những khu vực nào có thông tin khoảng lượt hiển thị, và tỷ lệ bản ghi đủ hai cận là bao nhiêu?

```sql
SELECT
    rs.region_code,
    COUNT(*) AS total_region_records,
    COUNTIF(
        rs.times_shown_lower_bound IS NOT NULL
        AND rs.times_shown_upper_bound IS NOT NULL
    ) AS records_with_bounds,
    ROUND(
        100 * SAFE_DIVIDE(
            COUNTIF(
                rs.times_shown_lower_bound IS NOT NULL
                AND rs.times_shown_upper_bound IS NOT NULL
            ),
            COUNT(*)
        ),
        2
    ) AS availability_percent
FROM
    `bigquery-public-data.google_ads_transparency_center.creative_stats` AS cs
CROSS JOIN UNNEST(cs.region_stats) AS rs
WHERE rs.region_code IS NOT NULL
GROUP BY rs.region_code
ORDER BY availability_percent DESC;
```

## Q15. Phân bố creative theo các khoảng cận dưới lượt hiển thị tại PL?

```sql
WITH creative_bounds AS (
    SELECT
        cs.creative_id,
        rs.times_shown_lower_bound AS lower_bound
    FROM
        `bigquery-public-data.google_ads_transparency_center.creative_stats` AS cs
    CROSS JOIN UNNEST(cs.region_stats) AS rs
    WHERE rs.region_code = 'PL'
)
SELECT
    CASE
        WHEN lower_bound IS NULL THEN 'UNKNOWN'
        WHEN lower_bound < 1000 THEN '0-999'
        WHEN lower_bound < 10000 THEN '1000-9999'
        WHEN lower_bound < 100000 THEN '10000-99999'
        ELSE '100000+'
    END AS lower_bound_group,
    COUNT(DISTINCT creative_id) AS total_creatives
FROM creative_bounds
GROUP BY lower_bound_group
ORDER BY lower_bound_group;
```
