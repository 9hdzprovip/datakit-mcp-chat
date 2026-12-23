"""datakit command line. Run it from the repo root:

  python -m datakit profile <dataset> --source <project.dataset> [--tables a,b] [--sample N]   # study the source (free)
  python -m datakit check <dataset>                 # validate the YAML files and compare columns (metadata, free)
  python -m datakit estimate <dataset>              # dry run: bytes a query would scan (free)
  python -m datakit snapshot <dataset> [--execute]  # download to Parquet; tables with `where` need --execute (billed)
  python -m datakit load <dataset> [--snapshot DIR] [--replace]   # load a snapshot (default: latest) into PostgreSQL
  python -m datakit reconcile <dataset> [--file F]   # compiler vs hand-written SQL (datasets/<name>/reconcile.yaml)
  python -m datakit sql <dataset> "<SELECT...>" [--limit N] [--timeout S]   # read-only SQL on the loaded data
  python -m datakit serve <dataset> [--http] [--host H] [--port P]   # MCP server (stdio, or HTTP for LibreChat)
  python -m datakit eval <dataset> [--set main|holdout] [--only M01,M02] [--output F]   # real chat through LibreChat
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
    from common.settings import pg_conninfo

    model, source = _load_spec(args.dataset)
    path = args.snapshot or snap.latest_snapshot(args.dataset)
    if path is None:
        print("Chưa có snapshot nào; chạy `python -m datakit snapshot <dataset>` trước.", file=sys.stderr)
        return 1
    print(f"Nạp {path} vào schema {load.schema_name(args.dataset)} ({'replace' if args.replace else 'upsert'})")
    result = load.load(args.dataset, model, path, pg_conninfo(), replace=args.replace,
                       null_strings=source.null_strings)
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
    from common.settings import pg_conninfo

    info = pg_conninfo()
    info["options"] = f"-c statement_timeout={args.timeout * 1000}"   # slow queries are reported as QUÁ GIỜ instead of hanging
    with psycopg.connect(**info, autocommit=True) as conn:
        results = reconcile.run(args.dataset, conn, path=args.file, scopes=not args.no_scope,
                                progress=lambda s: print(s, flush=True))
    ok = sum(r["ok"] for r in results)
    print(f"{ok}/{len(results)} khớp")
    return 0 if ok == len(results) else 1


def cmd_sql(args):
    """Read-only SQL on the dataset schema, to inspect loaded data: read-only session, timeout, and search_path =
    ds_<name> so table names need no schema. PostgreSQL rejects any write.
    """
    import psycopg

    from .settings import readonly_conninfo

    with psycopg.connect(**readonly_conninfo(args.dataset, args.timeout)) as conn:
        for sql in [s for s in args.query.split(";") if s.strip()]:
            cur = conn.execute(sql)
            cols = [d.name for d in cur.description or []]
            rows = cur.fetchmany(args.limit + 1)
            print("-- " + " ".join(sql.split())[:160])
            print(" | ".join(cols))
            for r in rows[:args.limit]:
                print(" | ".join("NULL" if v is None else str(v) for v in r))
            if len(rows) > args.limit:
                print(f"... (cắt ở {args.limit} dòng)")
    return 0


def cmd_serve(args):
    from .server import serve

    spec.load_model(args.dataset)       # report spec errors before opening the stdio channel
    serve(args.dataset, http=args.http, host=args.host, port=args.port)
    return 0


def cmd_eval(args):
    import json
    from pathlib import Path

    from . import evaluate

    only = {c.strip() for c in args.only.split(",")} if args.only else None
    results = []
    for i in range(1, args.repeat + 1):
        if args.repeat > 1:
            print(f"--- lần {i}/{args.repeat} ---")
        for r in evaluate.run(args.dataset, args.set, only, provider=args.provider, model_name=args.model):
            results.append({"run": i, **r})
    ok = sum(r["ok"] for r in results)
    flagged = sum(bool(r["unverified_numbers"]) for r in results)
    print(f"{ok}/{len(results)} đạt; {flagged} câu có số không thấy trong kết quả tool (xem lại: tự tính hay bịa)")
    if args.repeat > 1:
        s = evaluate.summarize(results)
        print(f"Tỷ lệ đạt {s['percent']}% qua {args.repeat} lần; lúc đạt lúc trượt: {s['unstable'] or 'không'}; "
              f"luôn trượt: {s['always_fail'] or 'không'}")
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


def cmd_profile(args):
    from . import profile

    tables = [t.strip() for t in args.tables.split(",")] if args.tables else None
    print(f"Khảo sát {args.source} (metadata + tabledata.list, không chạy query)")
    result = profile.profile_bigquery(args.source, tables, sample=args.sample)
    folder = profile.write(args.dataset, result, spec.DATASETS)
    rel = result["relations"]
    flagged = sum(len(c.get("flags", [])) for t in result["tables"].values() for c in t["columns"].values())
    print(f"Đã ghi {folder / 'profile.md'}: {len(result['tables'])} bảng, {len(rel['foreign_keys'])} quan hệ ứng "
          f"viên, {len(rel['cycles'])} vòng (nhiều đường nối), {flagged} cảnh báo cột.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m datakit", description="Bộ công cụ chatbot dữ liệu tổng quát")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, func, help_ in (("profile", cmd_profile, "khảo sát dataset nguồn trước khi viết model.yaml"),
                              ("check", cmd_check, "kiểm tra spec và so cột với nguồn"),
                              ("estimate", cmd_estimate, "ước lượng byte (dry run)"),
                              ("snapshot", cmd_snapshot, "tải nguồn về Parquet"),
                              ("load", cmd_load, "nạp snapshot vào PostgreSQL"),
                              ("reconcile", cmd_reconcile, "so compiler với SQL viết tay"),
                              ("sql", cmd_sql, "chạy SQL chỉ đọc trên dữ liệu đã nạp (kiểm dữ liệu)"),
                              ("serve", cmd_serve, "chạy MCP server cho dataset"),
                              ("eval", cmd_eval, "chạy bộ câu hỏi chat qua LibreChat và chấm")):
        p = sub.add_parser(name, help=help_)
        p.add_argument("dataset")
        p.set_defaults(func=func)
        if name == "snapshot":
            p.add_argument("--execute", action="store_true", help="cho phép chạy query tính tiền (bảng có where)")
        if name == "serve":
            import os
            p.add_argument("--http", action="store_true", help="Streamable HTTP (/mcp) thay vì stdio")
            p.add_argument("--host", default=os.environ.get("MCP_HOST", "127.0.0.1"))
            p.add_argument("--port", type=int, default=int(os.environ.get("MCP_PORT", "8000")))
        if name == "profile":
            p.add_argument("--source", required=True, help="<project>.<dataset> trên BigQuery")
            p.add_argument("--tables", help="chỉ các bảng này, cách nhau bằng dấu phẩy")
            p.add_argument("--sample", type=int, default=20_000, help="số dòng mẫu mỗi bảng")
        if name == "eval":
            p.add_argument("--set", choices=("main", "holdout"), default="main")
            p.add_argument("--only", help="chỉ chạy các mã này, cách nhau bằng dấu phẩy")
            p.add_argument("--output", help="ghi kết quả đầy đủ ra file JSON")
            p.add_argument("--provider", default="DeepSeek")
            p.add_argument("--model", default="deepseek-flash")
            p.add_argument("--repeat", type=int, default=1,
                           help="chạy cả bộ N lần để đo độ ổn định (mô hình không tất định)")
        if name == "reconcile":
            p.add_argument("--file", help="file đối chiếu khác (mặc định datasets/<tên>/reconcile.yaml)")
            p.add_argument("--no-scope", action="store_true", help="bỏ qua bước kiểm scope của measure")
            p.add_argument("--timeout", type=int, default=120, help="giây tối đa mỗi câu (mặc định 120)")
        if name == "sql":
            p.add_argument("query", help="một hoặc nhiều câu SELECT, cách nhau bằng ';'")
            p.add_argument("--limit", type=int, default=50, help="số dòng in tối đa mỗi câu")
            p.add_argument("--timeout", type=int, default=60, help="giây tối đa mỗi câu")
        if name == "load":
            p.add_argument("--snapshot", help="thư mục snapshot (mặc định: mới nhất)")
            p.add_argument("--replace", action="store_true", help="xóa bảng cũ rồi nạp lại từ đầu")
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (spec.SpecError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2
