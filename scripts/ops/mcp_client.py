"""Call an MCP server over Streamable HTTP (used by scripts/ops/mcp_smoke.py).

Every operation opens and closes a short session: simple, no connection to keep. Opening one takes tens of milliseconds
while queries take seconds.
"""

import asyncio
import json
import time

from mcp import Client

# The slowest tool query stops itself after 50 seconds; wait a little longer to receive its error message.
READ_TIMEOUT = 90


async def _info(url):
    async with Client(url, read_timeout_seconds=READ_TIMEOUT) as client:
        tools = await client.list_tools()
        return client.instructions or "", list(tools.tools)


def server_info(url):
    """(server instructions, list of tools). Connection errors are left to the caller."""
    return asyncio.run(_info(url))


async def _call(url, name, arguments):
    async with Client(url, read_timeout_seconds=READ_TIMEOUT) as client:
        return await client.call_tool(name, arguments)


def call_tool(url, name, arguments):
    """Call one tool; return (result text, is it an error, seconds)."""
    started = time.monotonic()
    try:
        result = asyncio.run(_call(url, name, arguments))
        text = "\n".join(p.text for p in result.content if getattr(p, "type", "") == "text")
        is_error = bool(getattr(result, "is_error", False))
        if not text and getattr(result, "structured_content", None) is not None:
            text = json.dumps(result.structured_content, ensure_ascii=False)
    except Exception as exc:  # noqa: BLE001 - network errors and timeouts are returned like tool errors
        text, is_error = f"Không gọi được tool {name}: {type(exc).__name__}: {exc}", True
    return text, is_error, round(time.monotonic() - started, 1)
