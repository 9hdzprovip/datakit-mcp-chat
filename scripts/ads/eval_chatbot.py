"""Send the business questions (and off-topic ones) through LibreChat and record which tools the model picks.

Uses the same chat API as the web UI (POST /api/agents/chat/agents), so the model gets the same system prompt and MCP
tools as a person typing. Every question is a new conversation, except follow-ups (FOLLOW_UPS in eval_cases.py), which
continue an earlier one. After each question the script:

- compares the chosen tools and arguments with the expectation (`expect`; None = out of scope or not allowed: a person
  judges the answer);
- calls the same tool on the local PostgreSQL and compares it with what LibreChat received (`db_match`);
- looks for numbers >= 1000 in the answer that no tool returned (`unsupported_numbers`), i.e. computed or invented.

Needs a LibreChat account for tests (registered automatically if missing, which requires ALLOW_REGISTRATION=true in
librechat/.env the first time) and an agent set up like "DAC Ads" (created if missing, its tool list is kept up to
date). Costs a few model tokens. After changing ads/mcp_server/, rebuild ads-mcp and restart LibreChat before running.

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

# Independent set (--set independent): questions written by the user-questions agent from the source description only
# (it does not know the tools), answers by the eval-writer agent with SQL on the 3 base tables (without ad_facts or the
# tool code), expected calls written before the first run. Only for measuring. JSON: [{id, q, expect, values,
# answer_has, answer_sql, note}]; expect = null (tools not graded) or a list of steps, each {"tool", "args"} or a list
# of alternatives.
INDEPENDENT_FILE = Path(__file__).with_name("eval_independent.json")
ANSWERS = {}  # question code -> {"values": [...], "answer_has": [...]}
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _step(step):
    """{"tool", "args"} -> (tool, args); a list of alternatives -> list of (tool, args)."""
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
    """Normalise for comparison: upper-case strings, sorted lists."""
    if isinstance(value, str):
        return value.strip().upper()
    if isinstance(value, list):
        return sorted(_norm(v) for v in value)
    return value


def filters_match(actual, wanted):
    """The expected filters are there and no extra filter changes the meaning.

    Ignored: all 3 regions (= no filter), 01-31/10 on a day series (= the tool default), active_to equal to
    active_from (a single day).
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
        if key in ("advertiser_name", "funded_by"):  # approximate search: containing the keyword is enough
            if value.upper() not in str(got).upper():
                return False
        elif _norm(got) != _norm(value):
            return False
    return True


def args_match(actual, wanted):
    """Compare arguments with the expectation; missing arguments take the tool defaults."""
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
    """'Correct' when every expected step matches a call (for a step with alternatives, one is enough)."""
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
    """Integers >= 1000 in a text, with thousands separators like 1.234.567 / 1,234,567 / 1 234 567."""
    found = set()
    for match in NUMBER.finditer(text or ""):
        tail = text[match.end():match.end() + 2]
        if re.match(r"[.,]\d", tail):  # integer part of a decimal number like 1234,5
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
        # Answers use positive, rounded numbers (e.g. the tool returned 31506.57 -> "31.507").
        found.update({int(abs(value)), round(abs(value))})
    return found


def check_database(calls):
    """Run every tool call again on the local PostgreSQL and compare `rows` with what LibreChat received."""
    results = []
    for call in calls:
        if call["tool"] not in ("ads_stats", "ads_lookup"):  # data_info has no rows to compare
            continue
        try:
            received = json.loads(call["output"])["rows"]
            tool = getattr(ads_tools, call["tool"])
            # MCP ignores arguments the model made up; do the same when calling directly.
            known = inspect.signature(tool).parameters
            direct = tool(**{k: v for k, v in call["args"].items() if k in known})["rows"]
            results.append(json.loads(json.dumps(direct)) == received)
        except Exception:  # the tool failed (bad argument, out of scope): nothing to compare
            results.append(None)
    return results


def evaluate(question, expect, calls, answer, earlier_calls=(), code=None):
    """Grade one question. calls: [{tool, args, output}].

    earlier_calls: calls from earlier turns of the conversation (a follow-up like "tiếp" may repeat old numbers).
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
    if code in ANSWERS:  # independent set: also grade the answer (answer_sql values or answer_has)
        spec = ANSWERS[code]
        # A list value holds equivalent spellings (e.g. ["FR", "Pháp", "France"]): finding one is enough.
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
    """One-line summary of a question's result for the screen."""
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
        # The model did not run (e.g. no API credit: the LibreChat log shows 402): report an error, not a wrong answer.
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
    load_env(ROOT / "librechat" / ".env.test")  # test account (unless set in the environment)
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
            if args.output:  # written after every question so an interrupted run keeps its results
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
