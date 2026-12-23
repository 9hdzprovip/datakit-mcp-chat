"""Transport of the MCP servers: stdio by default, HTTP only for known hosts."""

import os
import unittest
from unittest import mock

from common.mcp_http import http_security, run_server


class TransportTest(unittest.TestCase):
    def test_only_known_hosts(self):
        security = http_security(["demo.example.com"])
        self.assertTrue(security.enable_dns_rebinding_protection)
        for host in ("127.0.0.1:*", "demo.example.com:*"):
            self.assertIn(host, security.allowed_hosts)
        self.assertNotIn("*", security.allowed_hosts)

    def test_stdio_is_default(self):
        server = mock.Mock()
        run_server(server)
        server.run.assert_called_once_with(transport="stdio")

    def test_http_reads_extra_hosts_from_environment(self):
        server = mock.Mock()
        with mock.patch.dict(os.environ, {"MCP_ALLOWED_HOSTS": "a-mcp, b-mcp"}):
            run_server(server, http=True, host="0.0.0.0", port=9000, extra_hosts=["c-mcp"])
        kwargs = server.run.call_args.kwargs
        self.assertEqual((kwargs["host"], kwargs["port"]), ("0.0.0.0", 9000))
        for host in ("a-mcp:*", "b-mcp:*", "c-mcp:*"):
            self.assertIn(host, kwargs["transport_security"].allowed_hosts)


if __name__ == "__main__":
    unittest.main()
