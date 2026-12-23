"""Try an MCP server over Streamable HTTP: list its tools, make calls, measure time, report errors.

Used by the mcp-tester agent and the local-deploy skill (after rebuilding containers). Costs no model tokens.

    python -m scripts.ops.mcp_smoke --server political_ads                    # list tools and make the smoke call
    python -m scripts.ops.mcp_smoke --server ads --call data_info '{}'
    python -m scripts.ops.mcp_smoke --server thelook --cases cases.json --output data/mcp_smoke/thelook.json

--server: ads (8000), thelook (8001), political_ads (8002), sf_bikeshare (8003) = ports in compose.yaml; or --url.
--cases: JSON file [{"tool": ..., "args": {...}, "expect": "ok" | "error"}]; expect defaults to "ok".
Exits with code 1 if a call does not match its expectation or takes longer than --slow seconds.
"""

import argparse
import json
import sys
import time
from pathlib import Path

from scripts.ops.mcp_client import call_tool, server_info

SERVERS = {"ads": "http://127.0.0.1:8000/mcp", "thelook": "http://127.0.0.1:8001/mcp",
           "political_ads": "http://127.0.0.1:8002/mcp", "sf_bikeshare": "http://127.0.0.1:8003/mcp"}
# Default smoke call: tools without arguments that only describe the data.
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
