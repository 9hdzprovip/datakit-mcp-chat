-- GoogleSQL: read region records whose first_shown-last_shown range overlaps the chosen period.
-- @start_date and @end_date are both inclusive.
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
  AND SAFE.PARSE_DATE('%Y-%m-%d', rs.last_shown) >= @start_date;
