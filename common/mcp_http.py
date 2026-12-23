"""HTTP side of the MCP servers: allowed hosts, CSV download route, choice of transport.

Do not print() here: with stdio, stdout is the protocol channel.
"""

import os

from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import FileResponse, PlainTextResponse

LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]", "host.docker.internal")


def add_download_route(server, store):
    """Serve the files of an ExportStore through GET /exports/<name>."""

    @server.custom_route("/exports/{name}", methods=["GET"])
    async def download_export(request):
        path = store.find(request.path_params["name"])
        if path is None:
            return PlainTextResponse("Không tìm thấy file (link hết hạn sau 24 giờ). Hỏi lại chatbot để xuất file mới.",
                                     status_code=404)
        return FileResponse(path, media_type="text/csv; charset=utf-8", filename=path.name)


def http_security(extra_hosts=()):
    """Protect against DNS rebinding: accept only local Host headers and the given Docker service names."""
    hosts = [*LOCAL_HOSTS, *extra_hosts]
    return TransportSecuritySettings(enable_dns_rebinding_protection=True,
                                     allowed_hosts=[f"{h}:*" for h in hosts],
                                     allowed_origins=[f"http://{h}:*" for h in hosts])


def run_server(server, http=False, host="127.0.0.1", port=8000, extra_hosts=()):
    """Run over stdio, or over Streamable HTTP at /mcp. MCP_ALLOWED_HOSTS (comma separated) adds more hosts."""
    if not http:
        server.run(transport="stdio")
        return
    from_env = [h.strip() for h in os.environ.get("MCP_ALLOWED_HOSTS", "").split(",") if h.strip()]
    server.run(transport="streamable-http", host=host, port=port,
               transport_security=http_security([*extra_hosts, *from_env]))
