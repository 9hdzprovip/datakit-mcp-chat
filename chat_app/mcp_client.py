"""Gọi MCP dac-ads qua Streamable HTTP (container ads-mcp, cổng 8000).

Mỗi thao tác mở một phiên ngắn rồi đóng: đơn giản, không phải giữ kết nối giữa các lượt rerun của
Streamlit; mở phiên chỉ mất vài chục mili giây so với truy vấn vài giây.
"""

import asyncio
import json
import time

from mcp import Client

# Truy vấn chậm nhất của tool tự ngắt sau 50 giây; chờ lâu hơn một chút để nhận đúng thông báo lỗi.
READ_TIMEOUT = 90


async def _info(url):
    async with Client(url, read_timeout_seconds=READ_TIMEOUT) as client:
        tools = await client.list_tools()
        return client.instructions or "", list(tools.tools)


def server_info(url):
    """(instructions của server, danh sách tool). Lỗi kết nối được để nguyên cho UI báo."""
    return asyncio.run(_info(url))


def openai_tools(tools):
    """Đổi định nghĩa tool MCP sang dạng `tools` của API chat kiểu OpenAI."""
    return [{"type": "function",
             "function": {"name": t.name, "description": t.description or "", "parameters": t.input_schema}}
            for t in tools]


async def _call(url, name, arguments):
    async with Client(url, read_timeout_seconds=READ_TIMEOUT) as client:
        return await client.call_tool(name, arguments)


def call_tool(url, name, arguments):
    """Gọi một tool; trả (văn bản kết quả, có phải lỗi không, số giây)."""
    started = time.monotonic()
    try:
        result = asyncio.run(_call(url, name, arguments))
        text = "\n".join(p.text for p in result.content if getattr(p, "type", "") == "text")
        is_error = bool(getattr(result, "is_error", False))
        if not text and getattr(result, "structured_content", None) is not None:
            text = json.dumps(result.structured_content, ensure_ascii=False)
    except Exception as exc:  # noqa: BLE001 - lỗi mạng/timeout trả về cho mô hình như một lỗi tool
        text, is_error = f"Không gọi được tool {name}: {type(exc).__name__}: {exc}", True
    return text, is_error, round(time.monotonic() - started, 1)
