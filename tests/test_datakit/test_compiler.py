"""datakit compiler: joins along the relationship tree, no double counting, filters, derived measures. No database."""

import unittest
from datetime import date

from datakit import spec
from datakit.compiler import (CompileError, Filter, GroupBy, Request, bucket_labels, compile_stats, filter_sql,
                              parse_request, tree_path)

MODEL = {
    "name": "shop", "title": "Shop",
    "entities": {
        "customers": {"description": "khách", "key": "id",
                      "columns": {"id": "int", "country": "text", "age": "int", "signup": "timestamp"}},
        "orders": {"description": "đơn", "key": "id",
                   "columns": {"id": "int", "customer_id": "int", "status": "text", "created_at": "timestamp"}},
        "items": {"description": "dòng hàng", "key": "id",
                  "columns": {"id": "int", "order_id": "int", "product_id": "int", "price": "float",
                              "status": "text"}},
        "products": {"description": "sản phẩm", "key": "id",
                     "columns": {"id": "int", "category": "text", "cost": "float", "launched": "date"}},
    },
    "relationships": [{"from": "orders.customer_id", "to": "customers"},
                      {"from": "items.order_id", "to": "orders"},
                      {"from": "items.product_id", "to": "products"}],
    "measures": {
        "orders": {"entity": "orders", "agg": "count", "description": "số đơn"},
        "customers": {"entity": "customers", "agg": "count", "description": "số khách"},
        "avg_age": {"entity": "customers", "agg": "avg", "column": "age", "description": "tuổi tb"},
        "revenue": {"entity": "items", "agg": "sum", "column": "price", "description": "doanh thu",
                    "where": [{"column": "status", "op": "ne", "value": "cancelled"}]},
        "cogs": {"entity": "items", "agg": "sum", "column": "products.cost", "description": "giá vốn",
                 "where": [{"column": "status", "op": "ne", "value": "cancelled"}]},
        "profit": {"entity": "items", "agg": "derived", "formula": "revenue - cogs", "description": "lãi"},
        "margin": {"entity": "items", "agg": "derived", "formula": "(revenue - cogs) / revenue * 100",
                   "description": "biên"},
        "statuses": {"entity": "orders", "agg": "count_distinct", "column": "status", "description": "số trạng thái"},
        "median_price": {"entity": "items", "agg": "percentile", "column": "price", "p": 0.5,
                         "description": "giá trung vị", "where": [{"column": "status", "op": "ne", "value": "cancelled"}]},
        "p90_age": {"entity": "customers", "agg": "percentile", "column": "age", "p": 0.9, "description": "tuổi p90"},
    },
    "dimensions": {
        "country": {"entity": "customers", "column": "country", "type": "category", "description": "nước"},
        "age_group": {"entity": "customers", "column": "age", "type": "bucket", "bins": [18, 30],
                      "description": "nhóm tuổi"},
        "order_date": {"entity": "orders", "column": "created_at", "type": "time",
                       "grains": ["day", "month", "year"], "description": "ngày đặt"},
        "status": {"entity": "orders", "column": "status", "type": "category", "description": "trạng thái"},
        "category": {"entity": "products", "column": "category", "type": "category", "description": "danh mục",
                     "searchable": True},
        "launch_date": {"entity": "products", "column": "launched", "type": "time", "grains": ["month"],
                        "description": "ngày ra mắt"},
    },
}


def model():
    return spec.parse_model(MODEL)


def scoped_model():
    """MODEL where 'customers' declares that every row has category = Jeans (made up, to test scopes)."""
    import copy
    raw = copy.deepcopy(MODEL)
    raw["measures"]["customers"]["scope"] = {"category": "Jeans"}
    return spec.parse_model(raw)


def stats(measures, group_by=(), filters=(), **kw):
    groups = [GroupBy(*g) if isinstance(g, tuple) else GroupBy(g) for g in group_by]
    return compile_stats(model(), "shop", Request(list(measures), groups, [Filter(*f) for f in filters], **kw))


class TreePathTest(unittest.TestCase):
    def test_directions(self):
        m = model()
        self.assertEqual([(e, d) for e, d, _ in tree_path(m, "items", "customers")],
                         [("orders", "up"), ("customers", "up")])
        self.assertEqual([(e, d) for e, d, _ in tree_path(m, "customers", "products")],
                         [("orders", "down"), ("items", "down"), ("products", "up")])
        self.assertEqual(tree_path(m, "orders", "orders"), [])


class FanoutTest(unittest.TestCase):
    def test_upward_only_is_plain_and_has_share(self):
        c = stats(["revenue"], ["country"])
        self.assertNotIn("SELECT DISTINCT", c.sql)
        self.assertIn('LEFT JOIN "ds_shop"."orders" "t_orders" ON "t_orders"."id" = "t_items"."order_id"', c.sql)
        self.assertIn('LEFT JOIN "ds_shop"."customers" "t_customers" ON "t_customers"."id" = "t_orders"."customer_id"',
                      c.sql)
        self.assertEqual(c.share_columns, {"revenue": "revenue_share_percent"})
        self.assertEqual(c.overlap, {"revenue": False})
        self.assertFalse(any("nhiều nhóm" in n for n in c.notes))

    def test_downward_dedupes_and_drops_share(self):
        """Orders by category: an order can have several -> DISTINCT (group, order key), no share_percent."""
        c = stats(["orders"], ["category"])
        self.assertIn("SELECT DISTINCT", c.sql)
        self.assertIn('"t_orders"."id" AS "_k0"', c.sql)
        self.assertIn('LEFT JOIN "ds_shop"."items" "t_items" ON "t_items"."order_id" = "t_orders"."id"', c.sql)
        self.assertEqual(c.share_columns, {})
        self.assertEqual(c.overlap, {"orders": True})
        self.assertTrue(any(n.startswith("orders: một đơn") for n in c.notes))

    def test_filter_on_child_counts_each_parent_once(self):
        """Customers who ever bought category X: filters on the "many" side but still counts each customer once."""
        c = stats(["customers"], filters=[("category", "eq", "Jeans")])
        self.assertIn("SELECT DISTINCT", c.sql)
        self.assertIn('"t_products"."category" = %s::text', c.sql)
        self.assertEqual(c.params, ["Jeans"])

    def test_filter_on_child_says_what_is_counted(self):
        """Filtering a parent measure by a child dimension means "parents with at least one matching child" -> a clear
        note; without grouping there is no "several groups" note.
        """
        c = stats(["customers", "avg_age"], filters=[("category", "eq", "Jeans")])
        notes = " ".join(c.notes)
        self.assertIn("category", notes)
        self.assertIn("có ít nhất một dòng hàng", notes)
        self.assertIn("customers, avg_age", notes)
        self.assertNotIn("nhiều nhóm", notes)
        # Filtering upwards (an attribute of the parent) does not change the meaning -> no note.
        self.assertEqual(stats(["revenue"], filters=[("country", "eq", "VN")]).notes, [])

    def test_scope_filter_is_dropped_for_scoped_measure_only(self):
        """A measure with scope {dimension: value}: an implied eq/in filter is not applied to it (no join to the "many"
        side) but still applies to other measures in the query; there is a note.
        """
        m = scoped_model()
        c = compile_stats(m, "shop", Request(["customers"], [], [Filter("category", "eq", "Jeans")]))
        self.assertNotIn("t_products", c.sql)
        self.assertEqual(c.params, [])
        self.assertTrue(any("trùng phạm vi" in n and "category" in n for n in c.notes))
        self.assertFalse(any("có ít nhất một" in n for n in c.notes))
        both = compile_stats(m, "shop", Request(["customers", "orders"], [], [Filter("category", "in",
                                                                                      ["Jeans", "Shoes"])]))
        self.assertEqual(both.sql.count('"t_products"."category"'), 1, "chỉ câu con của orders còn lọc")
        self.assertEqual(both.params, [["Jeans", "Shoes"]])
        off = compile_stats(m, "shop", Request(["customers"], [], [Filter("category", "eq", "Jeans")]),
                            apply_scope=False)
        self.assertIn('"t_products"."category"', off.sql)

    def test_scope_filter_kept_when_grouping_by_same_dimension(self):
        """Implied filter + grouping by that same dimension: keep the filter, or groups outside it show up as 0."""
        c = compile_stats(scoped_model(), "shop", Request(["customers"], [GroupBy("category")],
                                                          [Filter("category", "eq", "Jeans")]))
        self.assertIn('"t_products"."category" = %s', c.sql)
        self.assertFalse(any("trùng phạm vi" in n for n in c.notes))

    def test_scope_note_names_each_measure_scope(self):
        import copy
        raw = copy.deepcopy(MODEL)
        raw["measures"]["customers"]["scope"] = {"category": "Jeans"}
        raw["measures"]["avg_age"]["scope"] = {"category": "Shoes"}
        c = compile_stats(spec.parse_model(raw), "shop",
                          Request(["customers", "avg_age"], [], [Filter("category", "in", ["Jeans", "Shoes"])]))
        note = next(n for n in c.notes if "trùng phạm vi" in n)
        self.assertIn("customers (chỉ gồm 'category' = Jeans)", note)
        self.assertIn("avg_age (chỉ gồm 'category' = Shoes)", note)

    def test_reconcile_checks_scope_with_filter_really_applied(self):
        """reconcile.check_scopes: the filtered query must really run the filter (not dropped by scope); differences -> LỆCH."""
        from unittest import mock

        from datakit import reconcile
        m = scoped_model()
        for second, ok in ((10, True), (7, False)):
            with self.subTest(ok=ok):
                conn = mock.Mock()
                conn.execute.side_effect = [mock.Mock(fetchall=lambda: [(10,)]),
                                            mock.Mock(fetchall=lambda s=second: [(s,)])]
                res = reconcile.check_scopes(m, "shop", conn, progress=lambda *_: None)
                self.assertEqual([r["ok"] for r in res], [ok])
                sqls = [c.args[0] for c in conn.execute.call_args_list]
                self.assertNotIn("t_products", sqls[0])
                self.assertIn('"t_products"."category"', sqls[1])

    def test_scope_helpers(self):
        from datakit.compiler import scope_redundant
        m = scoped_model()
        self.assertTrue(scope_redundant(m, "customers", Filter("category", "eq", "Jeans")))
        self.assertTrue(scope_redundant(m, "customers", Filter("category", "in", ["Shoes", "Jeans"])))
        self.assertFalse(scope_redundant(m, "customers", Filter("category", "eq", "Shoes")))
        self.assertFalse(scope_redundant(m, "customers", Filter("category", "contains", "Jeans")))
        self.assertFalse(scope_redundant(m, "orders", Filter("category", "eq", "Jeans")))

    def test_group_on_child_says_parent_counted_in_each_group(self):
        c = stats(["orders"], ["category"])
        self.assertTrue(any("có ít nhất một dòng hàng" in n and "category" in n for n in c.notes))

    def test_single_count_distinct_dedupes_first(self):
        c = stats(["statuses"], ["country"])
        self.assertIn('SELECT DISTINCT "t_customers"."country" AS "g0", "t_orders"."status" AS "v0"', c.sql)
        self.assertIn('COUNT("v0") AS "statuses"', c.sql)
        self.assertNotIn('"_k0"', c.sql)
        c = stats(["statuses", "orders"], ["country"])     # another measure is present: keep COUNT(DISTINCT)
        self.assertIn('COUNT(DISTINCT "v0")', c.sql)

    def test_count_distinct_of_non_key_overlaps(self):
        self.assertEqual(stats(["statuses"], ["country"]).overlap, {"statuses": True})
        self.assertEqual(stats(["statuses"]).overlap, {"statuses": False})


class MeasureTest(unittest.TestCase):
    def test_measure_condition_and_params_order(self):
        c = stats(["revenue"], ["country"], [("country", "in", ["VN", "US"])], limit=5, offset=10)
        self.assertIn('("t_items"."status" IS DISTINCT FROM %s::text) AS "c0"', c.sql)
        self.assertIn('SUM("v0") FILTER (WHERE "c0") AS "revenue"', c.sql)
        self.assertEqual(c.params, ["cancelled", ["VN", "US"], 5, 10])

    def test_parent_column_joins_up(self):
        c = stats(["cogs"])
        self.assertIn('"t_products"."cost" AS "v0"', c.sql)
        self.assertIn('LEFT JOIN "ds_shop"."products"', c.sql)
        self.assertNotIn("SELECT DISTINCT", c.sql)

    def test_derived_uses_components_and_safe_division(self):
        c = stats(["profit", "margin"], ["country"])
        self.assertIn('"revenue"::numeric - "cogs"::numeric AS "profit"', c.sql)
        self.assertIn('/ NULLIF("revenue"::numeric, 0) * 100 AS "margin"', c.sql)
        self.assertEqual(c.measure_columns, ["profit", "margin"])
        self.assertEqual(c.share_columns, {})

    def test_measures_from_two_entities_are_combined(self):
        c = stats(["revenue", "orders"], [("order_date", "month")])
        self.assertIn("UNION ALL", c.sql)
        self.assertIn('MAX("revenue") AS "revenue"', c.sql)
        self.assertIn('NULL::bigint AS "orders"', c.sql)
        self.assertEqual(c.overlap, {"revenue": False, "orders": False})

    def test_three_entities_typed_nulls(self):
        """Three base entities: PostgreSQL must not infer text for the first two NULLs of a column ('UNION types text
        and bigint cannot be matched'), so each NULL carries the type of its measure.
        """
        c = stats(["revenue", "orders", "customers", "avg_age"])
        self.assertIn('NULL::double precision AS "revenue"', c.sql)
        self.assertIn('NULL::bigint AS "orders"', c.sql)
        self.assertIn('NULL::bigint AS "customers"', c.sql)
        self.assertIn('NULL::numeric AS "avg_age"', c.sql)
        self.assertNotIn("NULL AS", c.sql)

    def test_empty_groups_are_dropped(self):
        """Groups where no row satisfies the measure's condition (e.g. every row is cancelled) are not shown."""
        c = stats(["revenue", "orders"], ["country"])
        self.assertIn('FROM r WHERE "revenue" IS NOT NULL OR "orders" > 0', c.sql)
        self.assertIn('WHERE "cogs" IS NOT NULL', stats(["profit"], ["country"]).sql.replace(
            '"revenue" IS NOT NULL OR ', ""))

    def test_count_without_groups_has_no_limit(self):
        c = stats(["orders"])
        self.assertNotIn("LIMIT", c.sql)
        self.assertEqual(c.params, [])

    def test_unknown_measure(self):
        with self.assertRaises(CompileError) as ctx:
            stats(["sales"])
        self.assertIn("revenue", str(ctx.exception))


class DimensionTest(unittest.TestCase):
    def test_time_grain(self):
        c = stats(["orders"], [("order_date", "year")])
        self.assertIn("date_trunc('year', (\"t_orders\".\"created_at\" AT TIME ZONE 'UTC'))::date AS \"g0\"", c.sql)
        self.assertIn('ORDER BY "g0" ASC NULLS LAST', c.sql)
        with self.assertRaises(CompileError):
            stats(["orders"], [("order_date", "week")])
        with self.assertRaises(CompileError):
            stats(["orders"], [("country", "month")])

    def test_week_start(self):
        """Weeks start on Monday by default (date_trunc); week_start: sunday -> labelled by that Sunday."""
        import copy
        raw = copy.deepcopy(MODEL)
        raw["dimensions"]["order_date"]["grains"] = ["day", "week", "month"]
        monday = compile_stats(spec.parse_model(raw), "shop", Request(["orders"], [GroupBy("order_date", "week")]))
        self.assertIn("date_trunc('week', (\"t_orders\".\"created_at\" AT TIME ZONE 'UTC'))::date", monday.sql)
        raw["dimensions"]["order_date"]["week_start"] = "sunday"
        sunday = compile_stats(spec.parse_model(raw), "shop", Request(["orders"], [GroupBy("order_date", "week")]))
        self.assertIn("(date_trunc('week', (\"t_orders\".\"created_at\" AT TIME ZONE 'UTC') + interval '1 day') "
                      "- interval '1 day')::date", sunday.sql)
        month = compile_stats(spec.parse_model(raw), "shop", Request(["orders"], [GroupBy("order_date", "month")]))
        self.assertIn("date_trunc('month', (\"t_orders\".\"created_at\" AT TIME ZONE 'UTC'))::date", month.sql)

    def test_time_default_grain_is_month(self):
        self.assertIn("date_trunc('month'", stats(["orders"], ["order_date"]).sql)

    def test_bucket_labels_and_order(self):
        m = model()
        self.assertEqual(bucket_labels(m.dimensions["age_group"], "int"), ["< 18", "18–29", "30+"])
        self.assertEqual(bucket_labels(spec.Dimension(entity="x", column="y", type="bucket", bins=[0.5, 1],
                                                      description="d"), "float"), ["< 0.5", "0.5–<1", "1+"])
        c = stats(["customers"], ["age_group"])
        self.assertIn("WHEN \"t_customers\".\"age\" < 18 THEN '< 18'", c.sql)
        self.assertIn('"o0"', c.sql)
        self.assertIn('ORDER BY "o0" ASC NULLS LAST', c.sql)

    def test_two_dimensions_share_within_first(self):
        c = stats(["revenue"], ["country", "category"])
        self.assertIn('OVER (PARTITION BY "g0")', c.sql)
        self.assertIn('ORDER BY "g0" ASC NULLS LAST, "revenue" DESC NULLS LAST', c.sql)

    def test_group_limits(self):
        with self.assertRaises(CompileError):
            stats(["orders"], ["country", "status", "category"])
        with self.assertRaises(CompileError):
            stats(["orders"], ["country", "country"])


def part_model():
    """MODEL where order_date (timestamp) also has hour of day and day of week; launch_date (date) has day of week."""
    import copy
    raw = copy.deepcopy(MODEL)
    raw["dimensions"]["order_date"]["grains"] = ["day", "month", "hour_of_day", "day_of_week"]
    raw["dimensions"]["launch_date"]["grains"] = ["month", "day_of_week"]
    return spec.parse_model(raw)


class TimePartTest(unittest.TestCase):
    """Hour of day and day of week: group and filter by '<dimension>:hour_of_day' / '<dimension>:day_of_week'."""

    def compile(self, groups, filters=()):
        return compile_stats(part_model(), "shop", Request(["orders"], [GroupBy(*g) for g in groups], list(filters)))

    def test_hour_of_day_group(self):
        c = self.compile([("order_date", "hour_of_day")])
        self.assertIn("extract(hour from (\"t_orders\".\"created_at\" AT TIME ZONE 'UTC'))::int AS \"g0\"", c.sql)
        self.assertIn('ORDER BY "g0" ASC NULLS LAST', c.sql)

    def test_day_of_week_group_has_names_in_week_order(self):
        c = self.compile([("order_date", "day_of_week")])
        self.assertIn("WHEN 1 THEN 'Thứ Hai'", c.sql)
        self.assertIn("WHEN 7 THEN 'Chủ nhật'", c.sql)
        self.assertIn("extract(isodow from (\"t_orders\".\"created_at\" AT TIME ZONE 'UTC'))::int AS \"o0\"", c.sql)
        self.assertIn('ORDER BY "o0" ASC NULLS LAST', c.sql)

    def test_date_column_day_of_week(self):
        c = compile_stats(part_model(), "shop", Request(["orders"], [GroupBy("launch_date", "day_of_week")]))
        self.assertIn('extract(isodow from "t_products"."launched")::int', c.sql)

    def test_part_not_declared(self):
        with self.assertRaises(CompileError):
            stats(["orders"], [("order_date", "hour_of_day")])      # the base MODEL does not declare this grain

    def test_filter_weekend_and_hours(self):
        m = part_model()
        sql, params, entity = filter_sql(m, Filter("order_date", "in", [6, 7], "day_of_week"))
        self.assertEqual(sql, "extract(isodow from (\"t_orders\".\"created_at\" AT TIME ZONE 'UTC'))::int = ANY(%s::bigint[])")
        self.assertEqual((params, entity), ([[6, 7]], "orders"))
        sql, params, _ = filter_sql(m, Filter("order_date", "gte", 7, "hour_of_day"))
        self.assertEqual(sql, "extract(hour from (\"t_orders\".\"created_at\" AT TIME ZONE 'UTC'))::int >= %s::bigint")
        self.assertEqual(params, [7])

    def test_filter_day_by_name(self):
        _, params, _ = filter_sql(part_model(), Filter("order_date", "in", ["thứ bảy", "Chủ nhật"], "day_of_week"))
        self.assertEqual(params, [[6, 7]])

    def test_filter_part_bad_values(self):
        m = part_model()
        for f in (Filter("order_date", "eq", 24, "hour_of_day"), Filter("order_date", "eq", 0, "day_of_week"),
                  Filter("order_date", "eq", "8h", "hour_of_day"), Filter("order_date", "eq", "Funday", "day_of_week"),
                  Filter("order_date", "contains", "x", "day_of_week"),
                  Filter("order_date", "eq", 3, "month"), Filter("country", "eq", 3, "day_of_week")):
            with self.subTest(f=f), self.assertRaises(CompileError):
                filter_sql(m, f)

    def test_part_filter_in_request_string_form(self):
        req = parse_request({"measures": ["orders"], "group_by": ["order_date:hour_of_day"],
                             "filters": [{"dimension": "order_date:day_of_week", "op": "in", "value": [6, 7]}]})
        self.assertEqual(req.filters[0], Filter("order_date", "in", [6, 7], "day_of_week"))
        c = compile_stats(part_model(), "shop", req)
        self.assertIn("extract(isodow from", c.sql)
        self.assertIn("extract(hour from", c.sql)

    def test_part_filter_with_date_range_and_notes(self):
        c = self.compile([], [Filter("order_date", "gte", "2024-01-01"), Filter("order_date", "eq", 3, "day_of_week")])
        self.assertIn("AT TIME ZONE 'UTC'", c.sql)
        self.assertEqual(c.params[-1], 3)


class RankTest(unittest.TestCase):
    """Two dimensions: sorted by the first by default; rank='overall' = top pairs; per_group = top N per group."""

    def test_default_orders_by_first_dimension(self):
        c = stats(["orders"], ["country", "status"])
        self.assertIn('ORDER BY "g0" ASC NULLS LAST, "orders" DESC NULLS LAST', c.sql)

    def test_overall_orders_by_measure_first(self):
        c = stats(["orders"], ["country", "status"], rank="overall")
        self.assertIn('ORDER BY "orders" DESC NULLS LAST, "g0" ASC NULLS LAST, "g1" ASC NULLS LAST', c.sql)
        self.assertNotIn("_rank", c.sql)

    def test_overall_ignores_time_order(self):
        c = stats(["orders"], [("order_date", "month"), "status"], rank="overall")
        self.assertIn('ORDER BY "orders" DESC NULLS LAST', c.sql)

    def test_per_group_keeps_top_n_in_each_first_group(self):
        c = stats(["revenue"], ["country", "category"], per_group=3, limit=50)
        self.assertIn('ROW_NUMBER() OVER (PARTITION BY "g0" ORDER BY "revenue" DESC NULLS LAST, "g1" ASC NULLS LAST)', c.sql)
        self.assertIn('WHERE "_rank" <= %s', c.sql)
        self.assertIn('COUNT(*) OVER () AS "_n_groups" FROM ranked', c.sql)
        self.assertEqual(c.params[-3:], [3, 50, 0])
        self.assertIn('ORDER BY "g0" ASC NULLS LAST, "revenue" DESC NULLS LAST', c.sql)

    def test_per_group_with_derived_first_measure(self):
        c = stats(["margin", "revenue"], ["country", "category"], per_group=2)
        self.assertIn("ROW_NUMBER() OVER (PARTITION BY \"g0\" ORDER BY (", c.sql)

    def test_rank_errors(self):
        for kw in ({"rank": "best"}, {"per_group": 0}, {"per_group": 3, "rank": "overall"}):
            with self.subTest(kw=kw), self.assertRaises(CompileError):
                stats(["orders"], ["country", "status"], **kw)
        with self.assertRaises(CompileError):
            stats(["orders"], ["country"], per_group=3)

    def test_parse_request_accepts_rank(self):
        req = parse_request({"measures": ["orders"], "group_by": ["country", "status"], "rank": "overall"})
        self.assertEqual(req.rank, "overall")
        req = parse_request({"measures": ["orders"], "group_by": ["country", "status"], "per_group": 2})
        self.assertEqual(req.per_group, 2)


class FilterTest(unittest.TestCase):
    def f(self, dim, op, value=None):
        return filter_sql(model(), Filter(dim, op, value))

    def test_boolean_filter_needs_true_false(self):
        """Values other than true/false used to reach PostgreSQL, and MCP only returned an empty error."""
        import copy
        raw = copy.deepcopy(MODEL)
        raw["entities"]["customers"]["columns"]["vip"] = "bool"
        raw["dimensions"]["vip"] = {"entity": "customers", "column": "vip", "type": "boolean", "description": "vip"}
        m = spec.parse_model(raw)
        self.assertEqual(filter_sql(m, Filter("vip", "eq", True))[1], [True])
        for bad in (1, "maybe", "' OR 1=1 --"):
            with self.subTest(value=bad), self.assertRaises(CompileError) as ctx:
                filter_sql(m, Filter("vip", "eq", bad))
            self.assertIn("true hoặc false", str(ctx.exception))

    def test_time_filter_includes_whole_last_day(self):
        sql, params, entity = self.f("order_date", "lte", "2024-01-31")
        self.assertEqual(sql, "\"t_orders\".\"created_at\" < (%s::date + 1)::timestamp AT TIME ZONE 'UTC'")
        self.assertEqual(params, [date(2024, 1, 31)])
        self.assertEqual(entity, "orders")
        sql, params, _ = self.f("order_date", "eq", "2024-01-31")
        self.assertEqual(len(params), 2)

    def test_date_column_filter(self):
        sql, params, _ = self.f("launch_date", "gte", "2024-01-01")
        self.assertEqual((sql, params), ('"t_products"."launched" >= %s::date', [date(2024, 1, 1)]))

    def test_bad_date(self):
        with self.assertRaises(CompileError):
            self.f("order_date", "gte", "31/01/2024")

    def test_contains_escapes_wildcards(self):
        sql, params, _ = self.f("category", "contains", "50%_off")
        self.assertEqual(sql, '"t_products"."category" ILIKE %s')
        self.assertEqual(params, ["%50\\%\\_off%"])

    def test_bucket_filter_by_label(self):
        sql, params, _ = self.f("age_group", "in", ["18–29", "30+"])
        self.assertIn("= ANY(%s::text[])", sql)
        with self.assertRaises(CompileError) as ctx:
            self.f("age_group", "eq", "20-30")
        self.assertIn("18–29", str(ctx.exception))

    def test_op_not_allowed_for_type(self):
        with self.assertRaises(CompileError):
            self.f("country", "gte", "VN")
        with self.assertRaises(CompileError):
            self.f("order_date", "contains", "2024")

    def test_value_shape(self):
        with self.assertRaises(CompileError):
            self.f("country", "in", "VN")
        with self.assertRaises(CompileError):
            self.f("country", "eq", ["VN"])
        with self.assertRaises(CompileError):
            self.f("country", "eq", 5)

    def test_unknown_dimension(self):
        with self.assertRaises(CompileError):
            self.f("city", "eq", "Hanoi")




class PercentileTest(unittest.TestCase):
    def test_sql(self):
        c = stats(["median_price"], ["category"])
        self.assertIn('percentile_cont(0.5) WITHIN GROUP (ORDER BY "v0") FILTER (WHERE "c0") AS "median_price"', c.sql)
        self.assertEqual(c.params[0], "cancelled")

    def test_not_additive(self):
        """Percentiles do not add up across groups: no share_percent."""
        c = stats(["median_price", "revenue"], ["category"])
        self.assertNotIn("median_price", c.share_columns)
        self.assertIn("revenue", c.share_columns)

    def test_fanout_counts_each_row_once(self):
        """Filter on the "many" side: each customer still has one age (DISTINCT by key before the percentile)."""
        c = stats(["p90_age"], filters=[("category", "eq", "Jeans")])
        self.assertIn("SELECT DISTINCT", c.sql)
        self.assertIn('"t_customers"."id" AS "_k0"', c.sql)
        self.assertIn("percentile_cont(0.9)", c.sql)

    def test_per_group_ranks_by_percentile(self):
        c = stats(["median_price"], ["country", "category"], per_group=2)
        self.assertIn('ORDER BY "median_price" DESC', c.sql)

if __name__ == "__main__":
    unittest.main()


class CompositeKeyTest(unittest.TestCase):
    """Entity with a composite key (e.g. spend by (customer, week)): fan-out must use DISTINCT over all key columns."""

    def setUp(self):
        import copy
        data = copy.deepcopy(MODEL)
        data["entities"]["weekly"] = {"description": "chi tiêu tuần", "key": ["customer_id", "week"],
                                      "columns": {"customer_id": "int", "week": "date", "spend": "float"}}
        data["relationships"].append({"from": "weekly.customer_id", "to": "customers"})
        data["measures"]["spend"] = {"entity": "weekly", "agg": "sum", "column": "spend", "description": "chi"}
        data["dimensions"]["week"] = {"entity": "weekly", "column": "week", "type": "time", "grains": ["month"],
                                      "description": "tuần"}
        self.m = spec.parse_model(data)

    def run_stats(self, measures, group_by):
        return compile_stats(self.m, "shop", Request(measures, [GroupBy(g) for g in group_by], []))

    def test_upward_is_plain(self):
        c = self.run_stats(["spend"], ["country"])
        self.assertNotIn("SELECT DISTINCT", c.sql)
        self.assertEqual(c.share_columns, {"spend": "spend_share_percent"})

    def test_fanout_dedupes_on_every_key_column(self):
        """Spend by order status: (customer, week) -> customer -> many orders -> DISTINCT over both key columns."""
        c = self.run_stats(["spend"], ["status"])
        self.assertIn("SELECT DISTINCT", c.sql)
        self.assertIn('"t_weekly"."customer_id" AS "_k0"', c.sql)
        self.assertIn('"t_weekly"."week" AS "_k1"', c.sql)
        self.assertEqual(c.overlap, {"spend": True})
