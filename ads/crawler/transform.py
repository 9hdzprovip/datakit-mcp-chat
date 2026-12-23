"""Turn BigQuery creative_stats rows into records for advertisers, creatives and creative_regions.

Filters like sql/source_scope.sql: keep region records in the region list whose first_shown-last_shown range overlaps
[start, end], both ends included.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime

SOURCE_FIELDS = (
    "advertiser_id", "advertiser_disclosed_name", "advertiser_legal_name",
    "advertiser_location", "advertiser_verification_status", "creative_id",
    "creative_page_url", "ad_format_type", "topic", "is_funded_by_google_ad_grants",
    "ad_funded_by", "region_stats",
)
OPTIONAL_DATES = ("times_shown_start_date", "times_shown_end_date", "times_shown_availability_date")


class DataConflict(Exception):
    """One key has several different records in the same crawl; never pick one arbitrarily."""


@dataclass
class Extracted:
    advertisers: dict = field(default_factory=dict)  # advertiser_id -> (name, legal_name, location, status)
    creatives: dict = field(default_factory=dict)    # creative_id -> (advertiser_id, url, format, topic, grants, funded_by)
    regions: dict = field(default_factory=dict)      # (creative_id, region) -> (first, last, start, end, avail, lower, upper)
    stats: Counter = field(default_factory=Counter)


def parse_date(value):
    """YYYY-MM-DD string to date; bad or missing values become None (like SAFE.PARSE_DATE)."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def clean(value):
    """Trim whitespace; an empty string counts as NULL."""
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _put(store, key, value, label):
    """Add a record; skip exact duplicates, stop on a duplicate key with different values."""
    old = store.setdefault(key, value)
    if old != value:
        raise DataConflict(f"{label} {key} có nhiều bản ghi khác nhau: {old} / {value}")
    return old is not value


def extract(rows, regions, start, end):
    wanted = set(regions)
    out = Extracted()
    stats = out.stats
    for row in rows:
        stats["rows_source"] += 1
        creative_id = clean(row.get("creative_id"))
        advertiser_id = clean(row.get("advertiser_id"))
        in_scope = []
        for region in row.get("region_stats") or []:
            code = clean(region.get("region_code"))
            if code not in wanted:
                continue
            stats["region_candidates"] += 1
            first, last = parse_date(region.get("first_shown")), parse_date(region.get("last_shown"))
            if first is None or last is None:
                stats["invalid_main_dates"] += 1
                continue
            if first > end or last < start:
                stats["outside_period"] += 1
                continue
            optional = []
            for name in OPTIONAL_DATES:
                raw, parsed = region.get(name), parse_date(region.get(name))
                if clean(raw) is not None and parsed is None:
                    stats["invalid_optional_dates"] += 1
                optional.append(parsed)
            in_scope.append((code, (first, last, *optional,
                                    region.get("times_shown_lower_bound"),
                                    region.get("times_shown_upper_bound"))))
        if not in_scope:
            continue
        if not creative_id or not advertiser_id:
            stats["missing_id_rows"] += 1
            continue
        _put(out.advertisers, advertiser_id, (
            clean(row.get("advertiser_disclosed_name")), clean(row.get("advertiser_legal_name")),
            clean(row.get("advertiser_location")), clean(row.get("advertiser_verification_status")),
        ), "advertiser")
        _put(out.creatives, creative_id, (
            advertiser_id, clean(row.get("creative_page_url")), clean(row.get("ad_format_type")),
            clean(row.get("topic")), row.get("is_funded_by_google_ad_grants"), clean(row.get("ad_funded_by")),
        ), "creative")
        for code, values in in_scope:
            if _put(out.regions, (creative_id, code), values, "creative_region"):
                stats["duplicate_identical_regions"] += 1
    stats["rows_invalid"] = stats["invalid_main_dates"] + stats["missing_id_rows"]
    return out
