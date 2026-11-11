"""Kiểm thử phần kiểm tra tham số và dựng điều kiện phạm vi của MCP DAC Ads (không cần database)."""

import unittest
from datetime import date

from mcp.server.mcpserver.exceptions import ToolError

from mcp_server import ads_server as s


class ValidationTest(unittest.TestCase):
    def test_region_is_normalized(self):
        self.assertEqual(s._region(" de "), "DE")
        self.assertIsNone(s._region(None))
        self.assertIsNone(s._region("  "))

    def test_region_outside_scope_is_rejected(self):
        with self.assertRaises(ToolError):
            s._region("US")

    def test_limit_bounds(self):
        self.assertEqual(s._limit(1), 1)
        self.assertEqual(s._limit(s.MAX_LIMIT), s.MAX_LIMIT)
        for bad in (0, -1, s.MAX_LIMIT + 1):
            with self.assertRaises(ToolError):
                s._limit(bad)

    def test_day_parsing(self):
        self.assertEqual(s._day("2026-10-05", "d"), date(2026, 10, 5))
        for bad in ("2026-13-01", "05/10/2026", "", None):
            with self.assertRaises(ToolError):
                s._day(bad, "d")

    def test_choice(self):
        self.assertEqual(s._choice("topic", ("topic", "ad_format"), "by"), "topic")
        with self.assertRaises(ToolError):
            s._choice("1; DROP TABLE creatives", ("topic", "ad_format"), "by")

    def test_tools_reject_bad_input_before_touching_database(self):
        # Các lời gọi này phải lỗi ở bước kiểm tra tham số, không cần kết nối database.
        with self.assertRaises(ToolError):
            s.daily_creatives("DE", start_date="2026-10-31", end_date="2026-10-01")
        with self.assertRaises(ToolError):
            s.daily_creatives("")
        with self.assertRaises(ToolError):
            s.lower_bound_distribution("")
        with self.assertRaises(ToolError):
            s.creative_breakdown("password")


class ScopeConditionTest(unittest.TestCase):
    def test_all_regions_by_default(self):
        sql, params = s.in_scope(None)
        self.assertEqual(params, [["DE", "FR", "ES"], date(2026, 10, 31), date(2026, 10, 1)])
        self.assertEqual(sql.count("%s"), len(params))

    def test_single_region(self):
        _, params = s.in_scope("FR")
        self.assertEqual(params[0], ["FR"])


class JsonTest(unittest.TestCase):
    def test_non_json_types_are_converted(self):
        from decimal import Decimal
        from datetime import datetime
        self.assertEqual(s._json(Decimal("12.50")), 12.5)
        self.assertEqual(s._json(date(2026, 10, 1)), "2026-10-01")
        self.assertTrue(s._json(datetime(2026, 10, 1, 8, 0)).startswith("2026-10-01T08:00"))
        self.assertEqual(s._json("x"), "x")


class TransportTest(unittest.TestCase):
    def test_stdio_is_default(self):
        args = s.parse_args([])
        self.assertFalse(args.http)

    def test_http_options(self):
        args = s.parse_args(["--http", "--host", "0.0.0.0", "--port", "9000"])
        self.assertEqual((args.http, args.host, args.port), (True, "0.0.0.0", 9000))

    def test_http_only_accepts_known_hosts(self):
        security = s.http_security(["demo.example.com"])
        self.assertTrue(security.enable_dns_rebinding_protection)
        for host in ("127.0.0.1:*", "ads-mcp:*", "demo.example.com:*"):
            self.assertIn(host, security.allowed_hosts)
        self.assertNotIn("*", security.allowed_hosts)

    def test_instructions_name_every_tool(self):
        for tool in ("data_status", "scope_overview", "top_advertisers", "advertiser_breakdown",
                     "creative_breakdown", "daily_creatives", "lower_bound_distribution"):
            self.assertIn(tool, s.INSTRUCTIONS)


if __name__ == "__main__":
    unittest.main()
