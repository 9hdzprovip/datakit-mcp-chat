"""Check a BigQuery sample with the preview API, without creating a query job."""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from ads.settings import BQ_TABLE
from common.settings import BQ_PROJECT


DATE_FIELDS = (
    "first_shown", "last_shown", "times_shown_start_date",
    "times_shown_end_date", "times_shown_availability_date",
)


def profile_rows(rows):
    """Statistics of the sample only; says nothing about uniqueness in the full source."""
    counts = Counter()
    keys = Counter()
    creative_ids = Counter()
    advertisers = defaultdict(set)
    regions = Counter()
    dates = {name: Counter() for name in DATE_FIELDS}
    invalid_examples = {name: [] for name in DATE_FIELDS}

    for row in rows:
        counts["sample_rows"] += 1
        creative_id = row.get("creative_id")
        advertiser_id = row.get("advertiser_id")
        counts["missing_creative_id"] += int(not creative_id)
        counts["missing_advertiser_id"] += int(not advertiser_id)
        if creative_id:
            creative_ids[creative_id] += 1
            if advertiser_id:
                advertisers[creative_id].add(advertiser_id)
        region_stats = row.get("region_stats") or []
        counts["rows_without_regions"] += int(not region_stats)

        for region in region_stats:
            counts["region_records"] += 1
            code = region.get("region_code")
            counts["missing_region_code"] += int(not code)
            if code:
                regions[code] += 1
                if creative_id:
                    keys[(creative_id, code)] += 1
            parsed = {}
            for name in DATE_FIELDS:
                value = region.get(name)
                if value is None or value == "":
                    dates[name]["missing"] += 1
                    continue
                try:
                    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                        raise ValueError("Không đúng dạng YYYY-MM-DD")
                    parsed[name] = date.fromisoformat(value)
                    dates[name]["valid_yyyy_mm_dd"] += 1
                except ValueError:
                    dates[name]["invalid_yyyy_mm_dd"] += 1
                    if len(invalid_examples[name]) < 3:
                        invalid_examples[name].append(str(value))
            for start, end, metric in (
                ("first_shown", "last_shown", "first_after_last"),
                ("times_shown_start_date", "times_shown_end_date", "period_start_after_end"),
            ):
                if start in parsed and end in parsed:
                    counts[metric] += int(parsed[start] > parsed[end])
            lower = region.get("times_shown_lower_bound")
            upper = region.get("times_shown_upper_bound")
            counts["missing_lower_bound"] += int(lower is None)
            counts["missing_upper_bound"] += int(upper is None)
            if lower is not None and upper is not None:
                counts["lower_above_upper"] += int(lower > upper)

    metrics = {name: counts[name] for name in (
        "sample_rows", "missing_creative_id", "missing_advertiser_id",
        "rows_without_regions", "region_records", "missing_region_code",
        "first_after_last", "period_start_after_end", "missing_lower_bound",
        "missing_upper_bound", "lower_above_upper",
    )}
    metrics.update({
        "duplicate_creative_ids": sum(n > 1 for n in creative_ids.values()),
        "creative_ids_with_multiple_advertisers": sum(len(ids) > 1 for ids in advertisers.values()),
        "duplicate_creative_region_keys": sum(n > 1 for n in keys.values()),
        "extra_creative_region_records": sum(n - 1 for n in keys.values()),
    })
    return {
        "metrics": metrics,
        "region_records_by_code": dict(sorted(regions.items())),
        "dates": {name: {
            "missing": dates[name]["missing"],
            "valid_yyyy_mm_dd": dates[name]["valid_yyyy_mm_dd"],
            "invalid_yyyy_mm_dd": dates[name]["invalid_yyyy_mm_dd"],
            "invalid_examples": invalid_examples[name],
        } for name in DATE_FIELDS},
    }


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=BQ_PROJECT)
    parser.add_argument("--sample-size", type=int, default=100)
    parser.add_argument("--output", type=Path, help="Lưu JSON khi cần; mặc định chỉ hiển thị")
    args = parser.parse_args()
    if not 1 <= args.sample_size <= 1000:
        parser.error("--sample-size phải nằm trong khoảng 1–1000")

    from google.api_core.retry import Retry
    from google.cloud import bigquery

    retry = Retry(deadline=30)
    with bigquery.Client(project=args.project) as client:
        table = client.get_table(BQ_TABLE, timeout=15, retry=retry)
        required = {"creative_id", "advertiser_id", "region_stats"}
        fields = [field for field in table.schema if field.name in required]
        if {field.name for field in fields} != required:
            raise ValueError("Schema nguồn thiếu trường cần kiểm tra")
        rows = client.list_rows(
            table, selected_fields=fields, max_results=args.sample_size,
            page_size=args.sample_size, timeout=15, retry=retry,
        )
        result = profile_rows(rows)
        result.update({
            "checked_at_utc": datetime.now(timezone.utc).isoformat(),
            "table": BQ_TABLE,
            "table_modified_at": table.modified.isoformat() if table.modified else None,
            "table_rows_from_metadata": table.num_rows,
            "table_bytes_from_metadata": table.num_bytes,
            "partition_field": table.time_partitioning.field if table.time_partitioning else None,
            "range_partitioned": table.range_partitioning is not None,
            "sample_requested": args.sample_size,
            "method": "tabledata.list; no query job; unfiltered preview, not random sampling",
            "limitation": "Kết quả chỉ thuộc mẫu; chưa xác nhận khóa trên toàn nguồn hoặc phạm vi DE/FR/ES.",
        })
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=True, indent=2))
    if args.output:
        print(f"Saved: {args.output}")


if __name__ == "__main__":
    main()
