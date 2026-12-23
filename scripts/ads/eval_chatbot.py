"""Gửi các câu hỏi nghiệp vụ (và câu ngoài lề) qua LibreChat, ghi lại tool mô hình chọn.

Gọi đúng API chat mà giao diện web dùng (POST /api/agents/chat/agents), nên mô hình nhận cùng
system prompt, cùng 3 tool MCP (data_info, ads_stats, ads_lookup) như khi gõ tay. Mỗi câu là một
hội thoại mới; câu có `follow_up` được hỏi tiếp trong cùng hội thoại. Sau mỗi câu, script:

- so tool và tham số mô hình chọn với kỳ vọng (`expect`; None = câu ngoài phạm vi hoặc không được
  phép: người đọc tự đánh giá câu trả lời);
- chạy lại đúng tool đó trên PostgreSQL local và so với kết quả LibreChat nhận được (`db_match`);
- tìm số ≥ 1000 trong câu trả lời mà không có trong kết quả tool (`unsupported_numbers`),
  tức số mô hình tự tính hoặc bịa.

Cần tài khoản LibreChat riêng cho việc test (script tự đăng ký nếu chưa có; lần đầu cần
ALLOW_REGISTRATION=true trong librechat/.env) và một agent cùng cấu hình với agent "DAC Ads"
(tự tạo nếu chưa có, tự cập nhật danh sách tool nếu đã có). Tốn một ít token của nhà cung cấp mô hình.
Sau khi sửa ads/mcp_server/server.py: build lại ads-mcp và khởi động lại LibreChat trước khi chạy.

  set LIBRECHAT_TEST_EMAIL=...        set LIBRECHAT_TEST_PASSWORD=...
  python -m scripts.ads.eval_chatbot --output data/librechat_test/results.json
  python -m scripts.ads.eval_chatbot --only Q01,Q11
"""

import argparse
import inspect
import json
import os
import re
import sys
import time
from datetime import date
from pathlib import Path

from ads.mcp_server import tools as ads_tools
from common.librechat import NO_PARENT, LibreChat
from common.settings import ROOT, load_env
from datakit.evaluate import missing_values
from scripts.ads.eval_cases import CASES, FOLLOW_UPS, HOLDOUT_CASES

TOOLS = ("data_info", "ads_stats", "ads_export", "ads_lookup")

# Bộ độc lập (--set independent): đề do agent user-questions viết chỉ từ mô tả nguồn (không biết tool làm gì), đáp án
# do agent eval-writer viết SQL trên 3 bảng gốc (không dùng ad_facts, không đọc code tool), kỳ vọng tool viết trước
# lần chạy đầu. Chỉ để đo. File JSON: [{id, q, expect, values, answer_has, answer_sql, note}]; expect = null (không
# chấm tool) hoặc danh sách bước, mỗi bước {"tool", "args"} hoặc danh sách các cách đúng.
INDEPENDENT_FILE = Path(__file__).with_name("eval_independent.json")
ANSWERS = {}  # mã câu → {"values": [...], "answer_has": [...]}
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _step(step):
    """{"tool", "args"} → (tool, args); danh sách các cách đúng → danh sách (tool, args)."""
    if isinstance(step, list):
        return [(s["tool"], s["args"]) for s in step]
    return (step["tool"], step["args"])


def load_independent(path=INDEPENDENT_FILE):
    if not path.exists():
        return []
    cases = []
    for case in json.loads(path.read_text(encoding="utf-8")):
        expect = None if case.get("expect") is None else [_step(s) for s in case["expect"]]
        cases.append((case["id"], case["q"], expect))
        def as_date(v):
            return date.fromisoformat(v) if isinstance(v, str) and ISO_DATE.fullmatch(v) else v

        values = [[as_date(o) for o in v] if isinstance(v, list) else as_date(v) for v in case.get("values") or []]
        ANSWERS[case["id"]] = {"values": values, "answer_has": case.get("answer_has") or []}
    return cases


CASE_SETS = {"main": CASES, "holdout": HOLDOUT_CASES, "independent": load_independent()}


def _norm(value):
    """Chuẩn hóa để so: chuỗi viết hoa, danh sách thành danh sách đã sắp xếp."""
    if isinstance(value, str):
        return value.strip().upper()
    if isinstance(value, list):
        return sorted(_norm(v) for v in value)
    return value


def filters_match(actual, wanted):
    """Đúng bộ lọc kỳ vọng và không thêm bộ lọc làm đổi nghĩa.

    Bỏ qua: vùng đủ cả 3 nước (= không lọc), lọc 01–31/10 trên chuỗi ngày (= mặc định của tool),
    active_to bằng active_from (một ngày).
    """
    actual = {k: v for k, v in (actual or {}).items() if v not in (None, "", [])}
    if _norm(actual.get("region")) == ["DE", "ES", "FR"]:
        actual.pop("region")
    for key in ("first_shown", "last_shown"):
        if (actual.get(f"{key}_from"), actual.get(f"{key}_to")) == ("2026-10-01", "2026-10-31") \
                and f"{key}_from" not in wanted:
            actual.pop(f"{key}_from")
            actual.pop(f"{key}_to")
    if "active_from" in wanted and "active_to" not in wanted and actual.get("active_to") == wanted["active_from"]:
        actual.pop("active_to")
    if set(actual) != set(wanted):
        return False
    for key, value in wanted.items():
        got = actual[key]
        if key in ("advertiser_name", "funded_by"):  # tìm gần đúng: chỉ cần chứa từ khóa
            if value.upper() not in str(got).upper():
                return False
        elif _norm(got) != _norm(value):
            return False
    return True


def args_match(actual, wanted):
    """So tham số theo kỳ vọng; tham số bỏ trống được thay bằng mặc định của tool."""
    defaults = {"measure": "creatives", "group_by": [], "limit": 10, "offset": 0}
    for name, value in wanted.items():
        got = actual.get(name)
        if got is None:
            got = defaults.get(name)
        if name == "filters":
            if not filters_match(got, value):
                return False
        elif name == "name":
            if not got or value.upper() not in str(got).upper():
                return False
        elif _norm(got) != _norm(value):
            return False
    return True


def grade(calls, expect):
    """'đúng' nếu mỗi bước kỳ vọng khớp một lời gọi (bước có nhiều cách đúng thì khớp một cách là đủ)."""
    if expect is None:
        return None, []
    remaining = list(calls)
    for step in expect:
        options = step if isinstance(step, list) else [step]
        hit = next((c for c in remaining for tool, wanted in options
                    if c["tool"] == tool and args_match(c["args"], wanted)), None)
        if hit is None:
            return False, [c["tool"] for c in calls]
        remaining.remove(hit)
    return True, [c["tool"] for c in remaining]


NUMBER = re.compile(r"(?<![\w.,])\d{1,3}(?:[., \u00a0\u202f]\d{3})+(?!\d)|(?<![\w.,])\d{4,}(?!\d)")


def big_numbers(text):
    """Số nguyên ≥ 1000 trong văn bản, chấp nhận dấu tách nghìn kiểu 1.234.567 / 1,234,567 / 1 234 567."""
    found = set()
    for match in NUMBER.finditer(text or ""):
        tail = text[match.end():match.end() + 2]
        if re.match(r"[.,]\d", tail):  # phần nguyên của số thập phân như 1234,5
            continue
        found.add(int(re.sub(r"\D", "", match.group())))
    return found


def json_numbers(value, found):
    if isinstance(value, dict):
        for item in value.values():
            json_numbers(item, found)
    elif isinstance(value, list):
        for item in value:
            json_numbers(item, found)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        # Câu trả lời viết số dương, làm tròn (vd. tool trả 31506.57 → "31.507").
        found.update({int(abs(value)), round(abs(value))})
    return found


def check_database(calls):
    """Chạy lại từng tool trên PostgreSQL local, so `rows` với kết quả LibreChat đã nhận."""
    results = []
    for call in calls:
        if call["tool"] not in ("ads_stats", "ads_lookup"):  # data_info: không có rows để so
            continue
        try:
            received = json.loads(call["output"])["rows"]
            tool = getattr(ads_tools, call["tool"])
            # MCP bỏ qua tham số mô hình tự thêm mà tool không có; làm giống vậy khi gọi trực tiếp.
            known = inspect.signature(tool).parameters
            direct = tool(**{k: v for k, v in call["args"].items() if k in known})["rows"]
            results.append(json.loads(json.dumps(direct)) == received)
        except Exception:  # tool báo lỗi (tham số sai, ngoài phạm vi): không có gì để so
            results.append(None)
    return results


def evaluate(question, expect, calls, answer, earlier_calls=(), code=None):
    """Chấm một câu. calls: [{tool, args, output}].

    earlier_calls: lời gọi ở các lượt trước của cùng hội thoại (câu nối tiếp như "tiếp" được nhắc lại số cũ).
    """
    tool_ok, extra = grade(calls, expect)
    supported = {2026}
    for call in [*earlier_calls, *calls]:
        try:
            json_numbers(json.loads(call["output"]), supported)
        except (TypeError, ValueError):
            supported |= big_numbers(str(call["output"]))
    result = {
        "calls": [{"tool": c["tool"], "args": c["args"]} for c in calls],
        "tool_ok": tool_ok, "extra_calls": extra, "db_match": check_database(calls),
        "unsupported_numbers": sorted(big_numbers(answer) - supported - big_numbers(question)),
    }
    if code in ANSWERS:  # bộ độc lập: chấm cả đáp án (giá trị từ answer_sql, hoặc cụm từ khi dữ liệu không có)
        spec = ANSWERS[code]
        # Giá trị là danh sách = các cách viết tương đương (vd. ["FR", "Pháp", "France"]): thấy một cách là đủ.
        missing = []
        for value in spec["values"]:
            options = value if isinstance(value, list) else [value]
            if all(missing_values(answer, [o]) for o in options):
                missing.append(options[0] if len(options) == 1 else options)
        has_ok = not spec["answer_has"] or any(s.casefold() in answer.casefold() for s in spec["answer_has"])
        result.update(answer_missing=missing, answer_ok=not missing and has_ok,
                      ok=result["tool_ok"] is not False and not missing and has_ok)
    return result


def result_line(result):
    """Một dòng tóm tắt kết quả của một câu để in ra màn hình."""
    if "failed" in result:
        return f"{result['code']}  LỖI  {result['failed']}"
    verdict = {True: "đúng", False: "SAI", None: "xem tay"}[result["tool_ok"]]
    calls = "; ".join(f"{c['tool']}({json.dumps(c['args'], ensure_ascii=False)})" for c in result["calls"])
    return (f"{result['code']}  {verdict:<7} {result['seconds']:>5}s  {calls or '(không gọi tool)'}"
            + (f"  | DB: {result['db_match']}" if result["db_match"] else "")
            + (f"  | số lạ: {result['unsupported_numbers']}" if result["unsupported_numbers"] else "")
            + (f"  | đáp án: {'ĐẠT' if result['answer_ok'] else 'THIẾU ' + str(result['answer_missing'])}"
               if "answer_ok" in result else ""))


def run_case(chat, agent_id, code, question, expect, threads):
    conversation_id, parent_id, earlier = threads.get(FOLLOW_UPS.get(code), (None, NO_PARENT, []))
    started = time.monotonic()
    conversation_id, message = chat.ask(agent_id, question, conversation_id, parent_id)
    seconds = round(time.monotonic() - started, 1)
    calls, answer = chat.parse(message)
    if not calls and not answer.strip():
        # Mô hình không chạy (vd. hết số dư API: log LibreChat báo 402): báo lỗi, không chấm là trả lời sai.
        raise RuntimeError("Câu trả lời rỗng, không gọi tool: kiểm tra API/số dư của mô hình "
                           "(docker logs dac-librechat)")
    threads[code] = (conversation_id, message["messageId"], [*earlier, *calls])
    return {"code": code, "question": question, "seconds": seconds, "conversation_id": conversation_id,
            **evaluate(question, expect, calls, answer, earlier, code), "error": bool(message.get("error")), "answer": answer}


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://127.0.0.1:3080")
    parser.add_argument("--agent-name", default="DAC Ads (test)")
    parser.add_argument("--provider", default="DeepSeek")
    parser.add_argument("--model", default="deepseek-flash")
    parser.add_argument("--set", choices=tuple(CASE_SETS), default="main",
                        help="Bộ câu: main (bộ dùng khi phát triển), holdout (bộ giữ riêng, chỉ để đo) hoặc "
                             "independent (đề và đáp án do agent viết độc lập, chỉ để đo)")
    parser.add_argument("--only", help="Chỉ chạy các mã này, cách nhau bằng dấu phẩy (ví dụ Q01,A07,A07b)")
    parser.add_argument("--output", type=Path, help="Ghi kết quả đầy đủ (kèm câu trả lời) ra file JSON")
    parser.add_argument("--repeat", type=int, default=1, help="chạy cả bộ N lần (mô hình không tất định)")
    args = parser.parse_args()
    load_env(ROOT / "librechat" / ".env.test")  # tài khoản test (nếu chưa đặt trong biến môi trường)
    email, password = os.environ.get("LIBRECHAT_TEST_EMAIL"), os.environ.get("LIBRECHAT_TEST_PASSWORD")
    if not email or not password:
        sys.exit("Cần đặt LIBRECHAT_TEST_EMAIL và LIBRECHAT_TEST_PASSWORD (tài khoản test, tự đăng ký nếu chưa có)")
    only = {c.strip() for c in args.only.split(",")} if args.only else None

    chat = LibreChat(args.url, "dac-ads", TOOLS, "dac-test-script")
    chat.login(email, password, register_as="DAC test")
    agent_id = chat.agent(args.agent_name, args.provider, args.model,
                          description="Agent test tự động, cùng cấu hình với agent DAC Ads", update_model=False)
    print(f"Agent {args.agent_name} ({args.provider}/{args.model}): {agent_id}", flush=True)

    results = []
    for run in range(1, args.repeat + 1):
        if args.repeat > 1:
            print(f"\n=== Lần {run}/{args.repeat}", flush=True)
        threads = {}
        for code, question, expect in CASE_SETS[args.set]:
            if only and code not in only:
                continue
            try:
                result = run_case(chat, agent_id, code, question, expect, threads)
            except Exception as exc:
                result = {"code": code, "question": question, "failed": f"{type(exc).__name__}: {exc}"}
            result["run"] = run
            results.append(result)
            print(result_line(result), flush=True)
            if "failed" in result:
                continue
            if args.output:  # ghi sau mỗi câu để không mất kết quả khi dừng giữa chừng
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")

    graded = [r for r in results if r.get("tool_ok") is not None]
    print(f"\nChọn đúng tool và tham số: {sum(r['tool_ok'] for r in graded)}/{len(graded)} lượt có kỳ vọng; "
          f"{sum('failed' in r for r in results)} lượt lỗi khi gọi.")
    scored = [r for r in results if "ok" in r]
    if scored:
        print(f"Đạt (tool + đáp án): {sum(r['ok'] for r in scored)}/{len(scored)} lượt; "
              f"đáp án đúng: {sum(r['answer_ok'] for r in scored)}/{len(scored)} lượt.")


if __name__ == "__main__":
    main()
