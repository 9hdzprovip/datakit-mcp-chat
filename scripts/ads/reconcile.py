"""Compare Q01, Q05, Q08, Q10 and Q14 between the BigQuery snapshot result and the local PostgreSQL.

The default BigQuery table is the temporary result of the snapshot job: free to keep but gone after 24 hours, so
reconcile right after loading. The 5 questions share one GROUP BY ROLLUP(region_code) query, so the table is scanned
once. The region = NULL row is the total (distinct IDs, not the sum of the regions).
Dry run on BigQuery by default; --execute really runs it (a few GB).

Once the temporary table expired, use --parquet: DuckDB computes the same 5 numbers from the snapshot Parquet file. That
file is a complete copy of the BigQuery job result (manifest: job_rows = parquet_rows), so it costs no bytes and does
not depend on later changes in the source.

  python -m scripts.ads.reconcile
  python -m scripts.ads.reconcile --execute
  python -m scripts.ads.reconcile --parquet
"""

import argparse
import json
import sys
from datetime import date

from ads.crawler import snapshot
from common.settings import BQ_PROJECT, pg_conninfo

METRICS = ("advertisers", "creatives", "grant_creatives", "region_records", "records_with_bounds")

# Same filter as ads.crawler.bulk.OK_VIEW: valid main dates, all 3 keys present after trimming.
BQ_SQL = """
WITH ok AS (
  SELECT * FROM (
    SELECT NULLIF(TRIM(advertiser_id), '') AS advertiser_id,
           NULLIF(TRIM(creative_id), '') AS creative_id,
           NULLIF(TRIM(region_code), '') AS region_code,
           is_funded_by_google_ad_grants AS grants,
           times_shown_lower_bound AS lo, times_shown_upper_bound AS hi
    FROM `{table}` WHERE dates_valid)
  WHERE advertiser_id IS NOT NULL AND creative_id IS NOT NULL AND region_code IS NOT NULL)
SELECT region_code AS region,
       COUNT(DISTINCT advertiser_id) AS advertisers,                     -- Q01
       COUNT(DISTINCT creative_id) AS creatives,                         -- Q05, Q10
       COUNT(DISTINCT IF(grants = TRUE, creative_id, NULL)) AS grant_creatives,  -- Q08
       COUNT(*) AS region_records,                                       -- Q14
       COUNTIF(lo IS NOT NULL AND hi IS NOT NULL) AS records_with_bounds  -- Q14
FROM ok
GROUP BY ROLLUP(region_code)
"""

# Same conditions and numbers as BQ_SQL, in DuckDB syntax.
PARQUET_SQL = """
WITH ok AS (
  SELECT * FROM (
    SELECT NULLIF(TRIM(advertiser_id), '') AS advertiser_id,
           NULLIF(TRIM(creative_id), '') AS creative_id,
           NULLIF(TRIM(region_code), '') AS region_code,
           is_funded_by_google_ad_grants AS grants,
           times_shown_lower_bound AS lo, times_shown_upper_bound AS hi
    FROM read_parquet(?) WHERE dates_valid)
  WHERE advertiser_id IS NOT NULL AND creative_id IS NOT NULL AND region_code IS NOT NULL)
SELECT region_code AS region,
       COUNT(DISTINCT advertiser_id) AS advertisers,
       COUNT(DISTINCT creative_id) AS creatives,
       COUNT(DISTINCT CASE WHEN grants THEN creative_id END) AS grant_creatives,
       COUNT(*) AS region_records,
       COUNT(*) FILTER (WHERE lo IS NOT NULL AND hi IS NOT NULL) AS records_with_bounds
FROM ok
GROUP BY ROLLUP(region_code)
"""

PG_SQL = """
SELECT r.region_code AS region,
       COUNT(DISTINCT c.advertiser_id) AS advertisers,
       COUNT(DISTINCT r.creative_id) AS creatives,
       COUNT(DISTINCT r.creative_id) FILTER (WHERE c.is_funded_by_google_ad_grants) AS grant_creatives,
       COUNT(*) AS region_records,
       COUNT(*) FILTER (WHERE r.times_shown_lower_bound IS NOT NULL
                          AND r.times_shown_upper_bound IS NOT NULL) AS records_with_bounds
FROM creative_regions r
JOIN creatives c USING (creative_id)
WHERE r.region_code = ANY(%(regions)s)
  AND r.first_shown <= %(end)s AND r.last_shown >= %(start)s
GROUP BY ROLLUP(r.region_code)
"""


def key(region):
    return region or "TỔNG"


def run_bigquery(table, execute):
    from google.api_core.retry import Retry
    from google.cloud import bigquery

    sql = BQ_SQL.format(table=table)
    with bigquery.Client(project=BQ_PROJECT) as client:
        dry = client.query(sql, job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False),
                           location=snapshot.LOCATION, timeout=60, retry=Retry(deadline=60))
        info = {"estimated_bytes": dry.total_bytes_processed}
        if not execute:
            return info, None
        job = client.query(sql, job_config=bigquery.QueryJobConfig(
            use_query_cache=False, maximum_bytes_billed=20_000_000_000), location=snapshot.LOCATION)
        rows = {key(r["region"]): {m: r[m] for m in METRICS} for r in job.result(timeout=1800)}
        info["bytes_billed"] = job.total_bytes_billed
        return info, rows


def run_parquet(directory):
    import duckdb

    path = directory / "snapshot.parquet"
    with duckdb.connect() as conn:
        # Distinct IDs over 45 million rows: limit RAM and spill to disk next to the Parquet file.
        conn.execute("SET memory_limit = '4GB'")
        conn.execute("SET temp_directory = ?", [str(directory / "duckdb_tmp")])
        cur = conn.execute(PARQUET_SQL, [str(path)])
        names = [d[0] for d in cur.description]
        rows = [dict(zip(names, row)) for row in cur.fetchall()]
    return {key(r["region"]): {m: r[m] for m in METRICS} for r in rows}


def run_postgres(regions, start, end):
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(**pg_conninfo(), row_factory=dict_row) as conn:
        conn.execute("SET work_mem = '256MB'")
        rows = conn.execute(PG_SQL, {"regions": list(regions), "start": start, "end": end}).fetchall()
    return {key(r["region"]): {m: r[m] for m in METRICS} for r in rows}


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--regions", default="DE,FR,ES")
    parser.add_argument("--from", dest="start", type=date.fromisoformat, default=date(2026, 10, 1))
    parser.add_argument("--to", dest="end", type=date.fromisoformat, default=date(2026, 10, 31))
    parser.add_argument("--table", help="Bảng BigQuery để đối chiếu; mặc định là bảng kết quả "
                                        "tạm của job snapshot (ghi trong manifest, sống 24 giờ)")
    parser.add_argument("--execute", action="store_true", help="Chạy thật phía BigQuery")
    parser.add_argument("--parquet", action="store_true",
                        help="Đối chiếu với file Parquet của snapshot thay cho BigQuery (miễn phí)")
    args = parser.parse_args()
    if args.parquet and (args.table or args.execute):
        parser.error("--parquet không dùng cùng --table hoặc --execute")
    regions = [r.strip().upper() for r in args.regions.split(",") if r.strip()]
    directory = snapshot.snapshot_dir(regions, args.start, args.end)
    manifest = snapshot.read_manifest(directory)
    if not manifest and not args.table:
        sys.exit("Chưa có snapshot; chạy crawl.py --snapshot --execute trước hoặc truyền --table")

    if args.parquet:
        source = "Parquet"
        print(json.dumps({"parquet": str(directory / "snapshot.parquet"), "job_id": manifest["job_id"],
                          "job_rows": manifest["job_rows"], "parquet_rows": manifest["parquet_rows"]},
                         ensure_ascii=False), flush=True)
        bq = run_parquet(directory)
    else:
        source = "BigQuery"
        table = args.table or manifest["result_table"]
        info, bq = run_bigquery(table, args.execute)
        print(json.dumps({"table": table, **info}, ensure_ascii=False), flush=True)
        if bq is None:
            print("Chỉ dry run BigQuery. Thêm --execute để đối chiếu.")
            return
    pg = run_postgres(regions, args.start, args.end)

    mismatches = 0
    print(f"\n{'vùng':<6} {'chỉ số':<20} {source:>14} {'PostgreSQL':>14}  kết quả")
    for region in sorted(set(bq) | set(pg), key=lambda r: (r == "TỔNG", r)):
        for metric in METRICS:
            left = bq.get(region, {}).get(metric)
            right = pg.get(region, {}).get(metric)
            ok = left == right
            mismatches += not ok
            print(f"{region:<6} {metric:<20} {left!s:>14} {right!s:>14}  {'khớp' if ok else 'LỆCH'}")
    print(f"\n{'Khớp toàn bộ' if mismatches == 0 else f'{mismatches} chỉ số lệch'}")
    sys.exit(1 if mismatches else 0)


if __name__ == "__main__":
    main()
