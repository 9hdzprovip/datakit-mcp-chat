-- Only reads the temp table of the same verification session; does not scan the public source again.
WITH key_counts AS (
    SELECT creative_id, region_code, COUNT(*) AS n
    FROM _SESSION.scoped GROUP BY creative_id, region_code
), creative_checks AS (
    SELECT creative_id,
           COUNT(DISTINCT advertiser_id) AS advertisers,
           COUNT(DISTINCT ad_format_type) AS formats
    FROM _SESSION.scoped GROUP BY creative_id
), advertiser_checks AS (
    SELECT advertiser_id,
           COUNT(DISTINCT TO_JSON_STRING(STRUCT(
               advertiser_disclosed_name, advertiser_location,
               advertiser_verification_status))) AS profiles
    FROM _SESSION.scoped GROUP BY advertiser_id
)
SELECT COUNT(*) AS region_records,
       COUNTIF(NULLIF(TRIM(creative_id), '') IS NULL) AS missing_creative_id,
       COUNTIF(NULLIF(TRIM(advertiser_id), '') IS NULL) AS missing_advertiser_id,
       COUNTIF(NULLIF(TRIM(region_code), '') IS NULL) AS missing_region_code,
       COUNTIF(SAFE.PARSE_DATE('%Y-%m-%d', first_shown)
               > SAFE.PARSE_DATE('%Y-%m-%d', last_shown)) AS first_after_last,
       COUNTIF(times_shown_lower_bound IS NULL) AS missing_lower_bound,
       COUNTIF(times_shown_upper_bound IS NULL) AS missing_upper_bound,
       COUNTIF(times_shown_lower_bound > times_shown_upper_bound) AS lower_above_upper,
       COUNTIF(times_shown_lower_bound < 0 OR times_shown_upper_bound < 0) AS negative_bounds,
       (SELECT COUNT(*) FROM key_counts WHERE n > 1) AS duplicate_creative_region_keys,
       (SELECT COALESCE(SUM(n - 1), 0) FROM key_counts) AS extra_region_records,
       (SELECT COUNT(*) FROM creative_checks) AS creatives_by_grouping,
       (SELECT COUNT(*) FROM creative_checks WHERE advertisers > 1) AS creatives_with_multiple_advertisers,
       (SELECT COUNT(*) FROM creative_checks WHERE formats > 1) AS creatives_with_multiple_formats,
       (SELECT COUNT(*) FROM advertiser_checks) AS advertisers_by_grouping,
       (SELECT COUNT(*) FROM advertiser_checks WHERE profiles > 1) AS advertisers_with_multiple_profiles
FROM _SESSION.scoped;
