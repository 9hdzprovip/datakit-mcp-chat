"""Đối chiếu bảng tổng hợp (agg_*) với SQL đếm trực tiếp trên 3 bảng chính.

Chạy sau --refresh-aggregates: python scripts/check_aggregates.py [--region ES]
Mỗi phép đếm trực tiếp quét hàng chục triệu dòng (vài chục giây đến vài phút), chỉ chạy khi cần
kiểm chứng. Thoát mã 1 nếu có chênh lệch.
"""

import argparse
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402

from crawler.settings import pg_conninfo  # noqa: E402

SCOPE = "r.region_code = ANY(%(regions)s) AND r.first_shown <= %(end)s AND r.last_shown >= %(start)s"
IN_SCOPE = f"EXISTS (SELECT 1 FROM creative_regions r WHERE r.creative_id = c.creative_id AND {SCOPE})"


def checks(region):
    """(tên, SQL tổng hợp, SQL trực tiếp); cả hai trả các dòng (khóa, số) đã sắp xếp."""
    return [
        # COUNT(DISTINCT) kèm ROLLUP trên 45 triệu dòng chạy hơn 10 phút (sắp xếp một luồng); đếm ID khác
        # nhau bằng SELECT DISTINCT (hash, song song) cho vùng chọn và ALL, kết quả tương đương.
        (f"overview {region} + ALL",
         "SELECT region_code, advertisers, creatives, grant_creatives, region_records, records_with_bounds "
         "FROM agg_overview WHERE region_code IN (%(region)s, 'ALL') ORDER BY 1",
         "WITH rec AS (SELECT r.region_code AS k, COUNT(*) AS n, COUNT(*) FILTER (WHERE r.times_shown_lower_bound "
         "IS NOT NULL AND r.times_shown_upper_bound IS NOT NULL) AS b FROM creative_regions r "
         f"WHERE {SCOPE} GROUP BY ROLLUP(r.region_code)), "
         "cr AS (SELECT %(region)s AS k, COUNT(*) AS n, COUNT(*) FILTER (WHERE g) AS g FROM ("
         "SELECT DISTINCT r.creative_id, c.is_funded_by_google_ad_grants AS g FROM creative_regions r "
         "JOIN creatives c USING (creative_id) WHERE r.region_code = %(region)s AND r.first_shown <= %(end)s "
         "AND r.last_shown >= %(start)s) x UNION ALL SELECT 'ALL', COUNT(*), "
         f"COUNT(*) FILTER (WHERE c.is_funded_by_google_ad_grants) FROM creatives c WHERE {IN_SCOPE}), "
         "adv AS (SELECT %(region)s AS k, COUNT(*) AS n FROM (SELECT DISTINCT c.advertiser_id FROM creative_regions r "
         "JOIN creatives c USING (creative_id) WHERE r.region_code = %(region)s AND r.first_shown <= %(end)s "
         "AND r.last_shown >= %(start)s) x UNION ALL SELECT 'ALL', COUNT(*) FROM (SELECT DISTINCT c.advertiser_id "
         f"FROM creatives c WHERE {IN_SCOPE}) y) "
         "SELECT cr.k, adv.n, cr.n, cr.g, rec.n, rec.b FROM cr JOIN adv USING (k) "
         "JOIN rec ON COALESCE(rec.k, 'ALL') = cr.k ORDER BY 1"),
        (f"top_advertisers {region}",
         "SELECT advertiser_id, total_creatives FROM agg_advertiser_creatives WHERE region_code = %(region)s "
         "ORDER BY total_creatives DESC, advertiser_id LIMIT 20",
         "SELECT c.advertiser_id, COUNT(*) FROM creatives c WHERE EXISTS (SELECT 1 FROM creative_regions r "
         "WHERE r.creative_id = c.creative_id AND r.region_code = %(region)s AND r.first_shown <= %(end)s "
         "AND r.last_shown >= %(start)s) GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 20"),
        ("creative ad_format ALL",
         "SELECT value, total_creatives FROM agg_creative_dim WHERE region_code = 'ALL' AND dim = 'ad_format' "
         "ORDER BY 1",
         f"SELECT COALESCE(c.ad_format, 'UNKNOWN'), COUNT(*) FROM creatives c WHERE {IN_SCOPE} GROUP BY 1 ORDER BY 1"),
        ("advertiser verification ALL",
         "SELECT value, total_advertisers FROM agg_advertiser_dim WHERE region_code = 'ALL' "
         "AND dim = 'verification_status' ORDER BY 1",
         "SELECT COALESCE(a.verification_status, 'UNKNOWN'), COUNT(*) FROM advertisers a WHERE a.advertiser_id IN "
         f"(SELECT c.advertiser_id FROM creatives c WHERE {IN_SCOPE}) GROUP BY 1 ORDER BY 1"),
        (f"daily first_shown {region}",
         "SELECT day, total_creatives FROM agg_daily WHERE region_code = %(region)s AND kind = 'first_shown' "
         "AND day BETWEEN %(start)s AND %(end)s ORDER BY 1",
         "SELECT r.first_shown, COUNT(DISTINCT r.creative_id) FROM creative_regions r WHERE r.region_code = %(region)s "
         "AND r.first_shown <= %(end)s AND r.last_shown >= %(start)s "
         "AND r.first_shown BETWEEN %(start)s AND %(end)s GROUP BY 1 ORDER BY 1"),
        (f"lower_bound {region}",
         "SELECT lower_bound_group, total_creatives FROM agg_lower_bound WHERE region_code = %(region)s ORDER BY 1",
         "SELECT CASE WHEN r.times_shown_lower_bound IS NULL THEN 'UNKNOWN' WHEN r.times_shown_lower_bound < 0 "
         "THEN 'INVALID' WHEN r.times_shown_lower_bound < 1000 THEN '0-999' WHEN r.times_shown_lower_bound < 10000 "
         "THEN '1000-9999' WHEN r.times_shown_lower_bound < 100000 THEN '10000-99999' ELSE '100000+' END, "
         "COUNT(DISTINCT r.creative_id) FROM creative_regions r WHERE r.region_code = %(region)s "
         "AND r.first_shown <= %(end)s AND r.last_shown >= %(start)s GROUP BY 1 ORDER BY 1"),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--region", default="ES", choices=("DE", "FR", "ES"),
                        help="vùng dùng cho các phép đối chiếu theo vùng (ES nhỏ nhất, chạy nhanh nhất)")
    args = parser.parse_args()
    params = {"regions": ["DE", "FR", "ES"], "start": date(2026, 10, 1), "end": date(2026, 10, 31),
              "region": args.region}
    failed = 0
    with psycopg.connect(**pg_conninfo(), autocommit=True) as conn:
        conn.execute("SET work_mem = '256MB'")
        for name, agg_sql, raw_sql in checks(args.region):
            t0 = time.monotonic()
            agg = [tuple(r) for r in conn.execute(agg_sql, params).fetchall()]
            t1 = time.monotonic()
            raw = [tuple(r) for r in conn.execute(raw_sql, params).fetchall()]
            t2 = time.monotonic()
            ok = agg == raw and bool(agg)
            failed += not ok
            print(f"{'KHỚP ' if ok else 'LỆCH '} {name:30} {len(agg):4} dòng | tổng hợp {t1 - t0:6.2f}s"
                  f" | trực tiếp {t2 - t1:6.1f}s", flush=True)
            if not ok:
                print(f"   tổng hợp: {agg[:5]}\n   trực tiếp: {raw[:5]}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
