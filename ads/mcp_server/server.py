"""Ads MCP server: answers questions about the ads data from the local PostgreSQL.

    python -m ads.mcp_server            # stdio (Claude Desktop, MCP Inspector)
    python -m ads.mcp_server --http     # Streamable HTTP at /mcp (LibreChat)

This module only creates the server and registers the tools. It is read-only and never calls BigQuery.
Do not print() here: with stdio, stdout is the protocol channel.
"""

import argparse
import os

from mcp.server.mcpserver import MCPServer

from common.mcp_http import add_download_route, run_server

from . import tools
from .instructions import INSTRUCTIONS

DOCKER_HOST = "ads-mcp"     # service name in compose.yaml; LibreChat calls the server by this name

mcp = MCPServer("dac-ads", instructions=INSTRUCTIONS)
for tool in (tools.data_info, tools.ads_stats, tools.ads_export, tools.ads_lookup):
    mcp.tool()(tool)
add_download_route(mcp, tools.exports)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="MCP DAC Ads: stdio (mặc định) hoặc HTTP cho app chat.")
    parser.add_argument("--http", action="store_true", help="chạy Streamable HTTP thay vì stdio")
    parser.add_argument("--host", default=os.environ.get("MCP_HOST", "127.0.0.1"),
                        help="địa chỉ lắng nghe; trong Docker dùng 0.0.0.0 (mặc định 127.0.0.1)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("MCP_PORT", "8000")))
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    run_server(mcp, http=args.http, host=args.host, port=args.port, extra_hosts=[DOCKER_HOST])
