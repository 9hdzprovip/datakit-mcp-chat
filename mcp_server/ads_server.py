"""MCP DAC Ads: trả lời câu hỏi về dữ liệu quảng cáo từ PostgreSQL local.

Chạy qua stdio (Claude Desktop, MCP Inspector) hoặc `--http` (Streamable HTTP tại /mcp, cho LibreChat).

4 tool, chia theo kiểu kết quả:
- data_info: tình trạng dữ liệu và danh mục những gì hỏi được.
- ads_stats: đếm/phân bố/xếp hạng/chuỗi theo thời gian, ghép từ thước đo × chiều nhóm × bộ lọc.
- ads_export: như ads_stats nhưng xuất toàn bộ kết quả ra CSV, trả link tải (GET /exports/<tên> trên cùng cổng).
- ads_lookup: tra cứu chi tiết (nhà quảng cáo theo tên, danh sách creative kèm link).

File này chỉ tạo server và đăng ký tool; phần lõi nằm trong package mcp_server/ads (xem ads/__init__.py).
Chỉ đọc: kết nối đặt `default_transaction_read_only` và `statement_timeout`. Không gọi BigQuery.
Không dùng print() trong file này: stdout là kênh giao thức của stdio.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402
from starlette.responses import FileResponse, PlainTextResponse  # noqa: E402

from mcp_server.ads import tools  # noqa: E402
from mcp_server.ads.instructions import INSTRUCTIONS  # noqa: E402

mcp = MCPServer("dac-ads", instructions=INSTRUCTIONS)

# Đăng ký tool; giữ tên ở module này để script gọi thẳng (vd. ads_server.ads_stats(...)).
data_info = mcp.tool()(tools.data_info)
ads_stats = mcp.tool()(tools.ads_stats)
ads_export = mcp.tool()(tools.ads_export)
ads_lookup = mcp.tool()(tools.ads_lookup)


@mcp.custom_route("/exports/{name}", methods=["GET"])
async def download_export(request):
    """Tải file CSV do ads_export tạo. Chỉ nhận đúng mẫu tên file của ads_export trong thư mục xuất."""
    path = tools.export_path(request.path_params["name"])
    if path is None:
        return PlainTextResponse("Không tìm thấy file (link hết hạn sau 24 giờ). Hỏi lại chatbot để xuất file mới.",
                                 status_code=404)
    return FileResponse(path, media_type="text/csv; charset=utf-8", filename=path.name)


def parse_args(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description="MCP DAC Ads: stdio (mặc định) hoặc HTTP cho app chat.")
    parser.add_argument("--http", action="store_true", help="chạy Streamable HTTP thay vì stdio")
    parser.add_argument("--host", default=os.environ.get("MCP_HOST", "127.0.0.1"),
                        help="địa chỉ lắng nghe; trong Docker dùng 0.0.0.0 (mặc định 127.0.0.1)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("MCP_PORT", "8000")))
    return parser.parse_args(argv)


def http_security(extra_hosts=()):
    """Chống DNS rebinding: chỉ nhận Host header của máy local và tên dịch vụ trong Docker."""
    hosts = ["127.0.0.1", "localhost", "[::1]", "host.docker.internal", "ads-mcp", *extra_hosts]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[f"{h}:*" for h in hosts],
        allowed_origins=[f"http://{h}:*" for h in hosts],
    )


if __name__ == "__main__":
    args = parse_args()
    if args.http:
        extra = [h.strip() for h in os.environ.get("MCP_ALLOWED_HOSTS", "").split(",") if h.strip()]
        mcp.run(transport="streamable-http", host=args.host, port=args.port,
                transport_security=http_security(extra))
    else:
        mcp.run(transport="stdio")
