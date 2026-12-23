"""Reading and validating datakit dataset descriptions (needs neither a database nor BigQuery)."""

import re
import tempfile
import unittest
from pathlib import Path

from datakit import spec

from common.settings import ROOT



def minimal():
    """Smallest valid description: orders -> customers."""
    return {
        "name": "shop",
        "title": "Shop",
        "entities": {
            "customers": {"description": "khách", "key": "id",
                          "columns": {"id": "int", "country": "text", "age": "int"}},
            "orders": {"description": "đơn", "key": "id",
                       "columns": {"id": "int", "customer_id": "int", "amount": "float", "status": "text",
                                   "created_at": "timestamp", "paid": "bool"}},
        },
        "relationships": [{"from": "orders.customer_id", "to": "customers"}],
        "measures": {
            "order_count": {"entity": "orders", "agg": "count", "description": "số đơn"},
            "revenue": {"entity": "orders", "agg": "sum", "column": "amount", "description": "doanh thu",
                        "format": "money", "where": [{"column": "status", "op": "ne", "value": "cancelled"}]},
        },
        "dimensions": {
            "country": {"entity": "customers", "column": "country", "type": "category", "description": "nước"},
            "age_group": {"entity": "customers", "column": "age", "type": "bucket", "bins": [18, 30],
                          "description": "nhóm tuổi"},
            "order_date": {"entity": "orders", "column": "created_at", "type": "time",
                           "grains": ["day", "month"], "description": "ngày đặt"},
            "paid": {"entity": "orders", "column": "paid", "type": "boolean", "description": "đã trả tiền"},
        },
        "default_time": "order_date",
    }


class MinimalModelTest(unittest.TestCase):
    def test_minimal_is_valid(self):
        m = spec.parse_model(minimal())
        self.assertEqual(m.relationships[0].from_entity, "orders")
        self.assertEqual(m.relationships[0].from_column, "customer_id")
        self.assertEqual(m.dimensions["age_group"].bins, [18.0, 30.0])
        self.assertEqual(m.entities["orders"].key_columns, ["id"])

    def test_composite_key(self):
        data = minimal()
        data["entities"]["orders"]["key"] = ["customer_id", "created_at"]
        self.assertEqual(spec.parse_model(data).entities["orders"].key_columns, ["customer_id", "created_at"])


class InvalidModelTest(unittest.TestCase):
    """Every kind of mistake must be caught with a message pointing at the right place."""

    def assert_error(self, mutate, expected):
        data = minimal()
        mutate(data)
        with self.assertRaises(spec.SpecError) as ctx:
            spec.parse_model(data)
        joined = "\n".join(ctx.exception.errors)
        self.assertIn(expected, joined)

    def test_week_start_needs_week_grain(self):
        self.assert_error(lambda d: d["dimensions"]["order_date"].update(week_start="sunday"),
                          "week_start chỉ dùng cho chiều time có grain week")
        self.assert_error(lambda d: d["dimensions"]["order_date"].update(week_start="friday"), "week_start")

    def test_scope(self):
        data = minimal()
        data["measures"]["revenue"]["scope"] = {"country": "VN", "paid": True}
        self.assertEqual(spec.parse_model(data).measures["revenue"].scope, {"country": "VN", "paid": True})
        self.assert_error(lambda d: d["measures"]["revenue"].update(scope={"region": "VN"}),
                          "scope: không có chiều 'region'")
        self.assert_error(lambda d: d["measures"]["revenue"].update(scope={"order_date": "2024-01-01"}),
                          "scope: chiều 'order_date' là time")
        self.assert_error(lambda d: d["measures"]["revenue"].update(scope={"country": 5}),
                          "scope: giá trị của 'country' phải là chữ")
        self.assert_error(lambda d: d["measures"]["revenue"].update(scope={"paid": "yes"}),
                          "scope: giá trị của 'paid' phải là true/false")

    def test_scope_not_on_derived(self):
        def mutate(d):
            d["measures"]["double"] = {"entity": "orders", "agg": "derived", "formula": "revenue * 2",
                                       "description": "x", "scope": {"country": "VN"}}
        self.assert_error(mutate, "derived không khai báo scope")

    def test_unknown_key_is_rejected(self):
        self.assert_error(lambda d: d["measures"]["revenue"].update(colum="amount"), "measures.revenue.colum")

    def test_unknown_column_type(self):
        self.assert_error(lambda d: d["entities"]["orders"]["columns"].update(note="varchar"),
                          "entities.orders.columns.note")

    def test_key_must_be_a_column(self):
        self.assert_error(lambda d: d["entities"]["orders"].update(key="order_id"), "khóa 'order_id'")

    def test_dimension_unknown_column(self):
        self.assert_error(lambda d: d["dimensions"]["country"].update(column="nation"), "cột 'nation'")

    def test_dimension_unknown_entity(self):
        self.assert_error(lambda d: d["dimensions"]["country"].update(entity="shops"), "entity 'shops'")

    def test_hidden_column_cannot_be_dimension(self):
        self.assert_error(lambda d: d["entities"]["customers"].update(hidden=["country"]), "đang bị ẩn")

    def test_hidden_column_must_exist(self):
        self.assert_error(lambda d: d["entities"]["customers"].update(hidden=["email"]), "cột ẩn 'email'")

    def test_sum_needs_numeric_column(self):
        self.assert_error(lambda d: d["measures"]["revenue"].update(column="status"), "'sum' cần cột số")

    def test_distinct_count_needs_column(self):
        self.assert_error(lambda d: d["measures"]["order_count"].update(agg="count_distinct"), "cần column")

    def test_count_cannot_be_money(self):
        self.assert_error(lambda d: d["measures"]["order_count"].update(format="money"), "format 'number'")

    def test_condition_column_must_exist(self):
        self.assert_error(lambda d: d["measures"]["revenue"]["where"][0].update(column="state"), "cột 'state'")

    def test_in_condition_needs_list(self):
        self.assert_error(lambda d: d["measures"]["revenue"]["where"][0].update(op="in"), "danh sách không rỗng")

    def test_null_condition_takes_no_value(self):
        self.assert_error(lambda d: d["measures"]["revenue"]["where"][0].update(op="is_null"), "không nhận value")

    def test_bins_must_increase(self):
        self.assert_error(lambda d: d["dimensions"]["age_group"].update(bins=[30, 18]), "tăng dần")

    def test_bucket_needs_numeric_column(self):
        self.assert_error(lambda d: d["dimensions"]["age_group"].update(column="country"), "kiểu 'bucket'")

    def test_time_needs_temporal_column_and_grains(self):
        self.assert_error(lambda d: d["dimensions"]["order_date"].update(column="status"), "kiểu 'time'")
        self.assert_error(lambda d: d["dimensions"]["order_date"].update(grains=[]), "time cần grains")
        self.assert_error(lambda d: d["dimensions"]["order_date"].update(grains=["hour"]), "grains")

    def test_time_parts(self):
        data = minimal()
        data["dimensions"]["order_date"]["grains"] = ["day", "hour_of_day", "day_of_week"]
        self.assertEqual(spec.parse_model(data).dimensions["order_date"].grains, ["day", "hour_of_day", "day_of_week"])

    def test_hour_of_day_needs_timestamp(self):
        def change(d):
            d["entities"]["orders"]["columns"]["paid_on"] = "date"
            d["dimensions"]["paid_on"] = {"entity": "orders", "column": "paid_on", "type": "time",
                                          "grains": ["day", "hour_of_day"], "description": "ngày trả"}
        self.assert_error(change, "hour_of_day chỉ dùng cho cột timestamp")

    def test_bins_only_on_bucket(self):
        self.assert_error(lambda d: d["dimensions"]["country"].update(bins=[1]), "chỉ bucket")

    def test_searchable_only_on_text_category(self):
        self.assert_error(lambda d: d["dimensions"]["paid"].update(searchable=True), "searchable")

    def test_relationship_type_mismatch(self):
        self.assert_error(lambda d: d["entities"]["orders"]["columns"].update(customer_id="text"), "khác kiểu khóa")

    def test_relationship_bad_from(self):
        self.assert_error(lambda d: d["relationships"][0].update({"from": "orders"}), "<entity>.<cột>")

    def test_relationship_unknown_target(self):
        self.assert_error(lambda d: d["relationships"][0].update(to="shops"), "entity đích 'shops'")

    def test_second_path_between_entities(self):
        def add_payments(d):
            d["entities"]["payments"] = {"description": "thanh toán", "key": "id",
                                         "columns": {"id": "int", "order_id": "int", "customer_id": "int"}}
            d["relationships"] += [{"from": "payments.order_id", "to": "orders"},
                                   {"from": "payments.customer_id", "to": "customers"}]
        self.assert_error(add_payments, "đường nối thứ hai")

    def test_composite_key_columns_must_exist(self):
        self.assert_error(lambda d: d["entities"]["orders"].update(key=["id", "week"]), "khóa 'week'")

    def test_relationship_cannot_target_composite_key(self):
        self.assert_error(lambda d: d["entities"]["customers"].update(key=["id", "country"]), "khóa nhiều cột")

    def test_duplicate_relationship(self):
        self.assert_error(lambda d: d["relationships"].append(dict(d["relationships"][0])), "đường nối thứ hai")

    def test_name_used_twice(self):
        self.assert_error(lambda d: d["dimensions"].update(revenue=d["dimensions"]["country"]),
                          "vừa là measure vừa là dimension")

    def test_bad_identifier(self):
        self.assert_error(lambda d: d["measures"].update({"Doanh-thu": d["measures"]["revenue"]}), "'Doanh-thu'")

    def test_default_time_must_be_time_dimension(self):
        self.assert_error(lambda d: d.update(default_time="country"), "default_time")

    def test_split_by_must_be_category(self):
        self.assert_error(lambda d: d.update(split_by="order_date"), "split_by")

    def test_synonyms_must_point_to_names(self):
        self.assert_error(lambda d: d.update(synonyms={"profit": ["lãi"]}), "synonyms 'profit'")

    def test_all_errors_reported_at_once(self):
        data = minimal()
        data["dimensions"]["country"]["column"] = "nation"
        data["measures"]["revenue"]["column"] = "status"
        with self.assertRaises(spec.SpecError) as ctx:
            spec.parse_model(data)
        self.assertEqual(len(ctx.exception.errors), 2)


class ParentColumnAndDerivedTest(unittest.TestCase):
    """Measures reading a parent entity's column (many -> one) and measures computed from other measures."""

    def parse(self, **measures):
        data = minimal()
        data["measures"].update(measures)
        return spec.parse_model(data)

    def errors(self, **measures):
        with self.assertRaises(spec.SpecError) as ctx:
            self.parse(**measures)
        return "\n".join(ctx.exception.errors)

    def test_parent_column_is_valid(self):
        m = self.parse(buyer_age={"entity": "orders", "agg": "avg", "column": "customers.age", "description": "x"})
        self.assertEqual(spec.measure_column(m, m.measures["buyer_age"]), ("customers", "age"))

    def test_child_column_is_rejected(self):
        """Going down to the "many" side (a customer has many orders), a row no longer has exactly one value."""
        err = self.errors(spend={"entity": "customers", "agg": "sum", "column": "orders.amount", "description": "x"})
        self.assertIn("không đi được từ 'customers' lên 'orders'", err)

    def test_parent_column_must_exist(self):
        err = self.errors(x={"entity": "orders", "agg": "avg", "column": "customers.height", "description": "x"})
        self.assertIn("cột 'height' không có trong entity 'customers'", err)
        err = self.errors(x={"entity": "orders", "agg": "avg", "column": "shops.size", "description": "x"})
        self.assertIn("entity 'shops'", err)

    def test_derived_is_valid(self):
        m = self.parse(avg_order={"entity": "orders", "agg": "derived", "formula": "revenue / order_count",
                                  "description": "x", "format": "money"})
        self.assertEqual(m.measures["avg_order"].formula, "revenue / order_count")

    def test_derived_errors(self):
        cases = [
            ({"formula": "revenue - profit"}, "'profit' không phải measure"),
            ({"formula": "revenue -"}, "formula sai"),
            ({}, "derived cần formula"),
            ({"formula": "revenue", "column": "amount"}, "không có column/where"),
        ]
        for extra, expected in cases:
            with self.subTest(extra=extra):
                err = self.errors(x={"entity": "orders", "agg": "derived", "description": "x", **extra})
                self.assertIn(expected, err)

    def test_derived_must_use_same_entity_and_no_nesting(self):
        err = self.errors(customers_n={"entity": "customers", "agg": "count", "description": "x"},
                          x={"entity": "orders", "agg": "derived", "formula": "revenue / customers_n",
                             "description": "x"})
        self.assertIn("thuộc entity 'customers'", err)
        err = self.errors(a={"entity": "orders", "agg": "derived", "formula": "revenue * 2", "description": "x"},
                          b={"entity": "orders", "agg": "derived", "formula": "a + 1", "description": "x"})
        self.assertIn("cũng là derived", err)

    def test_percentile_is_valid(self):
        m = self.parse(median_amount={"entity": "orders", "agg": "percentile", "column": "amount", "p": 0.5,
                                      "description": "x", "format": "money"})
        self.assertEqual(m.measures["median_amount"].p, 0.5)

    def test_percentile_errors(self):
        cases = [
            ({"column": "amount"}, "percentile cần p"),
            ({"column": "amount", "p": 1.5}, "p trong khoảng (0, 1)"),
            ({"column": "amount", "p": 0}, "p trong khoảng (0, 1)"),
            ({"column": "status", "p": 0.5}, "cần cột số"),
            ({"p": 0.5}, "cần column"),
        ]
        for extra, expected in cases:
            with self.subTest(extra=extra):
                err = self.errors(x={"entity": "orders", "agg": "percentile", "description": "x", **extra})
                self.assertIn(expected, err)
        err = self.errors(x={"entity": "orders", "agg": "avg", "column": "amount", "p": 0.5, "description": "x"})
        self.assertIn("chỉ percentile mới có p", err)

    def test_formula_only_on_derived(self):
        err = self.errors(x={"entity": "orders", "agg": "count", "formula": "revenue", "description": "x"})
        self.assertIn("chỉ derived mới có formula", err)

    def test_formula_tokens(self):
        self.assertEqual(spec.formula_tokens("(a - b) / a * 100")[-1], ("num", "100"))
        for bad in ("a -", "a b", "(a", "a)", "a ** b", "A + b", ""):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                spec.formula_tokens(bad)


class SourceTest(unittest.TestCase):
    def setUp(self):
        self.model = spec.parse_model(minimal())
        self.source = {"connector": "bigquery", "dataset": "p.d", "max_bytes_billed": 10**9,
                       "tables": {"customers": {"table": "c"}, "orders": {"table": "o"}}}

    def test_valid(self):
        self.assertEqual(spec.parse_source(self.source, self.model).tables["orders"].table, "o")

    def test_every_entity_needs_a_table(self):
        del self.source["tables"]["orders"]
        with self.assertRaises(spec.SpecError) as ctx:
            spec.parse_source(self.source, self.model)
        self.assertIn("entity 'orders'", ctx.exception.errors[0])

    def test_rename_must_use_local_columns(self):
        self.source["tables"]["orders"]["rename"] = {"total": "amount_usd"}
        with self.assertRaises(spec.SpecError):
            spec.parse_source(self.source, self.model)

    def test_budget_must_be_positive(self):
        self.source["max_bytes_billed"] = 0
        with self.assertRaises(spec.SpecError):
            spec.parse_source(self.source, self.model)


class YamlTest(unittest.TestCase):
    def write(self, text):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8")
        tmp.write(text)
        tmp.close()
        self.addCleanup(Path(tmp.name).unlink)
        return tmp.name

    def test_duplicate_key_is_rejected(self):
        path = self.write("measures:\n  revenue: {agg: sum}\n  revenue: {agg: avg}\n")
        with self.assertRaises(spec.SpecError) as ctx:
            spec.read_yaml(path)
        self.assertIn("'revenue' bị lặp", str(ctx.exception))

    def test_syntax_error(self):
        with self.assertRaises(spec.SpecError):
            spec.read_yaml(self.write("a: [1, 2\n"))

    def test_top_level_must_be_mapping(self):
        with self.assertRaises(spec.SpecError):
            spec.read_yaml(self.write("- a\n- b\n"))


class TheLookTest(unittest.TestCase):
    def test_thelook_files_are_valid(self):
        m = spec.load_model("thelook")
        spec.load_source("thelook", m)
        self.assertEqual(m.default_time, "order_date")

    def test_personal_columns_are_not_loaded(self):
        users = spec.load_model("thelook").entities["users"].columns
        for col in ("first_name", "last_name", "email", "street_address", "postal_code", "latitude", "longitude"):
            self.assertNotIn(col, users)

    def test_core_does_not_mention_thelook(self):
        """The datakit core must not know any table/column/measure/dimension name of a real dataset (those live in
        datasets/). Common one-word names (e.g. 'category') are only caught when they are dataset/entity names; names
        with '_' always.
        """
        names = set()
        for folder in sorted((ROOT / "datasets").iterdir()):
            if not (folder / "model.yaml").exists():
                continue
            m = spec.load_model(folder.name)
            names |= {m.name, *m.entities}
            names |= {c for e in m.entities.values() for c in e.columns if "_" in c}
            names |= {n for n in (*m.measures, *m.dimensions) if "_" in n}
        pattern = re.compile(r"\b(" + "|".join(map(re.escape, sorted(names))) + r")\b")
        for path in (ROOT / "datakit").rglob("*.py"):
            found = pattern.findall(path.read_text(encoding="utf-8"))
            self.assertEqual(found, [], f"{path.relative_to(ROOT)} nhắc tới {sorted(set(found))}")


if __name__ == "__main__":
    unittest.main()
