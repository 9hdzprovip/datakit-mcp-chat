"""MCP server cho một dataset: python -m datakit serve <dataset> [--http --host H --port P].

stdio (mặc định) cho Claude Desktop / MCP Inspector; --http (Streamable HTTP tại /mcp) cho LibreChat.
Không print() ở đây: với stdio, stdout là kênh giao thức.
"""

import os

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from . import spec
from .instructions import build_instructions
from .tools import build_tools


def create_server(dataset):
    model = spec.load_model(dataset)
    server = MCPServer(f"datakit-{dataset}", instructions=build_instructions(model))
    for name, (fn, description) in build_tools(dataset, model).items():
        server.tool(name=name, description=description)(fn)
    return server


def http_security(extra_hosts=()):
    """Chống DNS rebinding: chỉ nhận Host header của máy local và tên dịch vụ trong Docker."""
    hosts = ["127.0.0.1", "localhost", "[::1]", "host.docker.internal", *extra_hosts]
    return TransportSecuritySettings(enable_dns_rebinding_protection=True,
                                     allowed_hosts=[f"{h}:*" for h in hosts],
                                     allowed_origins=[f"http://{h}:*" for h in hosts])


def serve(dataset, http=False, host="127.0.0.1", port=8000):
    server = create_server(dataset)
    if http:
        extra = [h.strip() for h in os.environ.get("MCP_ALLOWED_HOSTS", "").split(",") if h.strip()]
        server.run(transport="streamable-http", host=host, port=port, transport_security=http_security(extra))
    else:
        server.run(transport="stdio")
