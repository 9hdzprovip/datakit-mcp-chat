"""Compare ads_stats queries over all 3 regions at once with the split by region (build_stats_query split=...).

Only reads ad_facts. Every query runs both ways, the results must be identical, and times are recorded. A separate limit
(--timeout, default 120 seconds) shows how long the unsplit query really takes instead of stopping at 50 seconds.
The result is used to choose AUTO_SPLIT in ads/mcp_server/catalog.py.

  python -m scripts.bench.split [--only advertisers] [--rounds 1] [--output data/week04/bench_split.json]
"""

import argparse
import json
import sys
import time
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from ads.mcp_server import catalog, params, queries
from common.readonly_db import to_json
from common.settings import pg_conninfo

# (name, measure, group_by, filters). The split mode is in the name: concat / union / sum.
CASES = [
    ("SLOW1 advertisers × topic × region [concat]", "advertisers", ["topic", "region"], {}),
    ("SLOW2 advertisers × duration × impression [union]", "advertisers",
     ["duration_bucket", "impression_group"], {}),
    ("advertisers × duration_bucket [union]", "advertisers", ["duration_bucket"], {}),
    ("advertisers × impression_group [union]", "advertisers", ["impression_group"], {}),
    ("creatives × first_shown_year × advertiser [union]", "creatives", ["first_shown_year", "advertiser"], {}),
    ("Q01 advertisers toàn phạm vi [union]", "advertisers", [], {}),
    ("Q03 advertisers × advertiser_location [union]", "advertisers", ["advertiser_location"], {}),
    ("Q01 advertisers × region [concat]", "advertisers", ["region"], {}),
    ("Q10 creatives × region [concat]", "creatives", ["region"], {}),
    ("creatives × impression_group [union]", "creatives", ["impression_group"], {}),
    ("Q02 creatives × advertiser [sum]", "creatives", ["advertiser"], {}),
    ("Q07 creatives × topic [sum]", "creatives", ["topic"], {}),
    ("Q14 region_records × has_bounds [sum]", "region_records", ["has_bounds"], {}),
]


def timed(sql, params, timeout_ms):
    """Run one query with its own limit; return (rows, or None on timeout, seconds)."""
    conninfo = pg_conninfo()
    conninfo["options"] = f"-c default_transaction_read_only=on -c statement_timeout={timeout_ms}"
    started = time.monotonic()
    try:
        with psycopg.connect(**conninfo, row_factory=dict_row) as conn:
            conn.execute("SET work_mem = '128MB'")
            conn.execute("SET max_parallel_workers_per_gather = 8")
            rows = conn.execute(sql, params).fetchall()
    except psycopg.errors.QueryCanceled:
        return None, round(time.monotonic() - started, 1)
    return [{k: to_json(v) for k, v in r.items()} for r in rows], round(time.monotonic() - started, 1)


def bench(case, rounds, timeout_ms, log=print):
    name, measure, group_by, filters = case
    where = queries.build_where(params._filters(filters))
    limit = catalog.MAX_TIME_ROWS if any(catalog.DIMENSIONS[d].time_col for d in group_by) else catalog.MAX_LIMIT
    result = {"name": name, "measure": measure, "group_by": group_by, "filters": filters}
    rows = {}
    for label, split in (("split", True), ("gộp", False)):
        sql, sql_params, meta = queries.build_stats_query(measure, group_by, where, "desc", limit, split=split)
        times = []
        for _ in range(rounds):
            got, seconds = timed(sql, sql_params, timeout_ms)
            times.append(seconds if got is not None else None)
            rows[label] = got if got is not None else rows.get(label)
        result[label] = {"mode": meta["split"], "seconds": times}
    if rows.get("split") is not None and rows.get("gộp") is not None:
        result["same"] = rows["split"] == rows["gộp"]
    else:
        result["same"] = None

    def show(times):
        return "/".join("quá giờ" if t is None else f"{t}s" for t in times)
    log(f"{name:<52} gộp {show(result['gộp']['seconds']):>12}   chia {show(result['split']['seconds']):>12}"
        f"   giống nhau: {result['same']}")
    return result


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", help="chỉ chạy các câu có tên chứa chuỗi này")
    parser.add_argument("--rounds", type=int, default=1, help="số lần chạy mỗi cách")
    parser.add_argument("--timeout", type=int, default=120, help="giới hạn mỗi câu, giây (mặc định 120)")
    parser.add_argument("--output", type=Path, help="ghi kết quả JSON")
    args = parser.parse_args()

    results = []
    for case in CASES:
        if args.only and args.only not in case[0]:
            continue
        results.append(bench(case, args.rounds, args.timeout * 1000))
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
