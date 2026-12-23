"""Crawler v1: BigQuery -> local PostgreSQL.

Modes:
  --pilot N         Read the first N rows with the preview API (free), filter in Python, UPSERT.
  --snapshot        Scan the source once (~73 GB) and save the result as Parquet in data/snapshots/.
                    Dry run by default; only --execute really runs it.
  --load-snapshot   Read the Parquet (no BigQuery), COPY into a staging table, check, UPSERT, then rebuild the
                    flat table ad_facts for the MCP tools.
  --refresh-facts   Only rebuild ad_facts (e.g. after changing ads/crawler/facts.py).

Examples:
  python -m scripts.ads.crawl --pilot 1000 --dry-run
  python -m scripts.ads.crawl --snapshot                      # dry run, prints the bytes
  python -m scripts.ads.crawl --snapshot --execute            # real scan, once, downloads the Parquet
  python -m scripts.ads.crawl --snapshot --resume-job JOB_ID  # download again within 24 hours, no new scan
  python -m scripts.ads.crawl --load-snapshot --limit 5000
  python -m scripts.ads.crawl --load-snapshot --truncate-first
"""

import argparse
import json
import re
import sys
import time
from datetime import date
from pathlib import Path

from ads.crawler import snapshot
from ads.crawler.load import finish_crawl, start_crawl, table_counts, upsert
from ads.crawler.transform import DataConflict, extract
from common.settings import pg_conninfo


def parse_args():
    parser = argparse.ArgumentParser(description="Crawler v1 BigQuery → PostgreSQL")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--pilot", type=int, metavar="N",
                      help="Số dòng creative đọc bằng API xem trước (1–10000)")
    mode.add_argument("--snapshot", action="store_true",
                      help="Quét nguồn 1 lần, lưu Parquet vào data/snapshots/")
    mode.add_argument("--load-snapshot", nargs="?", const="", metavar="DIR",
                      help="Nạp từ thư mục snapshot; mặc định theo --regions/--from/--to")
    mode.add_argument("--refresh-facts", action="store_true",
                      help="Chỉ dựng lại bảng phẳng ad_facts cho MCP tool (tự chạy sau --load-snapshot)")
    mode.add_argument("--refresh-aggregates", action="store_true",
                      help="Chỉ tính lại bảng tổng hợp agg_* cũ (tuần 2), dùng để đối chiếu số")
    parser.add_argument("--regions", default="DE,FR,ES")
    parser.add_argument("--from", dest="start", type=date.fromisoformat, default=date(2026, 10, 1))
    parser.add_argument("--to", dest="end", type=date.fromisoformat, default=date(2026, 10, 31))
    parser.add_argument("--dry-run", action="store_true", help="--pilot: đọc và lọc, không ghi database")
    parser.add_argument("--execute", action="store_true", help="--snapshot: chạy query trả phí thật")
    parser.add_argument("--resume-job", metavar="JOB_ID",
                        help="--snapshot: tải lại kết quả job cũ (trong 24 giờ), không quét lại nguồn")
    parser.add_argument("--limit", type=int, help="--load-snapshot: chỉ đọc N dòng đầu để chạy thử")
    parser.add_argument("--truncate-first", action="store_true",
                        help="--load-snapshot: xóa dữ liệu 3 bảng trước khi nạp (giữ crawl_log)")
    args = parser.parse_args()
    if args.resume_job and not args.snapshot:
        parser.error("--resume-job chỉ dùng với --snapshot")
    if args.truncate_first and args.load_snapshot is None:
        parser.error("--truncate-first chỉ dùng với --load-snapshot")
    if args.pilot is not None and not 1 <= args.pilot <= 10_000:
        parser.error("--pilot phải nằm trong khoảng 1–10000")
    if args.dry_run and args.pilot is None:
        parser.error("--dry-run chỉ dùng với --pilot")
    if args.execute and not args.snapshot:
        parser.error("--execute chỉ dùng với --snapshot")
    if args.limit is not None and (args.load_snapshot is None or args.limit < 1):
        parser.error("--limit chỉ dùng với --load-snapshot và phải lớn hơn 0")
    args.regions = [r.strip().upper() for r in args.regions.split(",") if r.strip()]
    if not args.regions or not all(re.fullmatch(r"[A-Z]{2,3}", r) for r in args.regions):
        parser.error("--regions phải là mã vùng, ví dụ DE,FR,ES")
    if args.start > args.end:
        parser.error("--from phải không sau --to")
    return args


def connect():
    import psycopg

    return psycopg.connect(**pg_conninfo(), autocommit=True)


def run_logged(conn, mode, args, source_ref, work):
    """Write a 'running' crawl_log row, run work() -> stats, then set success/failed.

    Catches every error (Google API errors included) so crawl_log never stays 'running'.
    """
    crawl_id = start_crawl(conn, mode, args.regions, args.start, args.end, source_ref)
    try:
        stats = work()
    except Exception as exc:  # noqa: BLE001 - log it, then exit with an error code
        stats = getattr(exc, "stats", {})
        finish_crawl(conn, crawl_id, "failed", stats, str(exc))
        print(f"Crawl {crawl_id} thất bại: {exc}", file=sys.stderr)
        sys.exit(1)
    finish_crawl(conn, crawl_id, "success", stats)
    return crawl_id, stats


def run_pilot(args):
    from ads.crawler.source import preview_rows

    rows = preview_rows(args.pilot)
    conflict = None
    try:
        data = extract(rows, args.regions, args.start, args.end)
        stats = data.stats
        stats.update(advertisers=len(data.advertisers), creatives=len(data.creatives),
                     rows_loaded=len(data.regions), bytes_billed=0)
    except DataConflict as exc:
        conflict, stats = exc, {"rows_source": len(rows), "bytes_billed": 0}
    summary = {"mode": "pilot", "stats": dict(stats)}
    if args.dry_run:
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
        if conflict:
            print(f"Dữ liệu xung đột, sẽ không nạp: {conflict}", file=sys.stderr)
            sys.exit(1)
        return

    def work():
        if conflict:
            raise conflict
        with conn.transaction():
            upsert(conn, data)
        return stats

    with connect() as conn:
        before = table_counts(conn)
        summary["crawl_id"], _ = run_logged(conn, "pilot", args, "preview:creative_stats", work)
        after = table_counts(conn)
    summary["new_rows"] = {t: after[t] - before[t] for t in after}
    summary["table_totals"] = after
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))


def progress_printer(label):
    started = time.monotonic()
    marks = {"next": 1_000_000}

    def progress(n):
        if n >= marks["next"]:
            print(f"  {label} {n:,} dòng ({time.monotonic() - started:.0f}s)", file=sys.stderr, flush=True)
            marks["next"] += 1_000_000
    return progress


def run_snapshot(args):
    if not (args.execute or args.resume_job):
        info = snapshot.export_snapshot(args.regions, args.start, args.end, execute=False)
        info["note"] = "Chỉ dry run, chưa tạo job trả phí. Thêm --execute để chạy thật."
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return

    source_ref = str(snapshot.snapshot_dir(args.regions, args.start, args.end))
    with connect() as conn:
        holder = {}

        def work():
            info = snapshot.export_snapshot(args.regions, args.start, args.end, execute=True,
                                            resume_job=args.resume_job, progress=progress_printer("đã tải"))
            holder.update(info)
            return {"rows_source": info["job_rows"], "rows_loaded": info["parquet_rows"],
                    "bytes_billed": info.get("bytes_billed") or 0}

        holder["crawl_id"], _ = run_logged(conn, "snapshot", args, source_ref, work)
    print(json.dumps(holder, ensure_ascii=False, indent=2, default=str))


def run_load_snapshot(args):
    from ads.crawler.bulk import copy_to_staging, load_from_staging

    directory = Path(args.load_snapshot) if args.load_snapshot else \
        snapshot.snapshot_dir(args.regions, args.start, args.end)
    manifest = snapshot.read_manifest(directory)
    if not manifest:
        sys.exit(f"Chưa có snapshot hoàn chỉnh ở {directory}; chạy --snapshot --execute trước")
    # The small sample in the repo (scripts/ads/make_sample.py) is logged separately so it is not taken for a full load.
    mode = "sample" if manifest.get("sample") else "full" if args.limit is None else "full-test"
    started = time.monotonic()
    progress = progress_printer("đã COPY")

    with connect() as conn:
        if args.truncate_first:
            conn.execute("TRUNCATE creative_regions, creatives, advertisers")
            print("  đã xóa dữ liệu cũ của 3 bảng (crawl_log giữ nguyên)", file=sys.stderr)
        before = table_counts(conn)

        def work():
            copied = copy_to_staging(conn, snapshot.iter_snapshot_batches(directory, args.limit), progress)
            print(f"  COPY xong {copied:,} dòng, đang kiểm tra và UPSERT...", file=sys.stderr, flush=True)
            try:
                return load_from_staging(conn)
            except DataConflict as exc:
                exc.stats = {"rows_source": copied}
                raise

        crawl_id, stats = run_logged(conn, mode, args, str(directory), work)
        after = table_counts(conn)
        stats["facts"] = run_refresh(conn, args, "facts", crawl_id)
    if args.limit is None and stats["rows_source"] != manifest["parquet_rows"]:
        print(f"CẢNH BÁO: COPY {stats['rows_source']} dòng, manifest ghi {manifest['parquet_rows']}", file=sys.stderr)
    print(json.dumps({"mode": mode, "crawl_id": crawl_id, "snapshot": str(directory),
                      "job_id": manifest["job_id"], "stats": stats,
                      "new_rows": {t: after[t] - before[t] for t in after}, "table_totals": after,
                      "seconds": round(time.monotonic() - started)},
                     ensure_ascii=False, indent=2, default=str))


def run_refresh(conn, args, kind, crawl_id=None):
    """Rebuild ad_facts (kind="facts") or agg_* (kind="aggregates").

    A failure here does not damage the loaded data: it only warns and returns None.
    """
    if kind == "facts":
        from ads.crawler.facts import refresh_facts as refresh
        label = "bảng phẳng ad_facts"
    else:
        from ads.crawler.aggregates import refresh_aggregates as refresh
        label = "bảng tổng hợp agg_*"
    print(f"  đang dựng {label}...", file=sys.stderr, flush=True)
    try:
        return refresh(conn, args.regions, args.start, args.end, crawl_id,
                       log=lambda msg: print(msg, file=sys.stderr, flush=True))
    except Exception as exc:  # noqa: BLE001
        print(f"CẢNH BÁO: dựng {label} thất bại ({exc}); dữ liệu đã nạp vẫn giữ nguyên. "
              f"Chạy lại: python -m scripts.ads.crawl --refresh-{kind}", file=sys.stderr)
        return None


def run_refresh_only(args, kind):
    with connect() as conn:
        crawl_id = conn.execute("SELECT MAX(crawl_id) FROM crawl_log WHERE status = 'success' "
                                "AND mode IN ('full', 'full-test', 'sample', 'pilot')").fetchone()[0]
        counts = run_refresh(conn, args, kind, crawl_id)
    if counts is None:
        sys.exit(1)
    print(json.dumps({"mode": f"refresh-{kind}", "crawl_id": crawl_id, "counts": counts},
                     ensure_ascii=False, indent=2))


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = parse_args()
    if args.pilot is not None:
        run_pilot(args)
    elif args.snapshot:
        run_snapshot(args)
    elif args.refresh_facts:
        run_refresh_only(args, "facts")
    elif args.refresh_aggregates:
        run_refresh_only(args, "aggregates")
    else:
        run_load_snapshot(args)


if __name__ == "__main__":
    main()
