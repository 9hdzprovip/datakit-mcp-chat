"""Đo thử partition phụ theo first_shown (gợi ý của mentor) trên riêng vùng DE.

Dựng bảng thử bench_de_fs: chép ad_facts_de (21,6 triệu dòng), chia partition RANGE theo first_shown
(mỗi năm 2023–2025 một partition, năm 2026 mỗi tháng một partition), cùng index phụ như ad_facts.
Rồi chạy cùng một bộ câu (sinh bằng build_stats_query của tool, lọc region=DE) trên ad_facts hiện tại
và trên bảng thử, xen kẽ thứ tự, lấy trung vị. Không sửa ad_facts.

  python scripts/bench_subpartition.py --build          # dựng bảng thử (~10 phút, thêm ~5 GB)
  python scripts/bench_subpartition.py --rounds 3 [--output data/week03/bench_subpartition.json]
  python scripts/bench_subpartition.py --drop           # xóa bảng thử
"""

import argparse
import json
import re
import statistics
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402

from crawler.facts import INDEXES  # noqa: E402
from crawler.settings import pg_conninfo  # noqa: E402
from mcp_server.ads import catalog, queries  # noqa: E402

TABLE = "bench_de_fs"
BASELINE = "ad_facts"   # tool đọc bảng này; lọc region=DE thì PostgreSQL chỉ đọc ad_facts_de


def partitions():
    """(tên, từ ngày, đến ngày không gồm). Trước 2026 theo năm, 2026 theo tháng."""
    out = [(f"{TABLE}_{y}", date(y, 1, 1), date(y + 1, 1, 1)) for y in (2023, 2024, 2025)]
    out += [(f"{TABLE}_2026_{m:02d}", date(2026, m, 1), date(2026, m + 1, 1)) for m in range(1, 11)]
    return out


def build(conn, log=print):
    started = time.monotonic()

    def step(message):
        log(f"  {message} ({time.monotonic() - started:.0f}s)")

    conn.execute(f"DROP TABLE IF EXISTS {TABLE}")
    # Không có khóa chính (region_code, creative_id): khóa chính của bảng partition phải chứa cột
    # partition (first_shown). Đây cũng là một nhược điểm của phương án.
    conn.execute(f"CREATE TABLE {TABLE} (LIKE ad_facts INCLUDING DEFAULTS) PARTITION BY RANGE (first_shown)")
    for name, start, end in partitions():
        conn.execute(f"CREATE TABLE {name} PARTITION OF {TABLE} FOR VALUES FROM ('{start}') TO ('{end}')")
    conn.execute(f"CREATE TABLE {TABLE}_default PARTITION OF {TABLE} DEFAULT")
    conn.execute("SET work_mem = '512MB'")
    conn.execute("SET maintenance_work_mem = '1GB'")
    rows = conn.execute(f"INSERT INTO {TABLE} SELECT * FROM ad_facts_de").rowcount
    step(f"đã chép {rows:,} dòng")
    for name, cols in INDEXES.items():
        conn.execute(f"CREATE INDEX {name.replace('ad_facts', TABLE)} ON {TABLE} {cols}")
    step("đã tạo index")
    conn.commit()
    conn.execute(f"ANALYZE {TABLE}")
    conn.commit()
    step("đã ANALYZE")
    sizes = conn.execute(
        "SELECT c.relname, c.reltuples::bigint, pg_total_relation_size(c.oid) FROM pg_inherits i "
        "JOIN pg_class c ON c.oid = i.inhrelid WHERE i.inhparent = %s::regclass ORDER BY c.relname",
        [TABLE]).fetchall()
    for name, tuples, size in sizes:
        log(f"    {name:<22} {tuples:>12,} dòng  {size / 2**20:>7,.0f} MB")


# (tên, measure, group_by, filters). Mọi câu lọc DE; ngày lấy theo dữ liệu tháng 10/2026.
OCT = {"first_shown_from": "2026-10-01", "first_shown_to": "2026-10-31"}
QUERIES = [
    ("Creative theo định dạng", "creatives", ["ad_format"], {}),
    ("Top nhà quảng cáo theo số creative", "creatives", ["advertiser"], {}),
    ("Số nhà quảng cáo", "advertisers", None, {}),
    ("Creative theo tháng ghi nhận đầu", "creatives", ["first_shown_month"], {}),
    ("Đang chạy ngày 31/10 theo định dạng", "creatives", ["ad_format"],
     {"active_from": "2026-10-31", "active_to": "2026-10-31"}),
    ("Ghi nhận lần cuối theo ngày, tháng 10 (Q13)", "creatives", ["last_shown_day"],
     {"last_shown_from": "2026-10-01", "last_shown_to": "2026-10-31"}),
    ("Creative mới theo ngày, tháng 10 (Q12)", "creatives", ["first_shown_day"], OCT),
    ("Creative mới 25–31/10 theo định dạng", "creatives", ["ad_format"],
     {"first_shown_from": "2026-10-25", "first_shown_to": "2026-10-31"}),
    ("Nhà quảng cáo có creative mới tháng 10", "advertisers", None, OCT),
    ("Top nhà quảng cáo, creative mới tháng 10", "creatives", ["advertiser"], OCT),
    ("Creative mới năm 2025 theo chủ đề", "creatives", ["topic"],
     {"first_shown_from": "2025-01-01", "first_shown_to": "2025-12-31"}),
]


def sql_for(measure, group_by, filters):
    where = queries.build_where(catalog.Filters(region=["DE"], **filters))
    sql, params, _ = queries.build_stats_query(measure, group_by, where, limit=catalog.MAX_LIMIT)
    return sql, params


def on_table(sql, table):
    return re.sub(r"\bFROM ad_facts\b", f"FROM {table}", sql)


def scanned(conn, sql, params):
    """Số partition theo ngày kế hoạch thực thi đọc (bỏ qua partition default, luôn rỗng)."""
    plan = conn.execute("EXPLAIN (FORMAT JSON) " + sql, params).fetchone()[0]
    found = set()

    def walk(node):
        if node.get("Relation Name", "").startswith(f"{TABLE}_2"):
            found.add(node["Relation Name"])
        for child in node.get("Plans", []):
            walk(child)
    walk(plan[0]["Plan"])
    return len(found)


def bench(conn, rounds, log=print):
    conn.execute("SET work_mem = '128MB'")          # giống mcp_server/ads/db.run
    conn.execute("SET max_parallel_workers_per_gather = 8")
    conn.execute("SET statement_timeout = 120000")
    results = []
    for title, measure, group_by, filters in QUERIES:
        sql, params = sql_for(measure, group_by, filters)
        tables = [BASELINE, TABLE]
        times = {t: [] for t in tables}
        answers = {}
        for r in range(rounds):
            for table in (tables if r % 2 == 0 else tables[::-1]):  # xen kẽ để bộ nhớ đệm không thiên vị
                started = time.monotonic()
                rows = conn.execute(on_table(sql, table), params).fetchall()
                times[table].append(time.monotonic() - started)
                answers[table] = rows
        base, test = (statistics.median(times[t]) for t in tables)
        same = answers[BASELINE] == answers[TABLE]
        parts = scanned(conn, on_table(sql, TABLE), params)
        results.append({"query": title, "measure": measure, "group_by": group_by, "filters": filters,
                        "baseline_s": [round(x, 2) for x in times[BASELINE]],
                        "subpartition_s": [round(x, 2) for x in times[TABLE]],
                        "baseline_median": round(base, 2), "subpartition_median": round(test, 2),
                        "partitions_scanned": parts, "same_result": same})
        log(f"{title:<44} {base:6.1f}s  {test:6.1f}s  {base / test if test else 0:5.1f}x  "
            f"{parts:>2}/{len(partitions())} partition{'' if same else '  KẾT QUẢ KHÁC'}", flush=True)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--build", action="store_true", help="dựng bảng thử từ ad_facts_de")
    group.add_argument("--drop", action="store_true", help="xóa bảng thử")
    parser.add_argument("--rounds", type=int, default=3, help="số lần chạy mỗi câu trên mỗi bảng")
    parser.add_argument("--output", type=Path, help="ghi kết quả JSON")
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    with psycopg.connect(**pg_conninfo()) as conn:
        if args.drop:
            conn.execute(f"DROP TABLE IF EXISTS {TABLE}")
            print(f"Đã xóa {TABLE}")
            return
        if args.build:
            print(f"Dựng {TABLE} từ ad_facts_de...")
            build(conn)
            return
        print(f"{'Câu hỏi (DE)':<44} {'ad_facts':>7}  {'thử':>6}  {'nhanh':>5}  đọc")
        results = bench(conn, args.rounds)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
