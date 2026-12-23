"""Ask a question set through LibreChat and grade it: python -m datakit eval <dataset> --set main|holdout.

Uses the same API as the web UI, with an agent that only has the dataset's MCP tools. Grading:
- tool: some call matches `expect` (tool, measures, group_by, filters, date range), see datasets/<name>/questions.yaml.
- answer_sql (optional): a SELECT run on the loaded data while grading; every value it returns (number, date, text)
  must appear in the answer. Catches answers that call the right tool but state a wrong number or date.
- numbers: whether large numbers in the answer appear in the tool output (a warning, not a failure: the model may
  compute numbers itself if it says so).
Costs model tokens. Needs a test account: LIBRECHAT_TEST_EMAIL/PASSWORD (environment or librechat/.env.test).
"""

import json
import os
import re
import time
from datetime import date, datetime, timedelta
from decimal import Decimal

from common.librechat import LibreChat
from common.settings import ROOT, load_env

from . import spec
from .compiler import Filter, scope_redundant

TOOLS = ("describe", "query", "export", "records", "values")


# --- Grade tool calls (pure functions) -------------------------------------------------------------------------


def default_grain(m, dim):
    d = m.dimensions.get(dim)
    if d is None or d.type != "time":
        return None
    return "month" if "month" in d.grains else d.grains[0]


def norm_group(m, g):
    dim, _, grain = str(g).partition(":")
    return dim if not grain or grain == default_grain(m, dim) else f"{dim}:{grain}"


def norm_value(v):
    if isinstance(v, str):
        return v.strip().casefold()
    if isinstance(v, list):
        return sorted(norm_value(x) for x in v)
    return v


def date_range(filters, dimension):
    """Date filters of one dimension -> (from, to), both included; None if there are none."""
    start = end = None
    for f in filters:
        if f.get("dimension") != dimension:
            continue
        try:
            d = date.fromisoformat(str(f.get("value"))[:10])
        except ValueError:
            continue
        op = f.get("op")
        if op in ("gte", "eq"):
            start = d
        if op == "gt":
            start = d + timedelta(days=1)
        if op in ("lte", "eq"):
            end = d
        if op == "lt":
            end = d - timedelta(days=1)
    return (start, end) if start or end else None


def call_matches(m, call, exp):
    if exp.get("tool") and call["tool"] != exp["tool"]:
        return False
    args = call.get("args") or {}
    if "measures" in exp and not set(exp["measures"]) <= set(args.get("measures") or []):
        return False
    if "group_by" in exp and ({norm_group(m, g) for g in args.get("group_by") or []}
                              != {norm_group(m, g) for g in exp["group_by"]}):
        return False
    for key in ("entity", "dimension"):
        if key in exp and args.get(key) != exp[key]:
            return False
    actual = [f for f in args.get("filters") or [] if isinstance(f, dict)]
    grouped = {norm_group(m, g).split(":")[0] for g in args.get("group_by") or []}
    for want in exp.get("filters", []):
        # Filtering one value (eq) equals grouping by that dimension and reading the row (if group_by is open).
        if ("group_by" not in exp and want["dimension"] in grouped and want.get("op", "eq") == "eq"
                and not isinstance(want.get("value"), list)):
            continue
        if not any(f.get("dimension") == want["dimension"]
                   and ("op" not in want or f.get("op") == want["op"])
                   and ("value" not in want or norm_value(f.get("value")) == norm_value(want["value"])
                        or norm_value(f.get("value")) == [norm_value(want["value"])])
                   for f in actual):
            return False
    allowed = {f["dimension"] for f in exp.get("filters", [])}
    if "date_range" in exp:
        dr = exp["date_range"]
        allowed.add(dr["dimension"])
        if date_range(actual, dr["dimension"]) != (date.fromisoformat(dr["from"]), date.fromisoformat(dr["to"])):
            return False
    if "filters" in exp or "date_range" in exp or exp.get("tool") in ("query", "records"):
        # An extra filter (dimension not in expect) changes the question, unless it is implied by the scope of every
        # requested measure (the compiler drops it, so the result is the same as without it).
        asked = exp.get("measures") or args.get("measures") or []
        for f in actual:
            if f.get("dimension") in allowed:
                continue
            dim, _, part = str(f.get("dimension")).partition(":")
            flt = Filter(dim, f.get("op", "eq"), f.get("value"), part or None)
            if not asked or not all(scope_redundant(m, n, flt) for n in asked):
                return False
    return True


def grade(m, calls, expect):
    # any_call: a question about data that does not exist. Any tool call, or none, is fine; answer_has does the grading.
    # Saying "not available" and then calling a tool for related numbers is a good answer, not a mistake.
    if expect.get("any_call"):
        return True
    if not calls:
        return bool(expect.get("none_ok"))
    options = expect.get("any") or [{k: v for k, v in expect.items() if k != "none_ok"}]
    return any(call_matches(m, c, o) for c in calls for o in options)


# --- Check numbers ---------------------------------------------------------------------------------------------

_NUMBER = re.compile(r"(?<![\w.,])(\d{1,3}(?:[., \u00a0\u202f]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
                     r"(\s*(?:tỷ|triệu|nghìn|ngàn|k\b|K\b|M\b))?")
_SCALE = {"tỷ": 1e9, "triệu": 1e6, "nghìn": 1e3, "ngàn": 1e3, "k": 1e3, "K": 1e3, "M": 1e6}


def parse_number(text):
    """'8.128.346,70' / '8,128,346.70' / '4,22' -> float. The last separator is decimal unless 3 digits follow it."""
    t = re.sub(r"[ \u00a0\u202f]", "", text)
    seps = [i for i, ch in enumerate(t) if ch in ".,"]
    if not seps:
        return float(t)
    last = seps[-1]
    decimals = len(t) - last - 1
    if len(seps) == 1 and decimals == 3 and len(t[:last]) <= 3 and t[last] == ".":
        return float(t.replace(".", ""))
    if decimals == 3 and len({t[i] for i in seps}) == 1:
        return float(re.sub(r"[.,]", "", t))
    return float(re.sub(r"[.,]", "", t[:last]) + "." + t[last + 1:])


def _numbers(text):
    """Every number in a text -> [(original text, value, has a tỷ/triệu... unit)]. With a unit, a single separator is the
    decimal one ('3,106 tỷ' = 3.106 x 10^9).
    """
    out = []
    for match in _NUMBER.finditer(text):
        raw, scale = match.group(1), (match.group(2) or "").strip()
        try:
            if scale and len(re.findall(r"[.,]", raw)) == 1 and not re.search(r"[ \u00a0\u202f]", raw):
                value = float(raw.replace(",", ".")) * _SCALE[scale]
            else:
                value = parse_number(raw) * _SCALE.get(scale, 1)
        except ValueError:
            continue
        out.append((match, raw, scale, value))
    return out


def answer_numbers(text):
    """Numbers worth checking in an answer: >= 100, without years (1900-2100) and numbers inside dates."""
    out = []
    for match, raw, scale, value in _numbers(text):
        if value < 100 or (not scale and raw.isdigit() and 1900 <= value <= 2100):
            continue
        if value == 100 and text[match.end():match.end() + 2].lstrip().startswith("%"):
            continue        # "100%" in the total row of a share table
        out.append((match.group(0).strip(), value, bool(scale)))
    return out


def _clip(output, limit=4000):
    """Tool output stored in the eval file (so later analysis needs no SQL rerun), cut when too long."""
    if output is None:
        return None
    text = output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + f"... (cắt, dài {len(text)} ký tự)"


def tool_numbers(calls):
    found = []

    def walk(x):
        if isinstance(x, bool):
            return
        if isinstance(x, (int, float)):
            found.append(float(x))
        elif isinstance(x, str):        # numbers inside labels, e.g. the range "450000-500000"
            found.extend(v for *_, v in _numbers(x))
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    for c in calls:
        out = c.get("output")
        try:
            walk(json.loads(out) if isinstance(out, str) else out)
        except (TypeError, ValueError):
            pass
    return found


def unverified_numbers(answer, calls):
    """Numbers in the answer that match nothing in the tool output (rounding tolerance 0.5%; with 'triệu'...: 1%)."""
    known = tool_numbers(calls)
    bad = []
    for raw, value, scaled in answer_numbers(answer):
        tol = 0.01 if scaled else 0.005
        if not any(abs(value - k) <= max(1.0, tol * abs(k)) for k in known):
            bad.append(raw)
    return bad


def _date_found(answer, d):
    """Date present in the answer as 2026-11-29, 29/11/2026, 29/11, 29-11-2026 or 29.11.2026."""
    if d.isoformat() in answer:
        return True
    return re.search(rf"(?<!\d)0?{d.day}[/.-]0?{d.month}(?!\d)", answer) is not None


def missing_values(answer, values):
    """Expected values (from answer_sql) missing from the answer. Numbers: 0.5% rounding tolerance (with tỷ/triệu...: 1%);
    dates: several formats; text: case-insensitive. NULL and booleans are skipped.
    """
    nums = [(v, bool(scale)) for _, _, scale, v in _numbers(answer)]
    missing = []
    for value in values:
        if value is None or isinstance(value, bool):
            continue
        if isinstance(value, (date, datetime)):
            d = value.date() if isinstance(value, datetime) else value
            if not _date_found(answer, d):
                missing.append(d.isoformat())
        elif isinstance(value, (int, float, Decimal)):
            v = float(value)
            if not any(abs(v - n) <= max(0.05, (0.01 if scaled else 0.005) * abs(v)) for n, scaled in nums):
                missing.append(_plain(v))
        elif str(value).strip().casefold() not in answer.casefold():
            missing.append(str(value))
    return missing


def _plain(v):
    return str(int(v)) if float(v).is_integer() else str(v)


def expected_values(conn, sql, max_rows=20):
    """Run answer_sql (read-only session) -> every cell of the first max_rows rows."""
    rows = conn.execute(sql).fetchmany(max_rows)
    return [v for row in rows for v in row]


# --- Run a question set ----------------------------------------------------------------------------------------


def run(dataset, case_set="main", only=None, url="http://127.0.0.1:3080", provider="DeepSeek",
        model_name="deepseek-flash", server=None, progress=print):
    m = spec.load_model(dataset)
    cases = spec.read_yaml(spec.dataset_dir(dataset) / "questions.yaml")[case_set]
    load_env(ROOT / "librechat" / ".env.test")
    email, password = os.environ.get("LIBRECHAT_TEST_EMAIL"), os.environ.get("LIBRECHAT_TEST_PASSWORD")
    if not email or not password:
        raise RuntimeError("Cần LIBRECHAT_TEST_EMAIL và LIBRECHAT_TEST_PASSWORD (môi trường hoặc librechat/.env.test)")
    server = server or dataset
    chat = LibreChat(url, server, TOOLS, "datakit-eval")
    chat.login(email, password)
    agent_id = chat.agent(f"DataKit {dataset} (test)", provider, model_name,
                          description=f"Agent test tự động của datakit ({server})")
    progress(f"Agent DataKit {dataset} (test) — {provider}/{model_name}")
    db = None
    if any(c.get("answer_sql") for code, c in cases.items() if not only or code in only):
        import psycopg

        from .settings import readonly_conninfo

        db = psycopg.connect(**readonly_conninfo(dataset, timeout=120), autocommit=True)
    results = []
    for code, case in cases.items():
        if only and code not in only:
            continue
        started = time.perf_counter()
        try:
            _, message = chat.ask(agent_id, case["q"])
            calls, answer = chat.parse(message)
            error = None
        except (RuntimeError, TimeoutError) as exc:
            calls, answer, error = [], "", str(exc)
        ok_tool = not error and grade(m, calls, case["expect"])
        ok_answer = not case.get("answer_has") or any(s.casefold() in answer.casefold() for s in case["answer_has"])
        missing = []
        if case.get("answer_sql") and not error:
            missing = missing_values(answer, expected_values(db, case["answer_sql"]))
            ok_answer = ok_answer and not missing
        bad_numbers = unverified_numbers(answer, calls)
        r = {"code": code, "question": case["q"], "ok": ok_tool and ok_answer, "tool_ok": ok_tool,
             "answer_ok": ok_answer, "answer_missing": missing, "unverified_numbers": bad_numbers, "seconds": round(time.perf_counter() - started),
             "calls": [{"tool": c["tool"], "args": c["args"], "output": _clip(c.get("output"))} for c in calls],
             "answer": answer, "error": error}
        results.append(r)
        mark = "ĐẠT " if r["ok"] else "TRƯỢT"
        progress(f"{mark} {code} ({r['seconds']} s) {case['q']}")
        for c in r["calls"]:
            progress(f"      {c['tool']} {json.dumps(c['args'], ensure_ascii=False)}")
        if bad_numbers:
            progress(f"      số không thấy trong kết quả tool: {bad_numbers}")
        if error:
            progress(f"      lỗi: {error}")
    if db is not None:
        db.close()
    return results


def summarize(results):
    """Combine several runs (each result has 'run'): overall pass rate and questions that pass only sometimes."""
    by_code = {}
    for r in results:
        by_code.setdefault(r["code"], []).append(r["ok"])
    passed = sum(sum(v) for v in by_code.values())
    total = sum(len(v) for v in by_code.values())
    return {"passed": passed, "total": total,
            "percent": round(100 * passed / total, 1) if total else 0.0,
            "always_ok": sorted(c for c, v in by_code.items() if all(v)),
            "unstable": {c: f"{sum(v)}/{len(v)}" for c, v in sorted(by_code.items()) if 0 < sum(v) < len(v)},
            "always_fail": sorted(c for c, v in by_code.items() if not any(v))}
