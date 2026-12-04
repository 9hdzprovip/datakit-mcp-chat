"""Dòng lệnh datakit. Chạy từ thư mục gốc repo:

  python -m datakit check <dataset>                 # kiểm tra model.yaml/source.yaml + so cột với nguồn (metadata, miễn phí)
  python -m datakit estimate <dataset>              # dry run: số byte nếu phải chạy query (miễn phí)
  python -m datakit snapshot <dataset> [--execute]  # tải về Parquet; bảng có where cần --execute (tính tiền)
  python -m datakit load <dataset> [--snapshot DIR] [--replace]   # nạp snapshot (mặc định: mới nhất) vào PostgreSQL
  python -m datakit reconcile <dataset>             # so compiler với SQL viết tay (datasets/<tên>/reconcile.yaml)
"""

import argparse
import sys

from . import spec
from . import snapshot as snap
from .connectors import make_connector


def _load_spec(name):
    model = spec.load_model(name)
    return model, spec.load_source(name, model)


def cmd_check(args):
    model, source = _load_spec(args.dataset)
    print(f"Spec hợp lệ: {len(model.entities)} entity, {len(model.measures)} measure, "
          f"{len(model.dimensions)} dimension.")
    conn = make_connector(source, model)
    errors = conn.check_columns()
    for entity, info in conn.table_info().items():
        print(f"  {entity}: {info['rows']:,} dòng, {info['bytes'] / 1e9:.3f} GB, sửa lần cuối {info['modified']}")
    if errors:
        print("Cột lệch với nguồn:")
        for e in errors:
            print(f"  - {e}")
        return 1
    print("Cột và kiểu khớp với nguồn.")
    return 0


def cmd_estimate(args):
    from .connectors.bigquery import needs_query

    model, source = _load_spec(args.dataset)
    conn = make_connector(source, model)
    total = 0
    for entity in model.entities:
        bytes_ = conn.estimate(entity)
        paid = needs_query(source, entity)
        total += bytes_ if paid else 0
        how = "query, TÍNH TIỀN" if paid else "tabledata.list, không tính byte quét"
        print(f"  {entity}: {bytes_ / 1e9:.3f} GB nếu chạy query; cách tải: {how}")
    print(f"Tổng byte tính tiền khi snapshot: {total / 1e9:.3f} GB (giới hạn mỗi query "
          f"{source.max_bytes_billed / 1e9:.1f} GB)")
    return 0


def cmd_snapshot(args):
    model, source = _load_spec(args.dataset)
    path = snap.take_snapshot(args.dataset, model, source, make_connector(source, model), execute=args.execute)
    print(f"Đã ghi snapshot: {path}")
    return 0


def cmd_load(args):
    from . import load
    from .settings import pg_conninfo

    model, _ = _load_spec(args.dataset)
    path = args.snapshot or snap.latest_snapshot(args.dataset)
    if path is None:
        print("Chưa có snapshot nào; chạy `python -m datakit snapshot <dataset>` trước.", file=sys.stderr)
        return 1
    print(f"Nạp {path} vào schema {load.schema_name(args.dataset)} ({'replace' if args.replace else 'upsert'})")
    result = load.load(args.dataset, model, path, pg_conninfo(), replace=args.replace)
    print(f"Xong load_id={result['load_id']} trong {result['seconds']} giây.")
    bad = {k: v for k, v in result["orphans"].items() if v}
    if bad:
        print("Cảnh báo: dòng có khóa ngoại trỏ tới dòng không tồn tại (join sẽ bỏ qua):")
        for rel, n in bad.items():
            print(f"  {rel}: {n:,}")
    return 0


def cmd_reconcile(args):
    import psycopg

    from . import reconcile
    from .settings import pg_conninfo

    with psycopg.connect(**pg_conninfo()) as conn:
        results = reconcile.run(args.dataset, conn)
    ok = sum(r["ok"] for r in results)
    print(f"{ok}/{len(results)} khớp")
    return 0 if ok == len(results) else 1


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m datakit", description="Bộ công cụ chatbot dữ liệu tổng quát")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, func, help_ in (("check", cmd_check, "kiểm tra spec và so cột với nguồn"),
                              ("estimate", cmd_estimate, "ước lượng byte (dry run)"),
                              ("snapshot", cmd_snapshot, "tải nguồn về Parquet"),
                              ("load", cmd_load, "nạp snapshot vào PostgreSQL"),
                              ("reconcile", cmd_reconcile, "so compiler với SQL viết tay")):
        p = sub.add_parser(name, help=help_)
        p.add_argument("dataset")
        p.set_defaults(func=func)
        if name == "snapshot":
            p.add_argument("--execute", action="store_true", help="cho phép chạy query tính tiền (bảng có where)")
        if name == "load":
            p.add_argument("--snapshot", help="thư mục snapshot (mặc định: mới nhất)")
            p.add_argument("--replace", action="store_true", help="xóa bảng cũ rồi nạp lại từ đầu")
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (spec.SpecError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2
