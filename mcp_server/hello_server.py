"""MCP Hello: server thử nghiệm với 3 tool đơn giản, chạy qua stdio."""

from datetime import datetime, timezone

from mcp.server.mcpserver import MCPServer

mcp = MCPServer("dac-hello")


@mcp.tool()
def echo(text: str) -> str:
    """Trả lại đúng chuỗi người dùng gửi. Dùng để kiểm tra kết nối với server."""
    return text


@mcp.tool()
def add(a: float, b: float) -> float:
    """Cộng hai số a và b rồi trả về tổng."""
    return a + b


@mcp.tool()
def current_time() -> str:
    """Trả về thời gian hiện tại theo UTC, định dạng ISO 8601."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


if __name__ == "__main__":
    mcp.run(transport="stdio")
