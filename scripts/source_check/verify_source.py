"""Get real results and check keys on a temporary snapshot; dry run by default."""

import argparse
import gzip
import hashlib
import json
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from google.api_core.retry import Retry
from google.cloud import bigquery

from common.settings import BQ_PROJECT, ROOT
from scripts.source_check.validate_business_queries import load_queries
COLUMNS = (
    "advertiser_id", "advertiser_disclosed_name", "advertiser_location",
    "advertiser_verification_status", "creative_id", "ad_format_type", "topic",
    "is_funded_by_google_ad_grants", "ad_funded_by", "region_code", "first_shown",
    "last_shown", "times_shown_lower_bound", "times_shown_upper_bound",
)


def reconcile(results, quality):
    """Check independent totals and inclusion rules against each other; not a comparison with the local database."""
    q = {item["question"]: item["rows"] for item in results}
    creative_count = q["Q05"][0]["total_creatives"]
    advertisers = q["Q01"][0]["total_advertisers"]
    regions = {row["region_code"]: row["total_creatives"] for row in q["Q10"]}
    checks = {
        "creative_total_matches_grouping": creative_count == quality["creatives_by_grouping"],
        "advertiser_total_matches_grouping": advertisers == quality["advertisers_by_grouping"],
        "grant_count_within_total": q["Q08"][0]["funded_creatives"] <= creative_count,
        "grant_denominator_matches_total": q["Q08"][0]["total_creatives"] == creative_count,
        "region_union_bounds": max(regions.values(), default=0) <= creative_count <= sum(regions.values()),
        "region_record_total_matches_quality": sum(r["total_region_records"] for r in q["Q14"]) == quality["region_records"],
        "first_shown_daily_total_within_DE": sum(r["total_creatives"] for r in q["Q12"]) <= regions.get("DE", 0),
        "last_shown_daily_total_within_DE": sum(r["total_creatives"] for r in q["Q13"]) <= regions.get("DE", 0),
    }
    if quality["duplicate_creative_region_keys"] == 0:
        checks["region_counts_match_unique_keys"] = all(
            r["total_region_records"] == regions.get(r["region_code"], 0) for r in q["Q14"])
        checks["DE_bound_groups_cover_DE"] = sum(r["total_creatives"] for r in q["Q15"]) == regions.get("DE", 0)
    if quality["creatives_with_multiple_formats"] == 0:
        checks["format_counts_match_total"] = sum(r["total_creatives"] for r in q["Q06"]) == creative_count
    return checks


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--output", type=Path, help="Lưu JSON và bản nén đầy đủ khi cần")
    parser.add_argument("--max-bytes", type=int, default=80_000_000_000)
    args = parser.parse_args()
    if args.max_bytes <= 0:
        parser.error("--max-bytes must be positive")
    output_path = args.output
    full_path = output_path.with_suffix(".full.json.gz") if output_path else None
    if args.execute and output_path and (output_path.exists() or full_path.exists()):
        parser.error("Report already exists; inspect it before explicitly starting another paid run")
    scope = (ROOT / "sql/source_scope.sql").read_text(encoding="utf-8").strip().removesuffix(";")
    prefix = "WITH scoped AS (\n" + scope + "\n)\n"
    questions = load_queries()
    assert all(sql.startswith(prefix) for _, _, sql in questions)
    projection = "SELECT " + ", ".join(COLUMNS) + " FROM (\n" + scope + "\n)"
    parameters = [
        bigquery.ArrayQueryParameter("regions", "STRING", ["DE", "FR", "ES"]),
        bigquery.ScalarQueryParameter("start_date", "DATE", date(2026, 10, 1)),
        bigquery.ScalarQueryParameter("end_date", "DATE", date(2026, 10, 31)),
        bigquery.ScalarQueryParameter("region", "STRING", "DE"),
    ]
    report = {"status": "running", "started_at_utc": datetime.now(timezone.utc).isoformat(),
              "regions": ["DE", "FR", "ES"], "region_parameter": "DE",
              "start_date": "2026-10-01", "end_date": "2026-10-31",
              "scope_sha256": hashlib.sha256(scope.encode()).hexdigest(),
              "source_columns": list(COLUMNS), "budget_bytes": args.max_bytes,
              "jobs": [], "questions": [], "temporary_table_deleted": False,
              "limitation": "Kết quả và kiểm tra nhất quán trên cùng snapshot BigQuery; chưa đối chiếu PostgreSQL. Chất lượng ngày chỉ kiểm tra trong phạm vi đã lọc, không đo dòng ngày lỗi bị loại ngoài phạm vi."}

    def save():
        if not output_path:
            return
        output_path.parent.mkdir(parents=True, exist_ok=True)
        report["full_report_file"] = full_path.name
        with gzip.open(full_path, "wt", encoding="utf-8") as output:
            json.dump(report, output, ensure_ascii=False, default=str)
        summary = dict(report)
        summary["questions"] = [dict(item, rows=item["rows"][:20],
                                     row_count=len(item["rows"]),
                                     preview_truncated=len(item["rows"]) > 20)
                                for item in report["questions"]]
        output_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")

    session = None
    billed = 0
    with bigquery.Client(project=BQ_PROJECT) as client:
        dry = client.query(projection, job_config=bigquery.QueryJobConfig(
            dry_run=True, use_query_cache=False, query_parameters=parameters),
            location="US", timeout=15, retry=Retry(deadline=30))
        print(f"Source dry run: {dry.total_bytes_processed} bytes", flush=True)
        if dry.total_bytes_processed > args.max_bytes:
            raise RuntimeError("Source estimate exceeds the total budget")
        if not args.execute:
            return
        report["source_estimated_bytes"] = dry.total_bytes_processed
        save()

        def run(sql, label, create_session=False, cleanup=False):
            nonlocal session, billed
            remaining = args.max_bytes - billed
            if remaining < 10_485_760 and not cleanup:
                raise RuntimeError("Total query budget exhausted")
            config = bigquery.QueryJobConfig(
                use_query_cache=False, query_parameters=parameters,
                maximum_bytes_billed=max(remaining, 10_485_760),
                create_session=create_session, job_timeout_ms=600_000,
                connection_properties=[bigquery.ConnectionProperty("session_id", session)] if session else [],
            )
            job_id = "week01_verify_" + uuid.uuid4().hex
            record = {"step": label, "job_id": job_id, "status": "submitted"}
            report["jobs"].append(record)
            save()
            print(f"Running {label}: {job_id}", flush=True)
            job = client.query(sql, job_config=config, location="US", job_id=job_id,
                               timeout=15, retry=Retry(deadline=30), job_retry=None)
            try:
                rows = [dict(row.items()) for row in job.result(timeout=650, job_retry=None)]
                if create_session:
                    session = job.session_info.session_id
                record["status"] = "completed"
                return rows
            except Exception:
                record["status"] = "failed"
                raise
            finally:
                record["processed_bytes"] = job.total_bytes_processed or 0
                record["billed_bytes"] = job.total_bytes_billed or 0
                billed += record["billed_bytes"]
                report["total_billed_bytes"] = billed
                save()

        try:
            run("SELECT 1 AS ready", "session", create_session=True)
            run("CREATE TEMP TABLE _SESSION.scoped AS " + projection, "source_snapshot")
            quality_sql = (ROOT / "sql/source_quality.sql").read_text(encoding="utf-8")
            report["quality"] = run(quality_sql, "quality")[0]
            save()
            for qid, title, full_sql in questions:
                body = full_sql[len(prefix):].replace("FROM scoped", "FROM _SESSION.scoped")
                rows = run(body, qid)
                print(json.dumps({"question": qid, "row_count": len(rows), "preview": rows[:20]},
                                 ensure_ascii=True, default=str), flush=True)
                report["questions"].append({"question": qid, "title": title,
                                             "status": "executed", "rows": rows})
                save()
            report["consistency_checks"] = reconcile(report["questions"], report["quality"])
            quality = report["quality"]
            report["local_keys_supported_in_scope"] = all(quality[name] == 0 for name in (
                "missing_creative_id", "missing_advertiser_id", "missing_region_code",
                "duplicate_creative_region_keys", "creatives_with_multiple_advertisers"))
            report["status"] = "completed" if (
                all(report["consistency_checks"].values())
                and report["local_keys_supported_in_scope"]
            ) else "needs_review"
        except Exception as exc:
            report["status"] = "failed"
            report["error"] = str(exc)
            raise
        finally:
            if session:
                try:
                    run("DROP TABLE IF EXISTS _SESSION.scoped", "cleanup", cleanup=True)
                    report["temporary_table_deleted"] = True
                except Exception as exc:
                    report["cleanup_error"] = str(exc)
            report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
            save()
    print(json.dumps({k: report[k] for k in ("status", "total_billed_bytes", "quality", "consistency_checks")}, indent=2), flush=True)


if __name__ == "__main__":
    main()
