"""Kiểm thử tool MCP của datakit với database giả (patch datakit.db.run): tham số hợp lệ, SQL được gọi."""

import copy
import unittest
from types import SimpleNamespace
from unittest import mock

from datakit import spec, tools
from tests.test_datakit_compiler import MODEL


def part_model():
    raw = copy.deepcopy(MODEL)
    raw["dimensions"]["order_date"]["grains"] = ["day", "month", "hour_of_day", "day_of_week"]
    return spec.parse_model(raw)


class TimePartToolTest(unittest.TestCase):
    def test_choices_list_parts_only_where_declared(self):
        m = part_model()
        self.assertIn("order_date:day_of_week", tools.group_choices(m))
        self.assertIn("order_date:hour_of_day", tools.filter_choices(m))
        self.assertNotIn("order_date:month", tools.filter_choices(m))
        self.assertNotIn("launch_date:day_of_week", tools.filter_choices(m))

    def test_query_groups_and_filters_by_parts(self):
        calls = []

        def fake_run(dataset, sql, params=None, cache=False):
            calls.append((sql, params))
            return [{"order_date": "Thứ Bảy", "orders": 3, "orders_share_percent": 100, "_n_groups": 1}] \
                if "GROUP BY" in sql else [{"orders": 3}]

        query = tools.build_tools("shop", part_model())["query"][0]
        with mock.patch("datakit.db.run", side_effect=fake_run):
            out = query(["orders"], ["order_date:day_of_week"],
                        [SimpleNamespace(dimension="order_date:hour_of_day", op="gte", value=7)])
        self.assertEqual(out["rows"][0]["order_date"], "Thứ Bảy")
        sql, params = calls[0]
        self.assertIn("extract(isodow from", sql)
        self.assertIn("extract(hour from", sql)
        self.assertIn(7, params)

    def test_to_filter(self):
        self.assertEqual(tools.to_filter("order_date:day_of_week", "in", [6, 7]).part, "day_of_week")
        self.assertIsNone(tools.to_filter("country", "eq", "VN").part)


if __name__ == "__main__":
    unittest.main()
