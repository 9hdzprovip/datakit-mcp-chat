"""So sánh mẫu tháng 9/10-2026 và dry run SQL crawl; không chạy query thật."""

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path

from google.api_core.retry import Retry
from google.cloud import bigquery

ROOT = Path(__file__).resolve().parents[1]
TABLE_ID = "bigquery-public-data.google_ads_transparency_center.creative_stats"
PERIODS = ((date(2026, 9, 1), date(2026, 9, 30)),
           (date(2026, 10, 1), date(2026, 10, 31)))


def parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def main():
    parser = argparse.ArgumentParser(description="Dry run scope; print results unless --output is set.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    retry = Retry(deadline=30)
    sql = (ROOT / "sql/source_scope.sql").read_text(encoding="utf-8")
    with bigquery.Client(project="bigquery-learning-513215") as client:
        table = client.get_table(TABLE_ID, timeout=15, retry=retry)
        fields = [field for field in table.schema
                  if field.name in {"creative_id", "region_stats"}]
        rows = list(client.list_rows(table, selected_fields=fields,
                    max_results=1000, page_size=1000, timeout=15, retry=retry))
        regional_dates = [(region.get("region_code"),
                           parse_date(region.get("first_shown")),
                           parse_date(region.get("last_shown")))
                          for row in rows for region in row.get("region_stats", [])]
        estimates = []
        for start, end in PERIODS:
            for regions in (["DE"], ["DE", "FR", "ES"]):
                config = bigquery.QueryJobConfig(
                    dry_run=True, use_query_cache=False,
                    query_parameters=[
                        bigquery.ArrayQueryParameter("regions", "STRING", regions),
                        bigquery.ScalarQueryParameter("start_date", "DATE", start),
                        bigquery.ScalarQueryParameter("end_date", "DATE", end),
                    ],
                )
                job = client.query(sql, job_config=config, location="US",
                                   timeout=15, retry=retry)
                estimates.append({
                    "start_date": start.isoformat(), "end_date": end.isoformat(),
                    "regions": regions, "dry_run_bytes": job.total_bytes_processed,
                    "overlapping_region_records_in_preview": sum(
                        code in regions and first is not None and last is not None
                        and first <= end and last >= start
                        for code, first, last in regional_dates),
                })
        firsts = [first for _, first, _ in regional_dates if first]
        lasts = [last for _, _, last in regional_dates if last]
        result = {
            "checked_at_utc": datetime.now(timezone.utc).isoformat(),
            "table": TABLE_ID, "preview_creatives": len(rows),
            "preview_region_records": len(regional_dates),
            "preview_first_shown_min": min(firsts).isoformat() if firsts else None,
            "preview_first_shown_max": max(firsts).isoformat() if firsts else None,
            "preview_last_shown_min": min(lasts).isoformat() if lasts else None,
            "preview_last_shown_max": max(lasts).isoformat() if lasts else None,
            "time_partitioning_type": table.time_partitioning.type_ if table.time_partitioning else None,
            "range_partitioned": table.range_partitioning is not None,
            "estimates": estimates,
            "limitation": "Preview is not random or representative. Dry run validates SQL and estimates scanned bytes; it does not count exported rows or measure local storage. No query was executed.",
        }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
