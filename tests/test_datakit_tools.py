"""Kiểm thử tool MCP của datakit với database giả (patch datakit.db.run): tham số hợp lệ, SQL được gọi."""

import copy
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from datakit import db, export, server, spec, tools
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


class RankToolTest(unittest.TestCase):
    def run_query(self, **kw):
        calls = []

        def fake_run(dataset, sql, params=None, cache=False):
            calls.append(sql)
            if "GROUP BY" not in sql:
                return [{"orders": 9}]
            return [{"country": "VN", "status": "done", "orders": 5, "orders_share_percent": 50, "_n_groups": 30}]

        query = tools.build_tools("shop", part_model())["query"][0]
        with mock.patch("datakit.db.run", side_effect=fake_run):
            return query(["orders"], ["country", "status"], limit=1, **kw), calls

    def test_auto_with_more_pages_hints_overall(self):
        out, _ = self.run_query()
        self.assertTrue(any("rank='overall'" in n for n in out["notes"]))

    def test_overall_has_no_hint_and_orders_by_measure(self):
        out, calls = self.run_query(rank="overall")
        self.assertFalse(any("rank='overall'" in n for n in out["notes"]))
        self.assertIn('ORDER BY "orders" DESC', calls[0])

    def test_per_group(self):
        _, calls = self.run_query(per_group=2)
        self.assertIn("ROW_NUMBER() OVER (PARTITION BY", calls[0])



class ExportToolTest(unittest.TestCase):
    """Tool export với db.export_csv giả: câu SQL lấy mọi nhóm, link tải, chặn tên file lạ."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = mock.patch.object(export, "EXPORT_DIR", Path(self.tmp.name))
        self.dir.start()
        self.export = tools.build_tools("shop", part_model())["export"][0]

    def tearDown(self):
        self.dir.stop()
        self.tmp.cleanup()

    def fake(self, calls, lines=("country,orders,orders_share_percent", "VN,5,50.0", "TH,5,50.0")):
        def export_csv(dataset, sql, params, path):
            calls.append((sql, list(params)))
            with open(path, "w", encoding="utf-8-sig", newline="") as out:
                out.write("\n".join(lines) + "\n")
            return len(lines) - 1
        return mock.patch("datakit.db.export_csv", side_effect=export_csv)

    def test_all_groups_named_columns_and_link(self):
        calls = []
        with self.fake(calls):
            out = self.export(["orders"], ["country"])
        sql, params = calls[0]
        self.assertTrue(sql.startswith('SELECT "country", "orders", "orders_share_percent" FROM ('))
        self.assertNotIn('"_n_groups" FROM (', sql[:80])
        self.assertIn("LIMIT %s OFFSET %s", sql)
        self.assertEqual(params[-2:], [export.MAX_EXPORT_ROWS, 0])
        self.assertEqual(out["rows"], 2)
        self.assertEqual(out["columns"], ["country", "orders", "orders_share_percent"])
        self.assertEqual(out["preview"][0], {"country": "VN", "orders": "5", "orders_share_percent": "50.0"})
        name = out["url"].rsplit("/exports/", 1)[1]
        self.assertTrue(name.startswith("shop_country_"))
        self.assertEqual(export.find(name), Path(self.tmp.name) / name)

    def test_needs_group_by_and_valid_params_before_database(self):
        calls = []
        with self.fake(calls):
            for kw in ({"group_by": []}, {"group_by": ["country"], "per_group": 2}):
                with self.assertRaises(tools.ToolError):
                    self.export(["orders"], **kw)
        self.assertEqual(calls, [])

    def test_timeout_suggests_narrowing(self):
        with mock.patch("datakit.db.export_csv", side_effect=db.QueryTooSlow("quá giờ")), \
                mock.patch("datakit.db.run", return_value=[]):
            with self.assertRaises(tools.ToolError) as ctx:
                self.export(["orders"], ["country"])
        self.assertIn("Mỗi phần xuất một file", str(ctx.exception))

    def test_find_rejects_unknown_names_and_expired_files(self):
        good = "shop_country_20261217-213000_0123456789abcdef.csv"
        (Path(self.tmp.name) / good).write_text("a\n", encoding="utf-8")
        (Path(self.tmp.name) / "secret.csv").write_text("a\n", encoding="utf-8")
        self.assertIsNotNone(export.find(good))
        for bad in ("secret.csv", "../" + good, good.replace(".csv", ".txt"), "Shop_x_20261217-213000_zz.csv"):
            self.assertIsNone(export.find(bad), bad)
        old = time.time() - (export.EXPORT_TTL_HOURS + 1) * 3600
        os.utime(Path(self.tmp.name) / good, (old, old))
        self.assertIsNone(export.find(good))
        export.clean_old()
        self.assertFalse((Path(self.tmp.name) / good).exists())

    def test_server_registers_tool_and_download_route(self):
        with mock.patch("datakit.spec.load_model", return_value=part_model()):
            srv = server.create_server("shop")
        self.assertIn("/exports/{name}", [r.path for r in srv._custom_starlette_routes])


class ExportCsvTest(unittest.TestCase):
    """db.export_csv với kết nối giả: ghi BOM + dữ liệu COPY, xóa file dở khi lỗi, nhớ câu quá giờ."""

    def setUp(self):
        db._slow.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "out.csv")

    def tearDown(self):
        self.tmp.cleanup()

    def connect(self, chunks=(), fail=None):
        cursor = mock.MagicMock(rowcount=2)
        copy_ = mock.MagicMock()
        if fail:
            copy_.__enter__.side_effect = fail
        copy_.__enter__.return_value = iter(chunks)
        cursor.copy.return_value = copy_
        cursor.__enter__.return_value = cursor
        conn = mock.MagicMock()
        conn.__enter__.return_value = conn
        conn.cursor.return_value = cursor
        self.cursor = cursor
        return mock.patch.multiple("psycopg", connect=lambda **kw: conn), \
            mock.patch.object(db, "conninfo", lambda: {})

    def test_writes_bom_and_copy_output(self):
        a, b = self.connect([b"a,b\n", b"1,2\n", b"3,4\n"])
        with a, b:
            self.assertEqual(db.export_csv("shop", "SELECT 1", [], self.path), 2)
        with open(self.path, "rb") as fh:
            self.assertEqual(fh.read(), "\ufeffa,b\n1,2\n3,4\n".encode())
        self.assertTrue(self.cursor.copy.call_args[0][0].startswith("COPY (SELECT 1) TO STDOUT"))

    def test_timeout_removes_partial_file_and_is_remembered(self):
        import psycopg
        a, b = self.connect(fail=psycopg.errors.QueryCanceled())
        with a, b:
            with self.assertRaises(db.QueryTooSlow):
                db.export_csv("shop", "SELECT 1", [], self.path)
            self.assertFalse(os.path.exists(self.path))
            with self.assertRaises(db.QueryTooSlow) as ctx:
                db.export_csv("shop", "SELECT 1", [], self.path)
        self.assertIn("không chạy lại", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()


class RecordsTextCutTest(unittest.TestCase):
    def run_records(self, rows, **kw):
        def fake_run(dataset, sql, params=None, cache=False):
            return [dict(r, _total=len(rows)) for r in rows]

        records = tools.build_tools("shop", part_model())["records"][0]
        with mock.patch("datakit.db.run", side_effect=fake_run):
            return records("orders", **kw)

    def test_long_text_is_cut_when_many_rows(self):
        long = "x" * (tools.MAX_TEXT + 50)
        out = self.run_records([{"id": 1, "status": long}, {"id": 2, "status": "done"}])
        self.assertEqual(out["rows"][0]["status"], "x" * tools.MAX_TEXT + "…(còn 50 ký tự)")
        self.assertEqual(out["rows"][1]["status"], "done")
        self.assertIn("status", out["notes"][0])

    def test_single_row_keeps_full_text(self):
        long = "x" * (tools.MAX_TEXT + 50)
        out = self.run_records([{"id": 1, "status": long}], limit=1)
        self.assertEqual(out["rows"][0]["status"], long)
        self.assertNotIn("notes", out)

    def test_short_text_has_no_note(self):
        out = self.run_records([{"id": 1, "status": "done"}, {"id": 2, "status": "new"}])
        self.assertNotIn("notes", out)
