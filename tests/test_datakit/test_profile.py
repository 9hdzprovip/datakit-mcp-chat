"""Analysis part of datakit profile on fake data (does not call BigQuery)."""

import unittest
from datetime import datetime, timezone

from datakit.profile import analyze_column, analyze_tables, composite_keys, to_markdown

NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)


def flags(name, bq_type, values, mode="NULLABLE"):
    return analyze_column(name, bq_type, mode, values, now=NOW)["flags"]


class ColumnTest(unittest.TestCase):
    def test_null_like_strings(self):
        self.assertTrue(any("null_strings" in f for f in flags("city", "STRING", ["Hanoi", "null", "NULL", None])))
        self.assertFalse(flags("city", "STRING", ["Hanoi", "Hue"]))

    def test_pii_by_name_and_value(self):
        self.assertTrue(any("cá nhân" in f for f in flags("email", "STRING", ["a@b.com"])))
        self.assertTrue(any("IP" in f for f in flags("addr", "STRING", ["10.0.0.1", "8.8.8.8"])))
        self.assertTrue(any("cá nhân" in f for f in flags("street_address", "STRING", ["1 Main St"])))
        self.assertFalse(any("cá nhân" in f for f in flags("category", "STRING", ["Jeans"])))
        self.assertFalse(any("cá nhân" in f for f in flags("ship_date", "DATE", [])))

    def test_coordinates_by_name_and_value(self):
        self.assertTrue(any("tọa độ" in f for f in flags("loc", "STRING", ["(41.88, -87.62)", "(41.9, -87.7)"])))
        self.assertTrue(any("cá nhân" in f for f in flags("x_coordinate", "FLOAT", [1136074.0])))
        self.assertFalse(any("tọa độ" in f for f in flags("price", "STRING", ["12.5", "13"])))

    def test_personal_columns_have_no_sample_values(self):
        info = analyze_column("street_address", "STRING", "NULLABLE", ["1 Main St", "2 Main St"], now=NOW)
        self.assertTrue(info["masked"])
        self.assertNotIn("top", info)
        info = analyze_column("category", "STRING", "NULLABLE", ["Jeans"], now=NOW)
        self.assertIn("top", info)

    def test_future_dates(self):
        values = [datetime(2026, 1, 1, tzinfo=timezone.utc), datetime(2026, 12, 10, tzinfo=timezone.utc)]
        self.assertTrue(any("tương lai" in f for f in flags("created_at", "TIMESTAMP", values)))

    def test_nested_and_unsupported_types(self):
        self.assertTrue(any("lồng nhau" in f for f in flags("tags", "STRING", [["a"]], mode="REPEATED")))
        self.assertTrue(any("chưa hỗ trợ" in f for f in flags("geom", "GEOGRAPHY", ["POINT(1 2)"])))
        self.assertTrue(any("múi giờ" in f for f in flags("at", "DATETIME", [datetime(2026, 1, 1)])))

    def test_unique_and_null_pct(self):
        info = analyze_column("id", "INTEGER", "NULLABLE", [1, 2, 3, None], now=NOW)
        self.assertFalse(info["unique_in_sample"])
        self.assertEqual(info["null_pct"], 25.0)
        self.assertTrue(analyze_column("id", "INTEGER", "NULLABLE", [1, 2, 3], now=NOW)["unique_in_sample"])


class TablesTest(unittest.TestCase):
    def table(self, **cols):
        return {"rows": 3, "bytes": 0, "modified": "2026-12-04", "columns": {
            c: analyze_column(c, t, "NULLABLE", v, now=NOW) for c, (t, v) in cols.items()}}

    def setUp(self):
        self.tables = {
            "users": self.table(id=("INTEGER", [1, 2, 3])),
            "orders": self.table(order_id=("INTEGER", [1, 2, 3]), user_id=("INTEGER", [1, 1, 2])),
            "order_items": self.table(id=("INTEGER", [1, 2, 3]), order_id=("INTEGER", [1, 1, 2]),
                                      user_id=("INTEGER", [1, 1, 2])),
        }

    def test_keys_and_foreign_keys(self):
        rel = analyze_tables(self.tables)
        self.assertEqual(rel["keys"]["orders"][0], "order_id")
        found = {(fk["from"], fk["to"], fk["to_key"]) for fk in rel["foreign_keys"]}
        self.assertIn(("orders.user_id", "users", "id"), found)
        self.assertIn(("order_items.order_id", "orders", "order_id"), found)

    def test_foreign_key_by_matching_key_name(self):
        """The parent table is not named after the column (advertiser_id -> advertiser_stats): use its key name."""
        tables = {"advertiser_stats": self.table(advertiser_id=("STRING", ["a", "b", "c"])),
                  "creatives": self.table(ad_id=("STRING", ["x", "y", "z"]),
                                          advertiser_id=("STRING", ["a", "a", "b"]))}
        found = {(fk["from"], fk["to"]) for fk in analyze_tables(tables)["foreign_keys"]}
        self.assertEqual(found, {("creatives.advertiser_id", "advertiser_stats")})

    def test_composite_keys(self):
        rows = [{"adv": "a", "week": 1, "spend": 5}, {"adv": "a", "week": 2, "spend": 5},
                {"adv": "b", "week": 1, "spend": 7}]
        self.assertEqual(composite_keys(rows, ["adv", "week", "spend"])[0], ["adv", "week"])
        self.assertEqual(composite_keys([{"a": None, "b": 1}], ["a", "b"]), [])

    def test_cycle_lists_every_relation(self):
        """Order lines reach customers in 2 ways (directly and through orders): report the cycle so a person chooses."""
        rel = analyze_tables(self.tables)
        self.assertEqual(len(rel["cycles"]), 1)
        self.assertEqual({fk["from"] for fk in rel["cycles"][0]},
                         {"orders.user_id", "order_items.order_id", "order_items.user_id"})
        md = to_markdown("p.d", {"profiled_at": "x", "sample_per_table": 3, "tables": self.tables, "relations": rel})
        self.assertIn("Vòng 1:", md)


if __name__ == "__main__":
    unittest.main()
