"""Đối chiếu tool ads_stats (đọc ad_facts) với bảng tổng hợp agg_* của tuần 2, và đo thời gian.

agg_* đã được kiểm chứng với SQL đếm trực tiếp (scripts/check_aggregates.py) và với BigQuery
(scripts/reconcile.py), nên dùng làm chuẩn cho 15 câu nghiệp vụ Q01–Q15.

Chạy sau --refresh-facts (cần agg_* còn dữ liệu):
  python scripts/check_facts.py [--regions DE,FR,ES] [--output data/week03/check_facts.json]
Thoát mã 1 nếu có chênh lệch.
"""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mcp_server.ads import catalog, db, tools  # noqa: E402

OVERVIEW_COLS = ("advertisers", "creatives", "grant_creatives", "region_records", "records_with_bounds")


def agg(sql, params=()):
    return db.run(sql, params)


def tool_value(measure, filters=None, group_by=None):
    """Gọi đúng hàm tool; trả ({khóa: số}, giây)."""
    started = time.monotonic()
    result = tools.ads_stats(measure, group_by, filters, limit=catalog.MAX_TIME_ROWS if group_by and any(
        catalog.DIMENSIONS[d].time_col for d in group_by) else catalog.MAX_LIMIT)
    seconds = time.monotonic() - started
    if not group_by:
        return {"ALL": result["total"]}, seconds
    dim = group_by[0]
    return {str(r[dim]): r[measure] for r in result["rows"]}, seconds


def checks(regions):
    """(tên, câu hỏi, hàm lấy số từ tool, hàm lấy số chuẩn từ agg_*)."""
    out = []
    # Q01, Q05, Q08, Q10, Q14: từng vùng (group_by region) và ALL (không nhóm).
    tool_specs = {
        "advertisers": ("advertisers", None),
        "creatives": ("creatives", None),
        "grant_creatives": ("creatives", {"is_grant": True}),
        "region_records": ("region_records", None),
        "records_with_bounds": ("records_with_bounds", None),
    }
    for col in OVERVIEW_COLS:
        measure, filters = tool_specs[col]
        out.append((f"overview {col} theo vùng", "Q01/05/08/10/14",
                    lambda m=measure, f=filters: tool_value(m, f, ["region"]),
                    lambda c=col: {r["region_code"]: r[c] for r in agg(
                        f"SELECT region_code, {c} FROM agg_overview WHERE region_code <> 'ALL'")}))
        out.append((f"overview {col} ALL", "Q01/05/08/14",
                    lambda m=measure, f=filters: tool_value(m, f),
                    lambda c=col: {"ALL": agg(f"SELECT {c} FROM agg_overview WHERE region_code = 'ALL'")[0][c]}))
    for region in (None, *regions):
        code = region or "ALL"
        flt = {"region": [region]} if region else None
        out.append((f"top_advertisers {code}", "Q02/Q11",
                    lambda f=flt: tool_value("creatives", f, ["advertiser"]),
                    lambda c=code: {r["advertiser_id"]: r["total_creatives"] for r in agg(
                        "SELECT advertiser_id, total_creatives FROM agg_advertiser_creatives WHERE region_code = %s "
                        "ORDER BY total_creatives DESC, advertiser_id LIMIT %s", [c, catalog.MAX_LIMIT])}))
        for dim, agg_dim, table, measure in (
                ("advertiser_location", "location", "agg_advertiser_dim", "advertisers"),
                ("verification_status", "verification_status", "agg_advertiser_dim", "advertisers"),
                ("ad_format", "ad_format", "agg_creative_dim", "creatives"),
                ("topic", "topic", "agg_creative_dim", "creatives"),
                ("funded_by", "funded_by", "agg_creative_dim", "creatives")):
            col = "total_advertisers" if measure == "advertisers" else "total_creatives"
            out.append((f"{dim} {code}", "Q03/04/06/07/09",
                        lambda f=flt, d=dim, m=measure: tool_value(m, f, [d]),
                        lambda c=code, d=agg_dim, t=table, k=col: {r["value"]: r[k] for r in agg(
                            f"SELECT value, {k} FROM {t} WHERE region_code = %s AND dim = %s "
                            f"ORDER BY {k} DESC, value LIMIT %s", [c, d, catalog.MAX_LIMIT])}))
    for region in regions:
        flt = {"region": [region]}
        for kind in ("first_shown", "last_shown"):
            out.append((f"daily {kind} {region}", "Q12/Q13",
                        lambda f=flt, k=kind: tool_value("creatives", f, [f"{k}_day"]),
                        lambda r=region, k=kind: {str(x["day"]): x["total_creatives"] for x in agg(
                            "SELECT day, total_creatives FROM agg_daily WHERE region_code = %s AND kind = %s "
                            "AND day BETWEEN %s AND %s", [r, k, catalog.PERIOD_START, catalog.PERIOD_END])}))
        out.append((f"impression_group {region}", "Q15",
                    lambda f=flt: tool_value("creatives", f, ["impression_group"]),
                    lambda r=region: {x["lower_bound_group"]: x["total_creatives"] for x in agg(
                        "SELECT lower_bound_group, total_creatives FROM agg_lower_bound WHERE region_code = %s",
                        [r])}))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--regions", default="DE,FR,ES", help="các vùng kiểm tra theo vùng")
    parser.add_argument("--only", help="chỉ chạy các phép có tên chứa chuỗi này")
    parser.add_argument("--output", type=Path, help="ghi kết quả JSON")
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    regions = [r.strip().upper() for r in args.regions.split(",") if r.strip()]

    results, failed = [], 0
    for name, question, from_tool, from_agg in checks(regions):
        if args.only and args.only not in name:
            continue
        try:
            got, seconds = from_tool()
            error = None
        except Exception as exc:  # noqa: BLE001 - ghi lại lỗi của tool (vd. quá thời gian)
            got, seconds, error = {}, None, str(exc)
        expected = from_agg()
        ok = error is None and got == expected
        failed += not ok
        diff = {k: (got.get(k), expected.get(k)) for k in set(got) | set(expected) if got.get(k) != expected.get(k)}
        results.append({"check": name, "question": question, "ok": ok, "seconds": seconds,
                        "groups": len(expected), "error": error, "diff": dict(list(diff.items())[:5])})
        shown = f"{seconds:6.1f}s" if seconds is not None else "  lỗi "
        print(f"{'OK  ' if ok else 'SAI '} {shown}  {name}" + (f"  {error or list(diff.items())[:3]}"
                                                               if not ok else ""), flush=True)

    timed = [r["seconds"] for r in results if r["seconds"] is not None]
    print(f"\n{len(results) - failed}/{len(results)} khớp; thời gian: tối đa {max(timed, default=0):.1f}s, "
          f"trung vị {sorted(timed)[len(timed) // 2] if timed else 0:.1f}s")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
