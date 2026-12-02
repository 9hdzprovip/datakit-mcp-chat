"""Kiểm thử phần kiểm tra tham số và dựng SQL của MCP DAC Ads (không cần database)."""

import re
import unittest
from datetime import date
from unittest.mock import patch

from mcp.server.mcpserver.exceptions import ToolError

from mcp_server import ads_server as s
from mcp_server.ads import catalog as c, db, instructions, tools
from mcp_server.ads import params as p, queries as q


def where(**filters):
    return q.build_where(p._filters(filters))


def query(measure="creatives", group_by=None, sort="desc", limit=10, offset=0, **filters):
    return q.build_stats_query(measure, group_by, where(**filters), sort, limit, offset)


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
        # Mỗi ID đúng một dòng của mẫu số → có share_percent.
        for kwargs in ({"group_by": ["topic"]},                                   # thuộc tính creative
                       {"group_by": ["impression_group"], "region": ["DE"]},      # lọc 1 vùng
                       {"group_by": ["region", "impression_group"]},              # vùng cố định trong nhóm
                       {"measure": "advertisers", "group_by": ["advertiser_location"]},
                       {"measure": "advertisers", "group_by": ["region", "advertiser_location"]},
                       {"measure": "region_records", "group_by": ["impression_group"]}):
            self.assertTrue(query(**kwargs)[2]["share"], kwargs)
        # Một ID nằm được ở nhiều dòng → không có share_percent (vd. câu H02).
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


class ToolTest(unittest.TestCase):
    """Tool chạy với run() giả: kiểm tra lỗi tham số xảy ra trước database và cách ghép kết quả."""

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
        # Ví dụ "học sinh và CLB": A ở cả hai nhóm, tổng các dòng (4) lớn hơn số nhà quảng cáo (3).
        # Thay share_percent (2/4) bằng percent_of_ids trên 3 nhà quảng cáo khác nhau (2/3).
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
        # Câu thứ hai là câu đếm không nhóm, cùng bộ lọc.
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


class CalculateTest(unittest.TestCase):
    def test_arithmetic(self):
        result = tools.calculate({"chi_text": "1166484 - 493492", "ty_le": "43375 / 690874 * 100",
                                  "ngoac": "-(2 + 3) * 4", "thap_phan": "95.07 - 93.99"})
        self.assertEqual(result, {"results": {"chi_text": 672992, "ty_le": 6.2783, "ngoac": -20,
                                              "thap_phan": 1.08}})

    def test_rejects_anything_but_numbers_and_operators(self):
        bad = ["__import__('os')", "2 ** 1000", "abs(-1)", "x + 1", "1 // 2", "[1, 2]", "", "1 +"]
        result = tools.calculate({str(i): e for i, e in enumerate(bad)})
        self.assertEqual(result["results"], {})
        self.assertEqual(set(result["errors"]), {str(i) for i in range(len(bad))})

    def test_rejects_thousand_separators_and_division_by_zero(self):
        result = tools.calculate({"cham": "690.874 - 1", "phay": "690,874 - 1", "chia0": "1 / 0",
                                  "dung": "6.2780 * 2"})
        self.assertEqual(result["results"], {"dung": 12.556})
        self.assertIn("phân cách hàng nghìn", result["errors"]["cham"])
        self.assertIn("phân cách hàng nghìn", result["errors"]["phay"])
        self.assertEqual(result["errors"]["chia0"], "chia cho 0")

    def test_limits(self):
        for bad in ({}, {str(i): "1" for i in range(tools.MAX_EXPRESSIONS + 1)}, "1 + 1"):
            with self.assertRaises(ToolError):
                tools.calculate(bad)
        result = tools.calculate({"dai": "1+" * 150 + "1"})
        self.assertIn("dài quá", result["errors"]["dai"])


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
        self.assertEqual(db._json(Decimal("12.50")), 12.5)
        self.assertEqual(db._json(date(2026, 10, 1)), "2026-10-01")
        self.assertTrue(db._json(datetime(2026, 10, 1, 8, 0)).startswith("2026-10-01T08:00"))
        self.assertEqual(db._json("x"), "x")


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
        for tool in ("data_info", "ads_stats", "ads_lookup", "calculate"):
            self.assertIn(tool, instructions.INSTRUCTIONS)

    def test_instructions_cover_paging_and_heavy_queries(self):
        for phrase in ("has_more", "next_offset", "xem tiếp", "suggested_calls", "KHÔNG gọi lại"):
            self.assertIn(phrase, instructions.INSTRUCTIONS)


def placeholders_match(test, sql, params, msg=None):
    test.assertEqual(len(re.findall(r"%s", sql)), len(params), msg)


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
        self.assertEqual(params[-2:], [0, 1000])  # trang 481–530 nằm trong hai khối 500 đầu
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
        self.assertNotIn("union", c.AUTO_SPLIT)  # đo bằng bench_split.py: không nhanh hơn câu gộp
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
        self.assertNotIn("sum", c.AUTO_SPLIT)  # chưa bật tự động: đo không nhanh hơn
        sql, params, meta = q.build_stats_query("region_records", ["has_bounds"], where(is_grant=True),
                                                split=True)
        self.assertEqual(meta["split"], "sum")
        self.assertIn("SUM(value)::bigint", sql)
        placeholders_match(self, sql, params)
        _, _, meta = q.build_stats_query("avg_duration_days", ["topic"], where(), split=True)
        self.assertIsNone(meta["split"])  # trung bình không cộng được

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

    def test_scope_wide_splits_by_region_and_drops_region_dimension(self):
        plan = self.plan("advertisers", ["topic", "region"], ad_format=["VIDEO"])
        self.assertEqual([call["filters"]["region"] for call in plan["suggested_calls"]], [["DE"], ["FR"], ["ES"]])
        self.assertEqual(plan["suggested_calls"][0]["group_by"], ["topic"])
        self.assertEqual(plan["suggested_calls"][0]["filters"]["ad_format"], ["VIDEO"])
        self.assertIn("đúng một vùng", plan["merge_rule"])

    def test_distinct_counts_must_not_be_added(self):
        plan = self.plan("advertisers", ["duration_bucket", "impression_group"])
        self.assertEqual(len(plan["suggested_calls"]), 3)
        self.assertIn("KHÔNG cộng", plan["merge_rule"])
        self.assertIn("cộng được", self.plan("region_records", ["topic"])["merge_rule"])

    def test_two_regions_split_into_those_regions(self):
        plan = self.plan("creatives", ["topic"], region=["DE", "ES"])
        self.assertEqual([call["filters"]["region"] for call in plan["suggested_calls"]], [["DE"], ["ES"]])

    def test_one_region_two_dims_splits_dimensions_then_asks_user(self):
        plan = self.plan("advertisers", ["duration_bucket", "impression_group"], region=["DE"])
        self.assertEqual([call["group_by"] for call in plan["suggested_calls"]],
                         [["duration_bucket"], ["impression_group"]])
        plan = self.plan("advertisers", ["topic"], region=["DE"])
        self.assertEqual(plan["suggested_calls"], [])
        self.assertIn("Hỏi người dùng", plan["if_still_too_slow"])

    def test_message_forbids_same_call_and_embeds_plan(self):
        plan = self.plan("advertisers", ["topic"])
        message = q.too_slow_message(db.QueryTooSlow("Truy vấn quá 50 giây nên bị ngắt."), plan)
        self.assertIn("KHÔNG gọi lại cùng tham số", message)
        self.assertIn('"suggested_calls"', message)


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
        self.assertIn("suggested_calls", str(ctx.exception))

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
    """Chuỗi tấn công trong mọi trường mô hình gửi lên: hoặc bị từ chối, hoặc chỉ nằm trong tham số %s."""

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
            # Lần lượt: tra tên (lookup), tìm tên + liệt kê creative, tìm tên + đếm (ads_stats).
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


class FakeConnection:
    """Kết nối giả cho run(): ghi lại câu SQL, trả số phiên bản ad_facts và một dòng kết quả."""

    def __init__(self, log, fail=None):
        self.log, self.fail = log, fail

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.log.append(sql)
        if self.fail and sql.startswith("SELECT 1"):
            raise self.fail
        cursor = unittest.mock.MagicMock()
        cursor.fetchone.return_value = {"v": "2026-11-15"}
        cursor.fetchall.return_value = [{"value": 7}]
        return cursor


class RunTest(unittest.TestCase):
    def setUp(self):
        db._cache.clear()
        db._slow.clear()

    def connect(self, log, fail=None):
        return patch.multiple(db, pg_conninfo=lambda: {},
                              psycopg=unittest.mock.MagicMock(
                                  connect=lambda **kw: FakeConnection(log, fail), errors=db.psycopg.errors,
                                  OperationalError=db.psycopg.OperationalError))

    def test_cache_reuses_rows_until_facts_rebuilt(self):
        log = []
        with self.connect(log):
            self.assertEqual(db.run("SELECT 1 AS value", [], cache=True), [{"value": 7}])
            self.assertEqual(db.run("SELECT 1 AS value", [], cache=True), [{"value": 7}])
        self.assertEqual(sum(1 for sql in log if sql.startswith("SELECT 1")), 1)

    def test_timed_out_query_is_refused_without_running_again(self):
        log = []
        with self.connect(log, fail=db.psycopg.errors.QueryCanceled()):
            with self.assertRaises(db.QueryTooSlow):
                db.run("SELECT 1 AS value", [])
            with self.assertRaises(db.QueryTooSlow) as ctx:
                db.run("SELECT 1 AS value", [])
        self.assertEqual(sum(1 for sql in log if sql.startswith("SELECT 1")), 1)
        self.assertIn("không chạy lại", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
