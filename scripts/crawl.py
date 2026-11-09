"""Crawler v1: BigQuery → PostgreSQL local.

Hiện chỉ có chế độ pilot: đọc N dòng đầu bằng API xem trước (không tạo query job,
không tốn bytes), lọc theo vùng/kỳ ở Python rồi UPSERT. Chế độ nạp đủ phạm vi
(snapshot trả phí) sẽ thêm sau khi được duyệt chi phí.

Ví dụ:
  python scripts/crawl.py --pilot 1000 --dry-run
  python scripts/crawl.py --pilot 1000 --regions DE,FR,ES --from 2026-10-01 --to 2026-10-31
"""

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from crawler.load import finish_crawl, start_crawl, table_counts, upsert  # noqa: E402
from crawler.settings import pg_conninfo  # noqa: E402
from crawler.source import preview_rows  # noqa: E402
from crawler.transform import DataConflict, extract  # noqa: E402


def parse_args():
    parser = argparse.ArgumentParser(description="Crawler v1 (pilot) BigQuery → PostgreSQL")
    parser.add_argument("--pilot", type=int, required=True, metavar="N",
                        help="Số dòng creative đọc bằng API xem trước (1–10000)")
    parser.add_argument("--regions", default="DE,FR,ES")
    parser.add_argument("--from", dest="start", type=date.fromisoformat, default=date(2026, 10, 1))
    parser.add_argument("--to", dest="end", type=date.fromisoformat, default=date(2026, 10, 31))
    parser.add_argument("--dry-run", action="store_true", help="Đọc và lọc, không ghi database")
    args = parser.parse_args()
    if not 1 <= args.pilot <= 10_000:
        parser.error("--pilot phải nằm trong khoảng 1–10000")
    args.regions = [r.strip().upper() for r in args.regions.split(",") if r.strip()]
    if not args.regions or not all(re.fullmatch(r"[A-Z]{2,3}", r) for r in args.regions):
        parser.error("--regions phải là mã vùng, ví dụ DE,FR,ES")
    if args.start > args.end:
        parser.error("--from phải không sau --to")
    return args


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = parse_args()
    rows = preview_rows(args.pilot)
    conflict = None
    try:
        data = extract(rows, args.regions, args.start, args.end)
        stats = data.stats
        stats.update(advertisers=len(data.advertisers), creatives=len(data.creatives),
                     rows_loaded=len(data.regions), bytes_billed=0)
    except DataConflict as exc:
        conflict, stats = exc, {"rows_source": len(rows), "bytes_billed": 0}
    summary = {"mode": "pilot", "regions": args.regions, "from": str(args.start),
               "to": str(args.end), "stats": dict(stats)}
    if args.dry_run:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        if conflict:
            print(f"Dữ liệu xung đột, sẽ không nạp: {conflict}", file=sys.stderr)
            sys.exit(1)
        return

    import psycopg

    with psycopg.connect(**pg_conninfo(), autocommit=True) as conn:
        crawl_id = start_crawl(conn, "pilot", args.regions, args.start, args.end)
        summary["crawl_id"] = crawl_id
        try:
            if conflict:
                raise conflict
            with conn.transaction():
                before = table_counts(conn)
                upsert(conn, data)
                after = table_counts(conn)
            finish_crawl(conn, crawl_id, "success", stats)
        except (DataConflict, psycopg.Error) as exc:
            finish_crawl(conn, crawl_id, "failed", stats, str(exc))
            print(f"Crawl {crawl_id} thất bại: {exc}", file=sys.stderr)
            sys.exit(1)
    summary["new_rows"] = {t: after[t] - before[t] for t in after}
    summary["table_totals"] = after
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
