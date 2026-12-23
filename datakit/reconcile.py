"""Compare the compiler with hand-written SQL on the real database: datasets/<name>/reconcile.yaml.

Each entry: label, request (same as the tool arguments), sql (hand-written, {schema} = dataset schema). Compares the
sets of (group, value) rounded to 4 digits and reports how long the compiled query took.

Also checks every declared scope {dimension: v}: the unfiltered total must equal the total filtered by dimension = v
(the filter really runs through the compiler's joins). A difference means the declaration is wrong.
"""

import time
from decimal import Decimal

from psycopg.errors import QueryCanceled

from . import spec
from .compiler import Filter, Request, compile_stats, parse_request
from .naming import q, schema_name


def _norm(rows):
    return {tuple(round(float(x), 4) if isinstance(x, (int, float, Decimal)) and not isinstance(x, bool) else x
                  for x in r) for r in rows}


def run(dataset, conn, progress=print, path=None, scopes=True):
    """path: another reconcile file (e.g. a draft); default datasets/<name>/reconcile.yaml. scopes: also check the scope
    declarations of the measures.
    """
    model = spec.load_model(dataset)
    cases = spec.read_yaml(path or spec.dataset_dir(dataset) / "reconcile.yaml")["cases"]
    results = []
    for case in cases:
        comp = compile_stats(model, dataset, parse_request(case["request"]))
        started = time.perf_counter()
        try:
            cur = conn.execute(comp.sql, comp.params)
            seconds = time.perf_counter() - started
            names = [d.name for d in cur.description]
            keep = [i for i, n in enumerate(names) if n in comp.group_columns or n in comp.measure_columns]
            got = _norm([[r[i] for i in keep] for r in cur.fetchall()])
            want = _norm(conn.execute(case["sql"].format(schema=q(schema_name(dataset)))).fetchall())
        except QueryCanceled:
            seconds = time.perf_counter() - started
            results.append({"label": case["label"], "ok": False, "rows": 0, "seconds": round(seconds, 2),
                            "timeout": True})
            progress(f"QUÁ GIỜ  {case['label']}: dừng sau {seconds:.0f} s (statement_timeout)")
            continue
        ok = got == want
        results.append({"label": case["label"], "ok": ok, "rows": len(got), "seconds": round(seconds, 2)})
        progress(f"{'KHỚP' if ok else 'LỆCH'}  {case['label']}: {len(got)} dòng, {seconds:.2f} s")
        if not ok:
            progress(f"    chỉ compiler có: {sorted(got - want, key=str)[:3]}")
            progress(f"    chỉ SQL tay có:  {sorted(want - got, key=str)[:3]}")
    if scopes:
        results += check_scopes(model, dataset, conn, progress)
    return results


def check_scopes(model, dataset, conn, progress=print):
    """Every (measure, dimension, v) in a scope: unfiltered == filtered (apply_scope=False really runs the filter)."""
    results = []
    for name, ms in model.measures.items():
        for dim, value in ms.scope.items():
            plain = compile_stats(model, dataset, Request([name]))
            filtered = compile_stats(model, dataset, Request([name], [], [Filter(dim, "eq", value)]),
                                     apply_scope=False)
            label = f"scope {name}: {dim} = {value}"
            started = time.perf_counter()
            try:
                a = _norm(conn.execute(plain.sql, plain.params).fetchall())
                b = _norm(conn.execute(filtered.sql, filtered.params).fetchall())
            except QueryCanceled:
                seconds = time.perf_counter() - started
                results.append({"label": label, "ok": False, "rows": 0, "seconds": round(seconds, 2), "timeout": True})
                progress(f"QUÁ GIỜ  {label}: dừng sau {seconds:.0f} s (statement_timeout)")
                continue
            seconds = time.perf_counter() - started
            ok = a == b
            results.append({"label": label, "ok": ok, "rows": 1, "seconds": round(seconds, 2)})
            progress(f"{'KHỚP' if ok else 'LỆCH'}  {label}: không lọc {sorted(a, key=str)} / có lọc "
                     f"{sorted(b, key=str)}, {seconds:.2f} s")
    return results
