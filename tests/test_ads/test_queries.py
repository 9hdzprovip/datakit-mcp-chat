"""Argument checks and SQL building of the ads MCP server (no database needed)."""

import re
import unittest
from datetime import date

from mcp.server.mcpserver.exceptions import ToolError

from ads.mcp_server import catalog as c
from ads.mcp_server import params as p
from ads.mcp_server import queries as q
from common.csv_export import MAX_EXPORT_ROWS
from common.readonly_db import QueryTooSlow
from tests.test_ads.helpers import export_query, placeholders_match, query, where


class ValidationTest(unittest.TestCase):
    def test_region_is_normalized(self):
        self.assertEqual(p._region(" de "), "DE")
        self.assertIsNone(p._region(None))
        self.assertIsNone(p._region("  "))

    def test_region_outside_scope_is_rejected(self):
        with self.assertRaises(ToolError):
            p._region("US")

    def test_region_list_all_three_means_no_filter(self):
        self.assertEqual(p._regions(["fr", "DE"]), ["DE", "FR"])
        self.assertIsNone(p._regions(["DE", "FR", "ES"]))
        self.assertIsNone(p._regions(None))

    def test_limit_bounds(self):
        self.assertEqual(p._limit(1), 1)
        self.assertEqual(p._limit(c.MAX_LIMIT), c.MAX_LIMIT)
        for bad in (0, -1, c.MAX_LIMIT + 1, "5"):
            with self.assertRaises(ToolError):
                p._limit(bad)

    def test_day_parsing(self):
        self.assertEqual(p._day("2026-10-05", "d"), date(2026, 10, 5))
        for bad in ("2026-13-01", "05/10/2026", "", None):
            with self.assertRaises(ToolError):
                p._day(bad, "d")

    def test_unknown_filter_lists_valid_fields(self):
        with self.assertRaises(ToolError) as ctx:
            p._filters({"country": "DE"})
        self.assertIn("advertiser_name", str(ctx.exception))

    def test_like_pattern_escapes_wildcards(self):
        self.assertEqual(p._like(" 100%_x "), "%100\\%\\_x%")
        with self.assertRaises(ToolError):
            p._like("a")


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
        w = q.build_where(c.Filters(), advertiser_ids=[])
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
        query(group_by=["first_shown_day"], limit=c.MAX_TIME_ROWS)
        with self.assertRaises(ToolError):
            query(group_by=["topic"], limit=c.MAX_TIME_ROWS)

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

    def test_share_only_when_each_id_is_in_one_row(self):
        # Each ID in exactly one row of the denominator -> share_percent.
        for kwargs in ({"group_by": ["topic"]},                                   # creative attribute
                       {"group_by": ["impression_group"], "region": ["DE"]},      # one region filtered
                       {"group_by": ["region", "impression_group"]},              # region is fixed inside the group
                       {"measure": "advertisers", "group_by": ["advertiser_location"]},
                       {"measure": "advertisers", "group_by": ["region", "advertiser_location"]},
                       {"measure": "region_records", "group_by": ["impression_group"]}):
            self.assertTrue(query(**kwargs)[2]["share"], kwargs)
        # An ID can sit in several rows -> no share_percent (e.g. question H02).
        for kwargs in ({"group_by": ["impression_group"]},
                       {"group_by": ["region"]},
                       {"group_by": ["ad_format", "region"]},
                       {"measure": "advertisers", "group_by": ["duration_bucket", "impression_group"]},
                       {"measure": "advertisers", "group_by": ["impression_group"], "region": ["DE"]},
                       {"measure": "advertisers", "group_by": ["region", "topic"]}):
            _, _, meta = query(**kwargs)
            self.assertFalse(meta["share"], kwargs)
            self.assertIn("Không có share_percent", " ".join(meta["notes"]), kwargs)

    def test_no_group_by_returns_single_value(self):
        sql, params, meta = query("advertisers")
        self.assertTrue(sql.startswith("SELECT COUNT(*) AS value FROM (SELECT DISTINCT advertiser_id"))
        self.assertEqual(params, [])
        self.assertEqual(meta["dims"], [])

    def test_two_dims_rank_first_dimension_and_cap_rows(self):
        sql, params, _ = query("region_records", ["region", "has_bounds"], limit=5)
        self.assertIn("PARTITION BY g1", sql)
        self.assertEqual(params[-3:], [5, 5, c.MAX_ROWS])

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
        sql, params = q.build_advertiser_list_query(where(advertiser_location=["VN"]), 5)
        self.assertIn("COUNT(*) FILTER (WHERE is_primary) AS creatives_total", sql)
        self.assertIn("advertiser_location = ANY(%s)", sql)
        self.assertEqual(params, [["VN"], 5, 0])
        self.assertEqual(sql.count("%s"), len(params))

    def test_region_or_date_filter_counts_distinct(self):
        for filters in ({"region": ["DE"]}, {"active_from": "2026-10-15"}):
            sql, _ = q.build_advertiser_list_query(where(advertiser_location=["VN"], **filters))
            self.assertIn("COUNT(DISTINCT creative_id) AS creatives_total", sql)

    def test_limit_is_checked(self):
        with self.assertRaises(ToolError):
            q.build_advertiser_list_query(where(advertiser_location=["VN"]), 0)


class PagingTest(unittest.TestCase):
    def test_offset_bounds(self):
        self.assertEqual(p._offset(0), 0)
        for bad in (-1, c.MAX_OFFSET + 1, "10", 1.5):
            with self.assertRaises(ToolError):
                p._offset(bad)

    def test_page_block(self):
        self.assertEqual(p._page(50, 50, 50, 120, True),
                         {"offset": 50, "limit": 50, "returned": 50, "total": 120, "has_more": True,
                          "next_offset": 100})
        self.assertIsNone(p._page(100, 50, 20, 120, False)["next_offset"])

    def test_one_dim_reads_whole_window_and_slices(self):
        sql, params, meta = query(group_by=["topic"], region=["DE"], limit=50, offset=480)
        self.assertIn("rn > %s AND rn <= %s", sql)
        self.assertEqual(params[-2:], [0, 1000])  # page 481-530 spans the first two 500-row blocks
        self.assertEqual(meta["slice"], (480, 530))
        _, params, meta = query(group_by=["topic"], region=["DE"], limit=50, offset=550)
        self.assertEqual(params[-2:], [500, 1000])
        self.assertEqual(meta["slice"], (50, 100))

    def test_pages_in_same_window_share_sql(self):
        first = query(group_by=["advertiser"], region=["DE"], limit=50)
        second = query(group_by=["advertiser"], region=["DE"], limit=50, offset=50)
        self.assertEqual(first[:2], second[:2])

    def test_two_dims_page_first_dimension(self):
        sql, params, meta = query("region_records", ["region", "has_bounds"], limit=5, offset=5)
        self.assertIn("rank1 > %s AND rank1 <= %s", sql)
        self.assertEqual(params[-4:], [5, 10, 5, c.MAX_ROWS])
        self.assertIsNone(meta["slice"])

    def test_offset_checked_before_database(self):
        with self.assertRaises(ToolError):
            query(group_by=["topic"], offset=-5)


class SplitTest(unittest.TestCase):
    def test_region_dimension_concatenates_regions(self):
        sql, params, meta = query("advertisers", ["topic", "region"], ad_format=["VIDEO"])
        self.assertEqual(meta["split"], "concat")
        for region in c.REGIONS:
            self.assertIn(f"region_code = '{region}'", sql)
        self.assertEqual(params[:3], [["VIDEO"], ["VIDEO"], ["VIDEO"]])
        placeholders_match(self, sql, params)

    def test_scope_wide_distinct_unions_regions_only_when_forced(self):
        self.assertNotIn("union", c.AUTO_SPLIT)  # measured with scripts/bench/split.py: not faster than one query
        self.assertIsNone(query("advertisers", ["duration_bucket", "impression_group"])[2]["split"])
        sql, params, meta = q.build_stats_query("advertisers", ["duration_bucket", "impression_group"], where(),
                                                split=True)
        self.assertEqual(meta["split"], "union")
        self.assertEqual(sql.count(" UNION "), 2)
        self.assertNotIn("UNION ALL", sql)
        placeholders_match(self, sql, params)
        sql, params, meta = q.build_stats_query("advertisers", [], where(), split=True)
        self.assertEqual(meta["split"], "union")
        self.assertTrue(sql.startswith("SELECT COUNT(*) AS value FROM (SELECT DISTINCT advertiser_id"))

    def test_region_filter_or_forced_off_does_not_split(self):
        self.assertIsNone(query("advertisers", ["topic"], region=["DE"])[2]["split"])
        self.assertIsNone(query("advertisers", ["topic"], region=["DE", "FR"])[2]["split"])
        sql, _, meta = q.build_stats_query("advertisers", ["topic"], where(), split=False)
        self.assertIsNone(meta["split"])
        self.assertNotIn("UNION", sql)

    def test_sum_mode_only_when_enabled(self):
        self.assertNotIn("sum", c.AUTO_SPLIT)  # not enabled by default: measured no faster
        sql, params, meta = q.build_stats_query("region_records", ["has_bounds"], where(is_grant=True),
                                                split=True)
        self.assertEqual(meta["split"], "sum")
        self.assertIn("SUM(value)::bigint", sql)
        placeholders_match(self, sql, params)
        _, _, meta = q.build_stats_query("avg_duration_days", ["topic"], where(), split=True)
        self.assertIsNone(meta["split"])  # averages do not add up

    def test_placeholders_match_for_every_split_mode(self):
        for measure, group_by in (("creatives", ["region"]), ("creatives", ["impression_group"]),
                                  ("creatives", ["topic"]), ("advertisers", []), ("region_records", []),
                                  ("avg_duration_days", ["region"])):
            sql, params, _ = q.build_stats_query(measure, group_by, where(ad_format=["IMAGE"], min_impressions=10),
                                                 split=True)
            placeholders_match(self, sql, params, (measure, group_by))


class SplitPlanTest(unittest.TestCase):
    def plan(self, measure, group_by, **filters):
        return q.split_plan(measure, group_by, p._filters(filters))

    def calls(self, plan):
        return [part["call"] for part in plan["parts"]]

    def test_scope_wide_splits_by_region_and_drops_region_dimension(self):
        plan = self.plan("advertisers", ["topic", "region"], ad_format=["VIDEO"])
        self.assertEqual([call["filters"]["region"] for call in self.calls(plan)], [["DE"], ["FR"], ["ES"]])
        self.assertEqual([part["part"] for part in plan["parts"]], ["Đức (DE)", "Pháp (FR)", "Tây Ban Nha (ES)"])
        self.assertEqual(self.calls(plan)[0]["group_by"], ["topic"])
        self.assertEqual(self.calls(plan)[0]["filters"]["ad_format"], ["VIDEO"])
        self.assertIn("đúng một vùng", plan["merge_rule"])

    def test_distinct_counts_must_not_be_added(self):
        plan = self.plan("advertisers", ["duration_bucket", "impression_group"])
        self.assertEqual(len(plan["parts"]), 3)
        self.assertIn("KHÔNG cộng", plan["merge_rule"])
        self.assertIn("cộng được", self.plan("region_records", ["topic"])["merge_rule"])

    def test_two_regions_split_into_those_regions(self):
        plan = self.plan("creatives", ["topic"], region=["DE", "ES"])
        self.assertEqual([call["filters"]["region"] for call in self.calls(plan)], [["DE"], ["ES"]])

    def test_one_region_two_dims_splits_dimensions_then_asks_user(self):
        plan = self.plan("advertisers", ["duration_bucket", "impression_group"], region=["DE"])
        self.assertEqual([call["group_by"] for call in self.calls(plan)], [["duration_bucket"], ["impression_group"]])
        self.assertTrue(plan["parts"][0]["part"].startswith("Bảng theo"))
        plan = self.plan("advertisers", ["topic"], region=["DE"])
        self.assertEqual(plan["parts"], [])
        self.assertIn("Hỏi người dùng", plan["if_still_too_slow"])

    def test_message_answers_first_part_and_offers_the_rest(self):
        plan = self.plan("advertisers", ["topic"])
        message = q.too_slow_message(QueryTooSlow("Truy vấn quá 50 giây nên bị ngắt."), plan)
        for phrase in ("KHÔNG gọi lại cùng tham số", "parts[0].call", "phần 1/3", '"tiếp"', '"tất cả"', '"parts"'):
            self.assertIn(phrase, message)
        message = q.too_slow_message("quá giờ", self.plan("advertisers", ["topic"], region=["DE"]))
        self.assertIn("if_still_too_slow", message)
        self.assertNotIn("phần 1/", message)


class ExportQueryTest(unittest.TestCase):
    def test_needs_group_by(self):
        with self.assertRaises(ToolError):
            export_query(group_by=[])

    def test_all_groups_not_one_page(self):
        sql, params, _ = export_query(group_by=["advertiser"], region=["DE"])
        self.assertNotIn("rn >", sql)
        self.assertIn("LIMIT %s", sql)
        self.assertEqual(params[-1], MAX_EXPORT_ROWS)
        placeholders_match(self, sql, params)

    def test_named_columns_with_advertiser_name(self):
        sql, _, _ = export_query(group_by=["advertiser"], region=["DE"])
        for part in ('AS "advertiser"', 'AS "advertiser_name"', 'AS "creatives"', 'AS "share_percent"',
                     "LEFT JOIN advertisers a ON a.advertiser_id = t.g1"):
            self.assertIn(part, sql)

    def test_same_order_as_stats(self):
        sql, _, _ = export_query(group_by=["advertiser"], sort="asc", region=["DE"])
        self.assertIn("ORDER BY t.value ASC, t.g1", sql)
        sql, _, _ = export_query(group_by=["topic", "ad_format"], region=["DE"])
        self.assertIn("ORDER BY t.group_sum DESC, t.g1, t.value DESC, t.g2", sql)
        self.assertIn("PARTITION BY g1", sql)

    def test_fixed_order_dimension_passes_order_as_param(self):
        sql, params, _ = export_query(group_by=["impression_group"], region=["DE"])
        self.assertIn("array_position(%s::text[], t.g1::text)", sql)
        self.assertIn(list(c.DIMENSIONS["impression_group"].order), params)
        placeholders_match(self, sql, params)

    def test_no_share_percent_when_ids_overlap(self):
        sql, _, meta = export_query(measure="advertisers", group_by=["topic"])
        self.assertFalse(meta["share"])
        self.assertNotIn("share_percent", sql)

    def test_auto_split_still_applies(self):
        sql, params, meta = export_query(group_by=["advertiser", "region"])
        self.assertEqual(meta["split"], "concat")
        placeholders_match(self, sql, params)


if __name__ == "__main__":
    unittest.main()
