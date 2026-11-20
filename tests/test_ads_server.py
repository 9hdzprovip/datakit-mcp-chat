"""Kiểm thử phần kiểm tra tham số và dựng SQL của MCP DAC Ads (không cần database)."""

import re
import unittest
from datetime import date
from unittest.mock import patch

from mcp.server.mcpserver.exceptions import ToolError

from mcp_server import ads_server as s


def where(**filters):
    return s.build_where(s._filters(filters))


def query(measure="creatives", group_by=None, sort="desc", limit=10, **filters):
    return s.build_stats_query(measure, group_by, where(**filters), sort, limit)


class ValidationTest(unittest.TestCase):
    def test_region_is_normalized(self):
        self.assertEqual(s._region(" de "), "DE")
        self.assertIsNone(s._region(None))
        self.assertIsNone(s._region("  "))

    def test_region_outside_scope_is_rejected(self):
        with self.assertRaises(ToolError):
            s._region("US")

    def test_region_list_all_three_means_no_filter(self):
        self.assertEqual(s._regions(["fr", "DE"]), ["DE", "FR"])
        self.assertIsNone(s._regions(["DE", "FR", "ES"]))
        self.assertIsNone(s._regions(None))

    def test_limit_bounds(self):
        self.assertEqual(s._limit(1), 1)
        self.assertEqual(s._limit(s.MAX_LIMIT), s.MAX_LIMIT)
        for bad in (0, -1, s.MAX_LIMIT + 1, "5"):
            with self.assertRaises(ToolError):
                s._limit(bad)

    def test_day_parsing(self):
        self.assertEqual(s._day("2026-10-05", "d"), date(2026, 10, 5))
        for bad in ("2026-13-01", "05/10/2026", "", None):
            with self.assertRaises(ToolError):
                s._day(bad, "d")

    def test_unknown_filter_lists_valid_fields(self):
        with self.assertRaises(ToolError) as ctx:
            s._filters({"country": "DE"})
        self.assertIn("advertiser_name", str(ctx.exception))

    def test_like_pattern_escapes_wildcards(self):
        self.assertEqual(s._like(" 100%_x "), "%100\\%\\_x%")
        with self.assertRaises(ToolError):
            s._like("a")


class WhereTest(unittest.TestCase):
    def test_values_are_parameters_never_sql(self):
        w = where(topic=["x'); DROP TABLE creatives; --"], advertiser_location=["vn"], region=["de"])
        sql = " AND ".join(w.clauses)
        self.assertNotIn("DROP", sql)
        self.assertIn(["vn".upper()], w.params)
        self.assertIn(["DE"], w.params)

    def test_bad_enum_values_are_rejected(self):
        for bad in ({"ad_format": ["GIF"]}, {"verification_status": "maybe"}, {"region": ["IT"]},
                    {"region_set": "DE+IT"}):
            with self.assertRaises(ToolError, msg=bad):
                where(**bad)

    def test_region_set_is_canonical(self):
        w = where(region_set="fr+de")
        self.assertIn("DE+FR", w.params)

    def test_date_filters_mark_per_region_and_warn_outside_october(self):
        w = where(first_shown_from="2026-09-01", first_shown_to="2026-09-30")
        self.assertTrue(w.per_region)
        self.assertTrue(any("ngoài tháng 10" in n for n in w.notes))
        self.assertFalse(where(first_shown_from="2026-10-01", first_shown_to="2026-10-31").notes)

    def test_active_single_day_and_upper_bound_note(self):
        w = where(active_from="2026-10-15")
        self.assertIn("first_shown <= %s AND last_shown >= %s", w.clauses)
        self.assertEqual(w.params[-2:], [date(2026, 10, 15), date(2026, 10, 15)])
        self.assertTrue(any("tối đa" in n for n in w.notes))

    def test_reversed_ranges_are_rejected(self):
        for bad in ({"first_shown_from": "2026-10-31", "first_shown_to": "2026-10-01"},
                    {"active_from": "2026-10-31", "active_to": "2026-10-01"}):
            with self.assertRaises(ToolError):
                where(**bad)

    def test_name_without_match_yields_empty_filter(self):
        w = s.build_where(s.Filters(), advertiser_ids=[])
        self.assertIn("advertiser_id = ANY(%s)", w.clauses)
        self.assertEqual(w.params, [["(không có)"]])


class StatsQueryTest(unittest.TestCase):
    def test_unknown_names_are_rejected_with_choices(self):
        for kwargs in ({"measure": "revenue"}, {"group_by": ["country"]}, {"sort": "random"},
                       {"group_by": ["topic", "topic"]}, {"group_by": ["region", "topic", "ad_format"]},
                       {"group_by": ["first_shown_day", "last_shown_week"]},
                       {"measure": "advertisers", "group_by": ["advertiser"]}):
            with self.assertRaises(ToolError, msg=kwargs):
                query(**kwargs)
        with self.assertRaises(ToolError) as ctx:
            query(group_by=["country"])
        self.assertIn("advertiser_location", str(ctx.exception))

    def test_limit_is_larger_for_time_series(self):
        query(group_by=["first_shown_day"], limit=s.MAX_TIME_ROWS)
        with self.assertRaises(ToolError):
            query(group_by=["topic"], limit=s.MAX_TIME_ROWS)

    def test_per_region_creatives_count_rows(self):
        sql, _, meta = query(group_by=["ad_format"], region=["DE"])
        self.assertIn("COUNT(*) AS value", sql)
        self.assertNotIn("DISTINCT", sql)
        self.assertFalse(meta["overlap"])

    def test_scope_wide_creative_attributes_use_primary_row(self):
        sql, _, meta = query(group_by=["topic"])
        self.assertIn("is_primary", sql)
        self.assertNotIn("DISTINCT", sql)
        self.assertFalse(meta["overlap"])

    def test_scope_wide_per_region_dimension_counts_distinct(self):
        sql, _, meta = query(group_by=["impression_group"])
        self.assertIn("SELECT DISTINCT", sql)
        self.assertNotIn("is_primary", sql)
        self.assertTrue(meta["overlap"])

    def test_two_regions_count_distinct(self):
        sql, _, _ = query(region=["DE", "FR"])
        self.assertIn("SELECT DISTINCT creative_id", sql)

    def test_advertisers_by_region_overlap_but_by_location_do_not(self):
        self.assertTrue(query("advertisers", ["region"])[2]["overlap"])
        _, _, meta = query("advertisers", ["advertiser_location"])
        self.assertFalse(meta["overlap"])

    def test_no_group_by_returns_single_value(self):
        sql, params, meta = query("advertisers")
        self.assertTrue(sql.startswith("SELECT COUNT(*) AS value FROM (SELECT DISTINCT advertiser_id"))
        self.assertEqual(params, [])
        self.assertEqual(meta["dims"], [])

    def test_two_dims_rank_first_dimension_and_cap_rows(self):
        sql, params, _ = query("region_records", ["region", "has_bounds"], limit=5)
        self.assertIn("PARTITION BY g1", sql)
        self.assertEqual(params[-3:], [5, 5, s.MAX_ROWS])

    def test_placeholders_match_params(self):
        cases = [
            {"group_by": ["advertiser"], "region": ["DE"], "advertiser_location": ["VN"]},
            {"measure": "advertisers", "group_by": ["region", "topic"], "ad_format": ["VIDEO"]},
            {"group_by": ["first_shown_week"], "first_shown_from": "2026-10-01", "min_impressions": 1000},
            {"measure": "avg_duration_days", "group_by": ["ad_format"], "active_from": "2026-10-15"},
        ]
        for case in cases:
            sql, params, _ = query(**case)
            self.assertEqual(len(re.findall(r"%s", sql)), len(params), case)


class AdvertiserListQueryTest(unittest.TestCase):
    def test_creative_level_filter_counts_primary_rows(self):
        sql, params = s.build_advertiser_list_query(where(advertiser_location=["VN"]), 5)
        self.assertIn("COUNT(*) FILTER (WHERE is_primary) AS creatives_total", sql)
        self.assertIn("advertiser_location = ANY(%s)", sql)
        self.assertEqual(params, [["VN"], 5])
        self.assertEqual(sql.count("%s"), len(params))

    def test_region_or_date_filter_counts_distinct(self):
        for filters in ({"region": ["DE"]}, {"active_from": "2026-10-15"}):
            sql, _ = s.build_advertiser_list_query(where(advertiser_location=["VN"], **filters))
            self.assertIn("COUNT(DISTINCT creative_id) AS creatives_total", sql)

    def test_limit_is_checked(self):
        with self.assertRaises(ToolError):
            s.build_advertiser_list_query(where(advertiser_location=["VN"]), 0)


class ToolTest(unittest.TestCase):
    """Tool chạy với run() giả: kiểm tra lỗi tham số xảy ra trước database và cách ghép kết quả."""

    def fake(self, responses):
        calls = []

        def fake_run(sql, params=()):
            calls.append((sql, list(params)))
            return responses.pop(0) if responses else []
        return calls, patch.object(s, "run", fake_run)

    def test_bad_input_fails_before_database(self):
        calls, fake = self.fake([])
        with fake:
            for call in (lambda: s.ads_stats("password"),
                         lambda: s.ads_stats(group_by=["topic"], limit=0),
                         lambda: s.ads_stats(filters={"region": ["US"]}),
                         lambda: s.ads_lookup("advertisers"),
                         lambda: s.ads_lookup("creatives", sort="random")):
                with self.assertRaises(ToolError):
                    call()
        self.assertEqual(calls, [])

    def test_share_percent_and_total(self):
        rows = [{"g1": "TEXT", "value": 75, "group_sum": 100, "n_groups": 2},
                {"g1": "VIDEO", "value": 25, "group_sum": 100, "n_groups": 2}]
        _, fake = self.fake([rows])
        with fake:
            result = s.ads_stats(group_by=["ad_format"], filters={"region": ["FR"]})
        self.assertEqual(result["total"], 100)
        self.assertEqual([r["share_percent"] for r in result["rows"]], [75.0, 25.0])
        self.assertEqual(result["rows"][0], {"ad_format": "TEXT", "creatives": 75, "share_percent": 75.0})

    def test_day_series_defaults_to_october(self):
        calls, fake = self.fake([[{"g1": "2026-10-01", "value": 3, "group_sum": 3, "n_groups": 1}]])
        with fake:
            result = s.ads_stats(group_by=["first_shown_day"], filters={"region": ["FR"]})
        self.assertIn(date(2026, 10, 1), calls[0][1])
        self.assertIn("01–31/10/2026", result["note"])

    def test_advertiser_names_are_attached(self):
        rows = [{"g1": "AR1", "value": 9, "group_sum": 9, "n_groups": 1}]
        _, fake = self.fake([rows, [{"advertiser_id": "AR1", "advertiser_name": "Shop"}]])
        with fake:
            result = s.ads_stats(group_by=["advertiser"])
        self.assertEqual(result["rows"][0]["advertiser_name"], "Shop")

    def test_name_filter_reports_matches(self):
        matches = [{"advertiser_id": "AR1", "advertiser_name": "Zalando SE"}]
        calls, fake = self.fake([matches, [{"value": 42}]])
        with fake:
            result = s.ads_stats(filters={"advertiser_name": "zalando", "region": ["DE"]})
        self.assertEqual(result["matched_advertisers"], matches)
        self.assertEqual(result["total"], 42)
        self.assertIn(["AR1"], calls[1][1])

    def test_advertisers_without_name_or_filter_asks_for_filter(self):
        calls, fake = self.fake([])
        with fake:
            for filters in (None, {"advertiser_location": []}):
                with self.assertRaises(ToolError) as ctx:
                    s.ads_lookup("advertisers", filters=filters)
                self.assertIn("advertiser_location", str(ctx.exception))
        self.assertEqual(calls, [])

    def test_advertisers_listed_by_location(self):
        rows = [{"advertiser_id": "AR1", "advertiser_name": "Hasaki", "creatives_total": 20, "n_matches": 812}]
        calls, fake = self.fake([rows])
        with fake:
            result = s.ads_lookup("advertisers", filters={"advertiser_location": ["vn"]})
        self.assertEqual(result["n_matches"], 812)
        self.assertNotIn("n_matches", result["rows"][0])
        self.assertIn(["VN"], calls[0][1])
        self.assertNotIn("ILIKE", calls[0][0])

    def test_advertisers_by_name_unchanged(self):
        calls, fake = self.fake([[{"advertiser_id": "AR1"}]])
        with fake:
            result = s.ads_lookup("advertisers", name="zalando")
        self.assertIn("ILIKE", calls[0][0])
        self.assertNotIn("n_matches", result)

    def test_advertisers_by_name_keeps_location_filter(self):
        calls, fake = self.fake([[]])
        with fake:
            s.ads_lookup("advertisers", name="vietnam", filters={"advertiser_location": ["VN"]})
        self.assertIn("a.advertiser_location = ANY(%s)", calls[0][0])
        self.assertIn(["VN"], calls[0][1])

    def test_missing_facts_table_raises_clear_error(self):
        _, fake = self.fake([[], []])
        with fake, self.assertRaises(ToolError) as ctx:
            s.ads_stats(group_by=["topic"])
        self.assertIn("--refresh-facts", str(ctx.exception))


class FactsSqlTest(unittest.TestCase):
    def test_scope_uses_named_parameters(self):
        from crawler import facts
        for sql in (facts.REGION_SETS_SQL[1], facts.INSERT_SQL):
            for name in ("%(regions)s", "%(start)s", "%(end)s"):
                self.assertIn(name, sql)

    def test_insert_columns_match_ddl(self):
        from crawler import facts
        ddl = facts.DDL_PATH.read_text(encoding="utf-8")
        table = ddl.split("CREATE TABLE IF NOT EXISTS ad_facts (", 1)[1].split(") PARTITION BY", 1)[0]
        columns = [line.split()[0] for line in table.splitlines()
                   if line.strip() and not line.strip().startswith(("--", "PRIMARY"))]
        self.assertEqual(list(facts.FACT_COLUMNS), columns)
        self.assertIn(f"({', '.join(facts.FACT_COLUMNS)})", facts.INSERT_SQL)


class AggregateSqlTest(unittest.TestCase):
    def test_every_table_is_filled_once(self):
        from crawler import aggregates as agg
        self.assertEqual(sorted(t for t, _ in agg.FILL_SQL), sorted(agg.AGG_TABLES))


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
        self.assertFalse(s.parse_args([]).http)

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
        for tool in ("data_info", "ads_stats", "ads_lookup"):
            self.assertIn(tool, s.INSTRUCTIONS)


if __name__ == "__main__":
    unittest.main()
