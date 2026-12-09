"""Gọi thử MCP server qua Streamable HTTP: liệt kê tool, gọi từng lời gọi, đo thời gian, báo lỗi.

Dùng cho agent mcp-tester và skill local-deploy (kiểm sau khi build lại container). Không tốn token mô hình.

    python scripts/mcp_smoke.py --server political_ads                    # chỉ liệt kê tool + gọi lời gọi khói
    python scripts/mcp_smoke.py --server ads --call data_info '{}'
    python scripts/mcp_smoke.py --server thelook --cases cases.json --output data/mcp_smoke/thelook.json

--server: ads (8000), thelook (8001), political_ads (8002), sf_bikeshare (8003) — cổng máy trong compose.yaml; hoặc --url tùy ý.
--cases: file JSON [{"tool": ..., "args": {...}, "expect": "ok" | "error"}]; expect bỏ trống = "ok".
Mã thoát 1 nếu có lời gọi trái kỳ vọng hoặc chậm hơn --slow giây.
"""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chat_app.mcp_client import call_tool, server_info  # noqa: E402

SERVERS = {"ads": "http://127.0.0.1:8000/mcp", "thelook": "http://127.0.0.1:8001/mcp",
           "political_ads": "http://127.0.0.1:8002/mcp", "sf_bikeshare": "http://127.0.0.1:8003/mcp"}
# Lời gọi khói mặc định: tool không cần tham số, chỉ đọc mô tả dữ liệu.
SMOKE = {"data_info": {}, "describe": {}}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--server", choices=sorted(SERVERS))
    p.add_argument("--url")
    p.add_argument("--call", nargs=2, action="append", metavar=("TOOL", "JSON_ARGS"), default=[])
    p.add_argument("--cases", type=Path)
    p.add_argument("--slow", type=float, default=45, help="giây; chậm hơn thì tính là lỗi (timeout tool là 45 s)")
    p.add_argument("--output", type=Path)
    args = p.parse_args(argv)
    url = args.url or SERVERS.get(args.server)
    if not url:
        p.error("cần --server hoặc --url")

    started = time.monotonic()
    try:
        instructions, tools = server_info(url)
    except Exception as exc:  # noqa: BLE001
        print(f"KHÔNG KẾT NỐI ĐƯỢC {url}: {type(exc).__name__}: {exc}")
        return 2
    names = [t.name for t in tools]
    print(f"{url}: {len(tools)} tool {names}, hướng dẫn {len(instructions)} ký tự, "
          f"{time.monotonic() - started:.1f} s")

    cases = [{"tool": t, "args": json.loads(a)} for t, a in args.call]
    if args.cases:
        cases += json.loads(args.cases.read_text(encoding="utf-8"))
    if not cases:
        cases = [{"tool": n, "args": SMOKE[n]} for n in names if n in SMOKE]

    results, bad = [], 0
    for case in cases:
        expect = case.get("expect", "ok")
        if case["tool"] not in names:
            text, is_error, seconds = f"server không có tool '{case['tool']}'", True, 0.0
        else:
            text, is_error, seconds = call_tool(url, case["tool"], case.get("args") or {})
        ok = (is_error == (expect == "error")) and seconds <= args.slow
        bad += not ok
        tag = "ĐẠT" if ok else "TRƯỢT"
        print(f"{tag}  {case['tool']} {json.dumps(case.get('args') or {}, ensure_ascii=False)[:120]}"
              f" → {'lỗi' if is_error else 'ok'}, {seconds} s, {len(text)} ký tự")
        if not ok or is_error:
            print("    " + text[:300].replace("\n", " "))
        results.append({**case, "expect": expect, "ok": ok, "is_error": is_error, "seconds": seconds,
                        "output": text[:4000]})
    print(f"{len(results) - bad}/{len(results)} đạt")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps({"url": url, "tools": names, "instructions_chars": len(instructions),
                                           "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
