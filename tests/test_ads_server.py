"""Kiểm thử phần kiểm tra tham số và dựng điều kiện phạm vi của MCP DAC Ads (không cần database)."""

import unittest
from unittest.mock import patch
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


class AggregateReadTest(unittest.TestCase):
    """Tool đọc bảng agg_*: vùng bỏ trống → 'ALL'; bảng chưa tính → báo cách sửa."""

    def capture(self, rows=({"x": 1},)):
        calls = []

        def fake_run(sql, params=()):
            calls.append((sql, list(params)))
            return list(rows)
        return calls, patch.object(s, "run", fake_run)

    def test_region_defaults_to_all(self):
        calls, fake = self.capture()
        with fake:
            s.top_advertisers(limit=5)
        self.assertIn("agg_advertiser_creatives", calls[0][0])
        self.assertEqual(calls[0][1], ["ALL", 5])

    def test_region_and_dimension_are_parameters(self):
        calls, fake = self.capture()
        with fake:
            s.creative_breakdown("topic", region="fr", limit=3)
        self.assertEqual(calls[0][1], ["FR", "topic", 3])

    def test_missing_aggregates_raise_clear_error(self):
        _, fake = self.capture(rows=())
        with fake, self.assertRaises(ToolError) as ctx:
            s.lower_bound_distribution("DE")
        self.assertIn("--refresh-aggregates", str(ctx.exception))


class AggregateSqlTest(unittest.TestCase):
    def test_every_table_is_filled_once(self):
        from crawler import aggregates as agg
        self.assertEqual(sorted(t for t, _ in agg.FILL_SQL), sorted(agg.AGG_TABLES))

    def test_dependent_tables_come_after_advertiser_counts(self):
        from crawler import aggregates as agg
        order = [t for t, _ in agg.FILL_SQL]
        for table in ("agg_advertiser_dim", "agg_overview"):
            self.assertLess(order.index("agg_advertiser_creatives"), order.index(table))

    def test_scope_uses_named_parameters(self):
        from crawler import aggregates as agg
        for name in ("%(regions)s", "%(start)s", "%(end)s"):
            self.assertIn(name, agg.SCOPED_SQL[1])
            self.assertIn(name, agg.SCOPED_SQL[2])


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
