"""The 4 ads tools with a fake database, including SQL injection attempts."""

import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from mcp.server.mcpserver.exceptions import ToolError

from ads.mcp_server import catalog as c
from ads.mcp_server import db, tools
from ads.mcp_server import queries as q
from tests.test_ads.helpers import placeholders_match, query, where


class ToolTest(unittest.TestCase):
    """Tools with a fake run(): argument errors come before the database, and results are assembled correctly."""

    def fake(self, responses):
        calls = []

        def fake_run(sql, params=(), cache=False):
            calls.append((sql, list(params)))
            return responses.pop(0) if responses else []
        return calls, patch.object(db, "run", fake_run)

    def test_bad_input_fails_before_database(self):
        calls, fake = self.fake([])
        with fake:
            for call in (lambda: tools.ads_stats("password"),
                         lambda: tools.ads_stats(group_by=["topic"], limit=0),
                         lambda: tools.ads_stats(filters={"region": ["US"]}),
                         lambda: tools.ads_lookup("advertisers"),
                         lambda: tools.ads_lookup("creatives", sort="random")):
                with self.assertRaises(ToolError):
                    call()
        self.assertEqual(calls, [])

    def test_share_percent_and_total(self):
        rows = [{"g1": "TEXT", "value": 75, "group_sum": 100, "n_groups": 2},
                {"g1": "VIDEO", "value": 25, "group_sum": 100, "n_groups": 2}]
        _, fake = self.fake([rows])
        with fake:
            result = tools.ads_stats(group_by=["ad_format"], filters={"region": ["FR"]})
        self.assertEqual(result["total"], 100)
        self.assertEqual([r["share_percent"] for r in result["rows"]], [75.0, 25.0])
        self.assertEqual(result["rows"][0], {"ad_format": "TEXT", "creatives": 75, "share_percent": 75.0})

    def test_no_share_percent_or_total_when_ids_overlap(self):
        # Like students and clubs: A is in both groups, so the rows add up to 4 while there are 3 advertisers.
        # share_percent (2/4) is replaced by percent_of_ids over the 3 distinct advertisers (2/3).
        rows = [{"g1": "0-999", "value": 2, "group_sum": 4, "n_groups": 2},
                {"g1": "1000-9999", "value": 2, "group_sum": 4, "n_groups": 2}]
        calls, fake = self.fake([rows, [{"value": 3}]])
        with fake:
            result = tools.ads_stats("advertisers", group_by=["impression_group"], filters={"region": ["DE"]})
        self.assertIsNone(result["total"])
        self.assertEqual(result["id_total"], 3)
        self.assertEqual(result["rows"][0], {"impression_group": "0-999", "advertisers": 2, "percent_of_ids": 66.67})
        self.assertIn("Không có share_percent", result["note"])
        self.assertIn("percent_of_ids", result["note"])
        # The second query is the ungrouped count with the same filters.
        self.assertTrue(calls[1][0].startswith("SELECT COUNT(*) AS value FROM (SELECT DISTINCT advertiser_id"))
        self.assertEqual(calls[1][1], calls[0][1][:len(calls[1][1])])

    def test_percent_of_ids_skipped_when_total_is_too_slow(self):
        rows = [{"g1": "Finance", "value": 2, "group_sum": 4, "n_groups": 1}]
        calls = []

        def fake_run(sql, params=(), cache=False):
            calls.append(sql)
            if len(calls) == 2:
                raise db.QueryTooSlow("quá giờ")
            return rows
        with patch.object(db, "run", fake_run):
            result = tools.ads_stats("advertisers", group_by=["topic"])
        self.assertNotIn("id_total", result)
        self.assertEqual(result["rows"][0], {"topic": "Finance", "advertisers": 2})

    def test_no_extra_query_when_share_is_meaningful(self):
        rows = [{"g1": "TEXT", "value": 3, "group_sum": 3, "n_groups": 1}]
        calls, fake = self.fake([rows])
        with fake:
            tools.ads_stats(group_by=["ad_format"])
        self.assertEqual(len(calls), 1)

    def test_day_series_defaults_to_october(self):
        calls, fake = self.fake([[{"g1": "2026-10-01", "value": 3, "group_sum": 3, "n_groups": 1}]])
        with fake:
            result = tools.ads_stats(group_by=["first_shown_day"], filters={"region": ["FR"]})
        self.assertIn(date(2026, 10, 1), calls[0][1])
        self.assertIn("01–31/10/2026", result["note"])

    def test_advertiser_names_are_attached(self):
        rows = [{"g1": "AR1", "value": 9, "group_sum": 9, "n_groups": 1}]
        _, fake = self.fake([rows, [{"advertiser_id": "AR1", "advertiser_name": "Shop"}]])
        with fake:
            result = tools.ads_stats(group_by=["advertiser"])
        self.assertEqual(result["rows"][0]["advertiser_name"], "Shop")

    def test_name_filter_reports_matches(self):
        matches = [{"advertiser_id": "AR1", "advertiser_name": "Zalando SE"}]
        calls, fake = self.fake([matches, [{"value": 42}]])
        with fake:
            result = tools.ads_stats(filters={"advertiser_name": "zalando", "region": ["DE"]})
        self.assertEqual(result["matched_advertisers"], matches)
        self.assertEqual(result["total"], 42)
        self.assertIn(["AR1"], calls[1][1])

    def test_advertisers_without_name_or_filter_asks_for_filter(self):
        calls, fake = self.fake([])
        with fake:
            for filters in (None, {"advertiser_location": []}):
                with self.assertRaises(ToolError) as ctx:
                    tools.ads_lookup("advertisers", filters=filters)
                self.assertIn("advertiser_location", str(ctx.exception))
        self.assertEqual(calls, [])

    def test_advertisers_listed_by_location(self):
        rows = [{"advertiser_id": "AR1", "advertiser_name": "Hasaki", "creatives_total": 20, "n_matches": 812}]
        calls, fake = self.fake([rows])
        with fake:
            result = tools.ads_lookup("advertisers", filters={"advertiser_location": ["vn"]})
        self.assertEqual(result["n_matches"], 812)
        self.assertNotIn("n_matches", result["rows"][0])
        self.assertIn(["VN"], calls[0][1])
        self.assertNotIn("ILIKE", calls[0][0])

    def test_advertisers_by_name_unchanged(self):
        calls, fake = self.fake([[{"advertiser_id": "AR1"}]])
        with fake:
            result = tools.ads_lookup("advertisers", name="zalando")
        self.assertIn("ILIKE", calls[0][0])
        self.assertNotIn("n_matches", result)

    def test_advertisers_by_name_keeps_location_filter(self):
        calls, fake = self.fake([[]])
        with fake:
            tools.ads_lookup("advertisers", name="vietnam", filters={"advertiser_location": ["VN"]})
        self.assertIn("a.advertiser_location = ANY(%s)", calls[0][0])
        self.assertIn(["VN"], calls[0][1])

    def test_missing_facts_table_raises_clear_error(self):
        _, fake = self.fake([[], []])
        with fake, self.assertRaises(ToolError) as ctx:
            tools.ads_stats(group_by=["topic"])
        self.assertIn("--refresh-facts", str(ctx.exception))


class PagedToolTest(ToolTest):
    def test_stats_page_slices_window_and_reports_total(self):
        window = [{"g1": f"AR{i}", "value": 1000 - i, "group_sum": 99999, "n_groups": 120} for i in range(1, 121)]
        calls, fake = self.fake([window, []])
        with fake:
            result = tools.ads_stats(group_by=["advertiser"], filters={"region": ["DE"]}, limit=50, offset=50)
        self.assertEqual(result["rows"][0]["advertiser"], "AR51")
        self.assertEqual(len(result["rows"]), 50)
        self.assertEqual(result["page"], {"offset": 50, "limit": 50, "returned": 50, "total": 120,
                                          "has_more": True, "next_offset": 100})
        self.assertEqual(result["n_groups"], 120)
        self.assertEqual(result["total"], 99999)

    def test_stats_last_page_has_no_more(self):
        window = [{"g1": f"T{i}", "value": 10, "group_sum": 300, "n_groups": 30} for i in range(1, 31)]
        _, fake = self.fake([window])
        with fake:
            result = tools.ads_stats(group_by=["topic"], filters={"region": ["FR"]}, limit=20, offset=20)
        self.assertEqual(len(result["rows"]), 10)
        self.assertFalse(result["page"]["has_more"])

    def test_too_slow_returns_split_plan(self):
        def slow(sql, params=(), cache=False):
            raise db.QueryTooSlow("Truy vấn quá 50 giây nên bị ngắt.")
        with patch.object(db, "run", slow), self.assertRaises(ToolError) as ctx:
            tools.ads_stats("advertisers", ["topic", "region"])
        self.assertNotIsInstance(ctx.exception, db.QueryTooSlow)
        self.assertIn('"parts"', str(ctx.exception))

    def test_known_heavy_combo_returns_plan_without_querying(self):
        calls, fake = self.fake([])
        with fake, self.assertRaises(ToolError) as ctx:
            tools.ads_stats("advertisers", ["duration_bucket", "impression_group"])
        self.assertEqual(calls, [])
        self.assertIn("82,8 giây", str(ctx.exception))
        self.assertIn("phần 1/3", str(ctx.exception))

    def test_known_heavy_combo_runs_when_filtered(self):
        rows = [{"g1": "0-6 ngày", "value": 3, "group_sum": 3, "n_groups": 1}]
        for kwargs in ({"filters": {"region": ["DE"]}}, {"filters": {"ad_format": ["VIDEO"]}}):
            calls, fake = self.fake([list(rows), [{"value": 3}]])
            with fake:
                result = tools.ads_stats("advertisers", ["duration_bucket"], **kwargs)
            self.assertTrue(calls, kwargs)
            self.assertEqual(result["rows"][0]["advertisers"], 3)

    def test_lookup_creatives_page_of_twenty(self):
        calls, fake = self.fake([[{"creative_id": f"CR{i}"} for i in range(21)]])
        with fake:
            result = tools.ads_lookup("creatives", filters={"region": ["FR"]}, limit=20, offset=40)
        self.assertEqual(len(result["rows"]), 20)
        self.assertEqual(calls[0][1][-2:], [21, 40])
        self.assertTrue(result["page"]["has_more"])
        self.assertIsNone(result["page"]["total"])
        with self.assertRaises(ToolError):
            tools.ads_lookup("creatives", limit=21)

    def test_lookup_advertiser_list_page(self):
        rows = [{"advertiser_id": "AR1", "creatives_total": 20, "n_matches": 812}]
        calls, fake = self.fake([rows])
        with fake:
            result = tools.ads_lookup("advertisers", filters={"advertiser_location": ["VN"]}, limit=10, offset=800)
        self.assertEqual(calls[0][1][-2:], [10, 800])
        self.assertEqual(result["page"]["total"], 812)
        self.assertTrue(result["page"]["has_more"])


PAYLOADS = [
    "x'); DROP TABLE creatives; --",
    "' OR '1'='1",
    "%' UNION SELECT passwd FROM pg_shadow --",
    "\\'; DELETE FROM ad_facts; --",
    "1; TRUNCATE ad_facts",
]
DANGEROUS = ("DROP", "DELETE", "TRUNCATE", "pg_shadow", "'1'='1", "--")


class InjectionTest(ToolTest):
    """Attack strings in every field the model sends: either rejected, or only present in the %s parameters."""

    def assert_safe(self, sql, params, payload):
        for token in (payload, *DANGEROUS):
            self.assertNotIn(token, sql, (payload, token))
        placeholders_match(self, sql, params, payload)

    def test_free_text_filters_only_reach_params(self):
        fields = {"funded_by": lambda v: v, "topic": lambda v: [v], "advertiser_location": lambda v: [v],
                  "creative_id": lambda v: v, "advertiser_id": lambda v: [v]}
        for payload in PAYLOADS:
            for field, wrap in fields.items():
                for split in (None, True, False):
                    sql, params, _ = q.build_stats_query("advertisers", ["topic"], where(**{field: wrap(payload)}),
                                                         split=split)
                    self.assert_safe(sql, params, payload)
                    flat = repr(params)
                    self.assertTrue(payload.strip().lower() in flat.lower() or "\\\\" in flat, (field, payload))
                sql, params = q.build_advertiser_list_query(where(**{field: wrap(payload)}))
                self.assert_safe(sql, params, payload)

    def test_choice_fields_reject_payloads(self):
        for payload in PAYLOADS:
            for filters in ({"region": [payload]}, {"region_set": payload}, {"ad_format": [payload]},
                            {"verification_status": payload}, {"first_shown_from": payload},
                            {"min_impressions": payload}, {payload: "x"}):
                with self.assertRaises(ToolError, msg=filters):
                    where(**filters)
            for kwargs in ({"measure": payload}, {"group_by": [payload]}, {"sort": payload}):
                with self.assertRaises(ToolError, msg=kwargs):
                    query(**kwargs)

    def test_tools_send_names_as_params(self):
        for payload in PAYLOADS:
            # In turn: name lookup, name search + creative list, name search + count (ads_stats).
            calls, fake = self.fake([[], [], [], [], [{"value": 0}]])
            with fake:
                tools.ads_lookup("advertisers", name=payload)
                tools.ads_lookup("creatives", filters={"advertiser_name": payload, "funded_by": payload})
                tools.ads_stats(filters={"advertiser_name": payload})
            self.assertGreaterEqual(len(calls), 3)
            for sql, params in calls:
                self.assert_safe(sql, params, payload)
            for bad in ({"what": payload}, {"what": "creatives", "sort": payload}):
                with self.assertRaises(ToolError):
                    tools.ads_lookup(**bad)


class ExportToolTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = patch.object(tools.exports, "folder", Path(self.tmp.name))
        self.dir.start()

    def tearDown(self):
        self.dir.stop()
        self.tmp.cleanup()

    def fake_export(self, lines, calls=None):
        def export_csv(sql, params, path):
            if calls is not None:
                calls.append((sql, list(params)))
            with open(path, "w", encoding="utf-8-sig", newline="") as out:
                out.write("\n".join(lines) + "\n")
            return len(lines) - 1
        return patch.object(db, "export_csv", export_csv)

    def test_returns_link_rows_and_preview(self):
        lines = ["advertiser,advertiser_name,creatives,share_percent"] + [f"AR{i},Name {i},{100 - i},1.0"
                                                                         for i in range(8)]
        with self.fake_export(lines):
            result = tools.ads_export(group_by=["advertiser"], filters={"region": ["DE"]})
        self.assertEqual(result["rows"], 8)
        self.assertEqual(len(result["preview"]), 5)
        self.assertEqual(result["preview"][0]["advertiser_name"], "Name 0")
        self.assertEqual(result["columns"][:2], ["advertiser", "advertiser_name"])
        name = result["url"].rsplit("/exports/", 1)[1]
        self.assertTrue(result["url"].startswith(tools.exports.base_url + "/exports/"))
        self.assertEqual(tools.exports.find(name), Path(self.tmp.name) / name)
        self.assertIn("24 giờ", result["note"])

    def test_bad_input_fails_before_database(self):
        calls = []
        with self.fake_export(["x"], calls):
            for bad in ({"group_by": []}, {"measure": "password", "group_by": ["topic"]},
                        {"group_by": ["topic"], "filters": {"region": ["US"]}}):
                with self.assertRaises(ToolError):
                    tools.ads_export(**bad)
        self.assertEqual(calls, [])

    def test_known_heavy_is_refused_with_split_hint(self):
        (measure, dims), _ = next(iter(c.KNOWN_HEAVY.items()))
        calls = []
        with self.fake_export(["x"], calls), self.assertRaises(ToolError) as ctx:
            tools.ads_export(measure, list(dims))
        self.assertEqual(calls, [])
        self.assertIn("region=[DE]", str(ctx.exception))

    def test_timeout_suggests_exporting_per_region(self):
        def slow(sql, params, path):
            raise db.QueryTooSlow("Truy vấn quá 50 giây nên bị ngắt.")
        with patch.object(db, "export_csv", slow), self.assertRaises(ToolError) as ctx:
            tools.ads_export(group_by=["topic"])
        self.assertIn("từng vùng", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
