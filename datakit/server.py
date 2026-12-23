"""MCP server of one dataset: python -m datakit serve <dataset> [--http --host H --port P].

stdio (default) for Claude Desktop / MCP Inspector; --http (Streamable HTTP at /mcp) for LibreChat.
Do not print() here: with stdio, stdout is the protocol channel.
"""

from mcp.server.mcpserver import MCPServer

from common.mcp_http import add_download_route, run_server

from . import spec
from .instructions import build_instructions
from .tools import build_tools, exports


def create_server(dataset):
    model = spec.load_model(dataset)
    server = MCPServer(f"datakit-{dataset}", instructions=build_instructions(model))
    for name, (fn, description) in build_tools(dataset, model).items():
        server.tool(name=name, description=description)(fn)
    add_download_route(server, exports)
    return server


def serve(dataset, http=False, host="127.0.0.1", port=8000):
    run_server(create_server(dataset), http=http, host=host, port=port)
