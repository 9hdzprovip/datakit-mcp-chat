"""Chạy bộ câu hỏi chat qua LibreChat và chấm: python -m datakit eval <dataset> --set main|holdout.

Gọi đúng API mà giao diện web dùng, với agent chỉ có tool MCP của dataset. Chấm:
- tool: có lời gọi khớp expect (tool, measures, group_by, filters, khoảng ngày) — xem datasets/<tên>/questions.yaml.
- answer_sql (tùy chọn): câu SELECT chạy trên dữ liệu đã nạp lúc chấm; mọi giá trị nó trả (số, ngày, chữ) phải có
  trong câu trả lời — bắt trường hợp gọi tool đúng mà trả lời sai số/ngày.
- numbers: các con số lớn trong câu trả lời có xuất hiện trong kết quả tool không (cảnh báo, không đánh trượt:
  mô hình được tự tính nếu ghi rõ).
Tốn token mô hình. Cần tài khoản test: LIBRECHAT_TEST_EMAIL/PASSWORD (môi trường hoặc librechat/.env.test).
"""

import json
import os
import re
import time
import urllib.error
import urllib.request
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

from . import spec
from .compiler import Filter, scope_redundant
from .settings import ROOT, load_env

NO_PARENT = "00000000-0000-0000-0000-000000000000"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130.0 Safari/537.36 datakit-eval"
TOOLS = ("describe", "query", "records", "values")


# --- Chấm lời gọi tool (hàm thuần) -----------------------------------------------------------------------------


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
    """Các bộ lọc ngày của một chiều → (từ, đến) tính cả hai đầu; None nếu không có."""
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
        # Lọc một giá trị (eq) ≡ nhóm theo đúng chiều đó rồi đọc dòng cần tìm (khi expect không ràng buộc group_by).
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
        # Bộ lọc thừa (chiều không có trong expect) làm đổi nghĩa câu hỏi — trừ khi trùng scope của mọi measure
        # được hỏi (compiler bỏ nó, kết quả như không lọc).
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
    # any_call: câu hỏi về thứ dữ liệu không có. Gọi tool nào (hoặc không gọi) cũng được, chấm bằng answer_has:
    # mô hình nói "không có" rồi gọi thêm tool để đưa số liên quan là câu trả lời tốt, không phải lỗi.
    if expect.get("any_call"):
        return True
    if not calls:
        return bool(expect.get("none_ok"))
    options = expect.get("any") or [{k: v for k, v in expect.items() if k != "none_ok"}]
    return any(call_matches(m, c, o) for c in calls for o in options)


# --- Kiểm tra con số --------------------------------------------------------------------------------------------

_NUMBER = re.compile(r"(?<![\w.,])(\d{1,3}(?:[., \u00a0\u202f]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
                     r"(\s*(?:tỷ|triệu|nghìn|ngàn|k\b|K\b|M\b))?")
_SCALE = {"tỷ": 1e9, "triệu": 1e6, "nghìn": 1e3, "ngàn": 1e3, "k": 1e3, "K": 1e3, "M": 1e6}


def parse_number(text):
    """'8.128.346,70' / '8,128,346.70' / '4,22' → float. Dấu cuối cùng là dấu thập phân nếu theo sau ≠ 3 chữ số."""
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
    """Mọi số trong văn bản → [(chuỗi gốc, giá trị, có chữ đơn vị tỷ/triệu…)]. Có đơn vị mà chỉ một dấu phân cách thì
    đó là dấu thập phân ('3,106 tỷ' = 3,106 × 10⁹)."""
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
    """Số đáng kiểm trong câu trả lời: ≥ 100, bỏ năm (1900–2100) và số trong ngày tháng."""
    out = []
    for match, raw, scale, value in _numbers(text):
        if value < 100 or (not scale and raw.isdigit() and 1900 <= value <= 2100):
            continue
        if value == 100 and text[match.end():match.end() + 2].lstrip().startswith("%"):
            continue        # "100%" ở dòng tổng của bảng tỷ lệ
        out.append((match.group(0).strip(), value, bool(scale)))
    return out


def _clip(output, limit=4000):
    """Kết quả tool lưu vào file eval (để phân tích sau không phải chạy lại SQL), cắt bớt nếu quá dài."""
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
        elif isinstance(x, str):        # số trong nhãn, vd. khoảng "450000-500000"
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
    """Con số trong câu trả lời không khớp số nào trong kết quả tool (sai số làm tròn: 0,5%; có 'triệu'... : 1%)."""
    known = tool_numbers(calls)
    bad = []
    for raw, value, scaled in answer_numbers(answer):
        tol = 0.01 if scaled else 0.005
        if not any(abs(value - k) <= max(1.0, tol * abs(k)) for k in known):
            bad.append(raw)
    return bad


def _date_found(answer, d):
    """Ngày có trong câu trả lời: 2026-11-29, 29/11/2026, 29/11, 29-11-2026, 29.11.2026."""
    if d.isoformat() in answer:
        return True
    return re.search(rf"(?<!\d)0?{d.day}[/.-]0?{d.month}(?!\d)", answer) is not None


def missing_values(answer, values):
    """Giá trị đáp án (từ answer_sql) không thấy trong câu trả lời. Số: sai số làm tròn 0,5% (có tỷ/triệu…: 1%);
    ngày: nhiều cách viết; chữ: không phân biệt hoa thường. NULL và đúng/sai bỏ qua."""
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
    """Chạy answer_sql (phiên chỉ đọc) → mọi ô của tối đa max_rows dòng đầu."""
    rows = conn.execute(sql).fetchmany(max_rows)
    return [v for row in rows for v in row]


# --- LibreChat -------------------------------------------------------------------------------------------------


class LibreChat:
    def __init__(self, base_url, server):
        self.base, self.server, self.token, self.credentials = base_url.rstrip("/"), server, None, None
        self.suffix = f"_mcp_{server}"

    def call(self, method, path, body=None, retry=True):
        headers = {"User-Agent": USER_AGENT, "Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                status, text = response.status, response.read().decode()
        except urllib.error.HTTPError as exc:
            status, text = exc.code, exc.read().decode(errors="replace")
        if status == 401 and retry and self.credentials and "expired" in text:
            self.login(**self.credentials)
            return self.call(method, path, body, retry=False)
        if status not in (200, 201):
            raise RuntimeError(f"{method} {path} -> {status}: {text[:300]}")
        return json.loads(text) if text.strip().startswith(("{", "[")) else text

    def login(self, email, password):
        self.credentials, self.token = {"email": email, "password": password}, None
        self.token = self.call("POST", "/api/auth/login", self.credentials)["token"]

    def agent(self, name, provider, model):
        tools = [f"sys__server__sys{self.suffix}", *(t + self.suffix for t in TOOLS)]
        found = self.call("GET", "/api/agents")
        for a in found.get("data", found) if isinstance(found, dict) else found:
            if a.get("name") == name:
                patch = {}
                if sorted(a.get("tools") or []) != sorted(tools):
                    patch["tools"] = tools
                if a.get("model") != model or a.get("provider") != provider:
                    patch.update(model=model, provider=provider)
                if patch:
                    self.call("PATCH", f"/api/agents/{a['id']}", patch)
                return a["id"]
        return self.call("POST", "/api/agents", {"name": name, "provider": provider, "model": model, "tools": tools,
                                                 "description": f"Agent test tự động của datakit ({self.server})"})["id"]

    def ask(self, agent_id, text, conversation_id=None, parent_id=NO_PARENT, timeout=240):
        started = self.call("POST", "/api/agents/chat/agents", {
            "text": text, "sender": "User", "isCreatedByUser": True, "endpoint": "agents", "agent_id": agent_id,
            "conversationId": conversation_id, "parentMessageId": parent_id, "messageId": str(uuid.uuid4()),
            "isContinued": False, "isTemporary": False})
        conversation_id = started["conversationId"]
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            time.sleep(1.5)
            if self.call("GET", f"/api/agents/chat/status/{conversation_id}").get("active"):
                continue
            messages = self.call("GET", f"/api/messages/{conversation_id}")
            answers = [x for x in messages if not x.get("isCreatedByUser")]
            if answers and len(answers) * 2 >= len(messages):
                return conversation_id, max(answers, key=lambda x: x.get("createdAt", ""))
        raise TimeoutError(f"Quá {timeout} giây chưa có câu trả lời (hội thoại {conversation_id})")

    def parse(self, message):
        calls, texts = [], []
        for part in message.get("content") or []:
            if part.get("type") == "tool_call":
                c = part["tool_call"]
                args = c.get("args") or {}
                calls.append({"tool": c.get("name", "").removesuffix(self.suffix),
                              "args": json.loads(args) if isinstance(args, str) and args.strip() else args or {},
                              "output": c.get("output")})
            elif part.get("type") == "text":
                v = part.get("text")
                texts.append(v.get("value", "") if isinstance(v, dict) else v or "")
        return calls, "\n".join(texts).strip() or (message.get("text") or "")


def passed(tool_ok, answer_ok, sql_checked):
    """Đạt = câu trả lời đúng và (gọi tool đúng kỳ vọng, hoặc số đã khớp answer_sql).

    Câu có answer_sql thì số trong câu trả lời đã được kiểm với SQL tay: mô hình đi đường gọi tool khác (vd. nhóm
    thêm một chiều rồi đọc đúng dòng) mà số vẫn khớp thì vẫn đạt. Câu không có answer_sql chấm theo đường gọi tool.
    """
    return answer_ok and (tool_ok or sql_checked)


def run(dataset, case_set="main", only=None, url="http://127.0.0.1:3080", provider="DeepSeek",
        model_name="deepseek-flash", server=None, progress=print):
    m = spec.load_model(dataset)
    cases = spec.read_yaml(spec.dataset_dir(dataset) / "questions.yaml")[case_set]
    load_env(ROOT / "librechat" / ".env.test")
    email, password = os.environ.get("LIBRECHAT_TEST_EMAIL"), os.environ.get("LIBRECHAT_TEST_PASSWORD")
    if not email or not password:
        raise RuntimeError("Cần LIBRECHAT_TEST_EMAIL và LIBRECHAT_TEST_PASSWORD (môi trường hoặc librechat/.env.test)")
    chat = LibreChat(url, server or dataset)
    chat.login(email, password)
    agent_id = chat.agent(f"DataKit {dataset} (test)", provider, model_name)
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
        missing, sql_checked = [], False
        if case.get("answer_sql") and not error:
            expected = expected_values(db, case["answer_sql"])
            missing = missing_values(answer, expected)
            ok_answer = ok_answer and not missing
            sql_checked = bool(expected)
        bad_numbers = unverified_numbers(answer, calls)
        r = {"code": code, "question": case["q"], "ok": passed(ok_tool, ok_answer, sql_checked), "tool_ok": ok_tool,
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
    """Gộp kết quả nhiều lần chạy (mỗi dòng có 'run'): tỷ lệ đạt tổng và câu lúc đạt lúc trượt."""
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
