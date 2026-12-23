"""Command line, instructions and registration of the ads MCP server."""

import asyncio
import unittest
from unittest.mock import patch

from ads.mcp_server import instructions
from ads.mcp_server import server as s


class TransportTest(unittest.TestCase):
    def test_stdio_is_default(self):
        self.assertFalse(s.parse_args([]).http)

    def test_http_options(self):
        args = s.parse_args(["--http", "--host", "0.0.0.0", "--port", "9000"])
        self.assertEqual((args.http, args.host, args.port), (True, "0.0.0.0", 9000))

    def test_http_accepts_docker_service_name(self):
        with patch.object(s.mcp, "run") as run:
            s.main(["--http"])
        security = run.call_args.kwargs["transport_security"]
        self.assertIn("ads-mcp:*", security.allowed_hosts)
        self.assertNotIn("*", security.allowed_hosts)

    def test_registered_tools_and_download_route(self):
        names = {tool.name for tool in asyncio.run(s.mcp.list_tools())}
        self.assertEqual(names, {"data_info", "ads_stats", "ads_export", "ads_lookup"})
        self.assertIn("/exports/{name}", [route.path for route in s.mcp._custom_starlette_routes])

    def test_instructions_name_every_tool(self):
        for tool in ("data_info", "ads_stats", "ads_export", "ads_lookup"):
            self.assertIn(tool, instructions.INSTRUCTIONS)

    def test_instructions_cover_paging_and_heavy_queries(self):
        for phrase in ("has_more", "next_offset", "xem tiếp", "parts", "tiếp", "tất cả", "KHÔNG gọi lại"):
            self.assertIn(phrase, instructions.INSTRUCTIONS)


if __name__ == "__main__":
    unittest.main()
