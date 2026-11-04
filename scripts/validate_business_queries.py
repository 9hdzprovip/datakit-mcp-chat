"""Dry run 15 câu hỏi theo cùng phạm vi; không thực thi truy vấn lấy kết quả."""

import argparse
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path

from google.api_core.retry import Retry
from google.cloud import bigquery

ROOT = Path(__file__).resolve().parents[1]


def load_queries():
    document = (ROOT / "docs/week01/business-questions.md").read_text(encoding="utf-8")
    scope = (ROOT / "sql/source_scope.sql").read_text(encoding="utf-8").strip().removesuffix(";")
    prefix = "WITH scoped AS (\n" + scope + "\n)\n"
    common = re.search(r"```sql\n(.*?)```", document, re.S)
    if common is None or common.group(1).strip() != prefix.strip():
        raise ValueError("Khối SQL chung trong tài liệu không khớp source_scope.sql")
    blocks = re.findall(r"^## (Q\d{2})\. ([^\n]+)\n\s*```sql\n(.*?)```", document, re.M | re.S)
    if [qid for qid, _, _ in blocks] != [f"Q{i:02}" for i in range(1, 16)]:
        raise ValueError("Tài liệu phải có đúng Q01–Q15 theo thứ tự")
    return [(qid, title, prefix + query.strip()) for qid, title, query in blocks]


def main():
    parser = argparse.ArgumentParser(description="Dry run 15 queries; save JSON only with --output.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    queries = load_queries()
    results = []
    with bigquery.Client(project="bigquery-learning-513215") as client:
        for qid, title, sql in queries:
            config = bigquery.QueryJobConfig(
                dry_run=True, use_query_cache=False,
                query_parameters=[
                    bigquery.ArrayQueryParameter("regions", "STRING", ["DE", "FR", "ES"]),
                    bigquery.ScalarQueryParameter("start_date", "DATE", date(2026, 10, 1)),
                    bigquery.ScalarQueryParameter("end_date", "DATE", date(2026, 10, 31)),
                    bigquery.ScalarQueryParameter("region", "STRING", "DE"),
                ],
            )
            job = client.query(sql, job_config=config, location="US",
                               timeout=15, retry=Retry(deadline=30))
            results.append({"question": qid, "title": title,
                            "status": "dry_run_passed", "estimated_bytes": job.total_bytes_processed})
            print(f"{qid}: dry run OK, {job.total_bytes_processed} bytes", flush=True)
    report = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "regions": ["DE", "FR", "ES"], "region_parameter": "DE",
        "start_date": "2026-10-01", "end_date": "2026-10-31",
        "questions": results,
        "limitation": "Chỉ kiểm tra cú pháp/schema và bytes ước tính bằng dry run. Chưa có kết quả số liệu, chưa đối chiếu PostgreSQL.",
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
