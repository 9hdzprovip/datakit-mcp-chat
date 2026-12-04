"""So kết quả compiler với SQL viết tay trên database thật: datasets/<tên>/reconcile.yaml.

Mỗi mục: label, request (như tham số tool), sql (viết tay, {schema} = schema của dataset). So tập (nhóm, giá trị)
sau khi làm tròn 4 chữ số; báo thời gian chạy của câu compiler.
"""

import time
from decimal import Decimal

from . import spec
from .compiler import compile_stats, parse_request
from .load import q, schema_name


def _norm(rows):
    return {tuple(round(float(x), 4) if isinstance(x, (int, float, Decimal)) and not isinstance(x, bool) else x
                  for x in r) for r in rows}


def run(dataset, conn, progress=print, path=None):
    """path: file đối chiếu khác (vd. bản nháp); mặc định datasets/<tên>/reconcile.yaml."""
    model = spec.load_model(dataset)
    cases = spec.read_yaml(path or spec.dataset_dir(dataset) / "reconcile.yaml")["cases"]
    results = []
    for case in cases:
        comp = compile_stats(model, dataset, parse_request(case["request"]))
        started = time.perf_counter()
        cur = conn.execute(comp.sql, comp.params)
        seconds = time.perf_counter() - started
        names = [d.name for d in cur.description]
        keep = [i for i, n in enumerate(names) if n in comp.group_columns or n in comp.measure_columns]
        got = _norm([[r[i] for i in keep] for r in cur.fetchall()])
        want = _norm(conn.execute(case["sql"].format(schema=q(schema_name(dataset)))).fetchall())
        ok = got == want
        results.append({"label": case["label"], "ok": ok, "rows": len(got), "seconds": round(seconds, 2)})
        progress(f"{'KHỚP' if ok else 'LỆCH'}  {case['label']}: {len(got)} dòng, {seconds:.2f} s")
        if not ok:
            progress(f"    chỉ compiler có: {sorted(got - want, key=str)[:3]}")
            progress(f"    chỉ SQL tay có:  {sorted(want - got, key=str)[:3]}")
    return results
