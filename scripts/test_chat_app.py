"""Thử tự động app chat Streamlit (chat_app/) bằng bộ câu hỏi của test_librechat.py.

Gọi đúng phần lõi app dùng khi người dùng gõ câu hỏi: lấy instructions và danh sách tool từ MCP
dac-ads (chat_app/mcp_client.py), rồi chạy vòng lặp tool calling chat_app/llm.run_turn. Không cần
mở trình duyệt hay LibreChat. Chấm giống test_librechat.py: đúng tool và tham số (`tool_ok`), kết quả
tool khớp PostgreSQL local (`db_match`), số trong câu trả lời không có trong kết quả tool
(`unsupported_numbers`).

Câu hỏi tiếp (A07b "Còn ở Pháp thì sao?") gửi cùng lịch sử của câu trước. --follow-up-model cho câu
hỏi tiếp chạy bằng model khác, để thử đổi model giữa chừng mà vẫn giữ ngữ cảnh.

Cần MCP dac-ads đang chạy (container ads-mcp, hoặc `python mcp_server/ads_server.py --http`) và key
của model trong .env hoặc librechat/.env. Tốn token của nhà cung cấp mô hình.

  python scripts/test_chat_app.py --output data/chat_app_test/results.json [--save-chats]
  python scripts/test_chat_app.py --model deepseek-v4-pro --only Q01,A07,A07b
  python scripts/test_chat_app.py --only A07,A07b --follow-up-model "Nemotron 3 Ultra"
"""

import argparse
import json
import logging
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import test_librechat as lc  # noqa: E402

from chat_app import config, history, llm, mcp_client  # noqa: E402


def find_model(name):
    """Tìm model trong chat_app.config.MODELS theo tên model hoặc nhãn hiển thị."""
    for model in config.MODELS:
        if name.lower() in (model["model"].lower(), model["label"].lower()):
            return model
    names = ", ".join(f"{m['model']} ({m['label']})" for m in config.MODELS)
    raise SystemExit(f"Không có model '{name}'. Chọn một trong: {names}")


def run_case(server, model, code, question, expect, threads, project_id=None):
    """Hỏi một câu như app: lịch sử của câu trước (nếu là câu hỏi tiếp) + câu mới.

    project_id: lưu cuộc chat vào data/chats trong dự án này để mở xem trên app (câu hỏi tiếp nối vào
    cùng cuộc chat với câu trước).
    """
    instructions, tools, url = server
    parent = threads.get(lc.FOLLOW_UPS.get(code), {})
    messages = [*parent.get("messages", []), {"role": "user", "content": question}]
    started = time.monotonic()
    new_messages, answer, records = llm.run_turn(
        model, instructions, messages, tools, lambda name, args: mcp_client.call_tool(url, name, args))
    seconds = round(time.monotonic() - started, 1)
    turns = [*parent.get("turns", []), {"role": "user", "text": question},
             {"role": "assistant", "text": answer or "_(mô hình không trả lời)_", "model": model["label"],
              "tools": records, "seconds": seconds}]
    threads[code] = {"messages": messages + new_messages, "turns": turns,
                     "chat_id": parent.get("chat_id") or history.new_id()}
    if project_id:
        history.save(threads[code]["chat_id"], turns, threads[code]["messages"], project_id)
    calls = [{"tool": r["name"], "args": r["args"] if isinstance(r["args"], dict) else {},
              "output": r["result"]} for r in records]
    return {"code": code, "question": question, "model": model["model"], "seconds": seconds,
            **lc.evaluate(question, expect, calls, answer),
            "tool_errors": sum(r["error"] for r in records),
            "tool_seconds": round(sum(r["seconds"] or 0 for r in records), 1), "answer": answer}


def summary(results):
    done = [r for r in results if "failed" not in r]
    graded = [r for r in done if r["tool_ok"] is not None]
    db = [x for r in done for x in r["db_match"] if x is not None]
    seconds = [r["seconds"] for r in done]
    tool_seconds = [r["tool_seconds"] for r in done]
    lines = [
        f"Chọn đúng tool và tham số: {sum(r['tool_ok'] for r in graded)}/{len(graded)} câu có kỳ vọng",
        f"Kết quả tool khớp database: {sum(db)}/{len(db)} lần gọi",
        f"Câu có số lạ (cần xem tay): {sum(bool(r['unsupported_numbers']) for r in done)}",
        f"Lỗi khi gọi model: {len(results) - len(done)}",
    ]
    if seconds:
        lines.append(f"Thời gian mỗi câu: {min(seconds)}–{max(seconds)} s, trung vị "
                     f"{statistics.median(seconds):.1f} s (trong đó chạy tool: trung vị "
                     f"{statistics.median(tool_seconds):.1f} s)")
    return "\n".join(lines)


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    for name in ("httpx", "httpx2"):  # bỏ dòng "HTTP Request: ..." mỗi lần gọi (mcp SDK 2.x dùng httpx2)
        logging.getLogger(name).setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default="deepseek-flash", help="tên model hoặc nhãn trong chat_app/config.py")
    parser.add_argument("--follow-up-model", help="model cho câu hỏi tiếp (thử đổi model giữa chừng)")
    parser.add_argument("--mcp-url", default=config.MCP_URL)
    parser.add_argument("--only", help="Chỉ chạy các mã này, cách nhau bằng dấu phẩy (ví dụ Q01,A07,A07b)")
    parser.add_argument("--output", type=Path, help="Ghi kết quả đầy đủ (kèm câu trả lời) ra file JSON")
    parser.add_argument("--save-chats", action="store_true",
                        help="Lưu từng câu thành cuộc chat trong dự án 'Test tự động ...' để mở xem trên app")
    args = parser.parse_args()
    model = find_model(args.model)
    follow_up_model = find_model(args.follow_up_model) if args.follow_up_model else model
    only = {c.strip() for c in args.only.split(",")} if args.only else None

    try:
        instructions, mcp_tools = mcp_client.server_info(args.mcp_url)
    except Exception as exc:  # noqa: BLE001
        sys.exit(f"Không kết nối được MCP {args.mcp_url}: {exc}. Bật container ads-mcp hoặc chạy "
                 "python mcp_server/ads_server.py --http")
    server = (instructions, mcp_client.openai_tools(mcp_tools), args.mcp_url)
    print(f"MCP {args.mcp_url}: {', '.join(t.name for t in mcp_tools)}; model {model['label']}"
          + (f", câu hỏi tiếp bằng {follow_up_model['label']}" if follow_up_model is not model else ""), flush=True)

    project_id = None
    if args.save_chats:
        project_id = history.save_project(f"Test tự động {datetime.now():%d/%m %H:%M} ({model['label']})")
        print(f"Lưu cuộc chat vào dự án {project_id} (mở app, xem ở thanh bên)", flush=True)

    results, threads = [], {}
    for code, question, expect in lc.CASES:
        if only and code not in only:
            continue
        use = follow_up_model if code in lc.FOLLOW_UPS else model
        try:
            result = run_case(server, use, code, question, expect, threads, project_id)
        except llm.ChatError as exc:
            result = {"code": code, "question": question, "model": use["model"], "failed": str(exc)}
        results.append(result)
        print(lc.result_line(result), flush=True)
        if args.output:  # ghi sau mỗi câu để không mất kết quả khi dừng giữa chừng
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")

    print("\n" + summary(results))


if __name__ == "__main__":
    main()
