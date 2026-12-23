"""Kiểm thử phần tải và nạp của datakit: dịch điều kiện, câu SELECT nguồn, so schema, snapshot, SQL nạp.

Không cần database hay BigQuery: connector được thay bằng lớp giả, SQL chỉ kiểm tra chuỗi sinh ra.
"""

import shutil
import tempfile
import unittest
from unittest import mock
from datetime import date
from pathlib import Path

import pyarrow as pa

from datakit import load, snapshot, spec
from datakit.conditions import bq_condition, pg_condition
from datakit.connectors.bigquery import BigQuerySource, CostGuard, compare_schema, needs_query, select_sql
from tests.test_datakit.test_spec import minimal


def cond(op, value=None, column="status"):
    return spec.Condition(column=column, op=op, value=value)


def model_and_source(**orders_table):
    m = spec.parse_model(minimal())
    s = spec.parse_source({"connector": "bigquery", "dataset": "proj.shop", "max_bytes_billed": 10**9,
                           "tables": {"customers": {"table": "customer"}, "orders": {"table": "order", **orders_table}}},
                          m)
    return m, s


class ConditionTest(unittest.TestCase):
    def test_pg_operators(self):
        self.assertEqual(pg_condition('"s"', "text", cond("eq", "a")), ('"s" = %s::text', ["a"]))
        self.assertEqual(pg_condition('"s"', "text", cond("in", ["a", "b"])), ('"s" = ANY(%s::text[])', [["a", "b"]]))
        self.assertEqual(pg_condition('"n"', "int", cond("gte", 3)), ('"n" >= %s::bigint', [3]))
        self.assertEqual(pg_condition('"s"', "text", cond("is_null")), ('"s" IS NULL', []))

    def test_pg_negations_keep_nulls(self):
        """'bỏ trạng thái X' không được bỏ luôn dòng chưa có trạng thái."""
        self.assertEqual(pg_condition('"s"', "text", cond("ne", "x")), ('"s" IS DISTINCT FROM %s::text', ["x"]))
        sql, _ = pg_condition('"s"', "text", cond("not_in", ["x"]))
        self.assertTrue(sql.startswith('("s" IS NULL OR'))

    def test_pg_casts_date_values(self):
        sql, params = pg_condition('"d"', "timestamp", cond("gt", "2024-01-01"))
        self.assertEqual((sql, params), ('"d" > %s::timestamptz', ["2024-01-01"]))

    def test_bq_parameters(self):
        sql, params = bq_condition("`s`", "text", cond("not_in", ["x", "y"]), "p0")
        self.assertEqual(sql, "(`s` IS NULL OR `s` NOT IN UNNEST(@p0))")
        self.assertEqual(params, [("p0", "STRING", ["x", "y"], True)])
        self.assertEqual(bq_condition("`d`", "date", cond("lt", date(2024, 1, 1)), "p1")[1],
                         [("p1", "DATE", date(2024, 1, 1), False)])


class SpecValueTest(unittest.TestCase):
    """Kiểu giá trị trong điều kiện phải hợp với kiểu cột (bắt lỗi ở spec, không đợi tới lúc chạy SQL)."""

    def assert_bad(self, column, value):
        data = minimal()
        data["measures"]["revenue"]["where"] = [{"column": column, "op": "eq", "value": value}]
        with self.assertRaises(spec.SpecError) as ctx:
            spec.parse_model(data)
        self.assertIn("không hợp với cột", "\n".join(ctx.exception.errors))

    def test_mismatched_values(self):
        self.assert_bad("amount", "abc")
        self.assert_bad("paid", 1)
        self.assert_bad("created_at", "31/01/2024")

    def test_yaml_date_value_is_accepted(self):
        data = minimal()
        data["measures"]["revenue"]["where"] = [{"column": "created_at", "op": "gte", "value": date(2024, 1, 1)}]
        spec.parse_model(data)

    def test_source_names_are_checked(self):
        m = spec.parse_model(minimal())
        bad = {"connector": "bigquery", "dataset": "proj.shop; DROP", "max_bytes_billed": 1,
               "tables": {"customers": {"table": "c`x"}, "orders": {"table": "o", "rename": {"amount": "a b"}}}}
        with self.assertRaises(spec.SpecError) as ctx:
            spec.parse_source(bad, m)
        self.assertEqual(len(ctx.exception.errors), 3)


class SelectSqlTest(unittest.TestCase):
    def test_plain_table(self):
        m, s = model_and_source()
        sql, params = select_sql(s, m, "customers")
        self.assertEqual(sql, "SELECT `id`, `country`, `age` FROM `proj.shop.customer`")
        self.assertEqual(params, [])
        self.assertFalse(needs_query(s, "customers"))

    def test_rename_and_where(self):
        m, s = model_and_source(rename={"amount": "total_usd"},
                                where=[{"column": "amount", "op": "gt", "value": 0}])
        sql, params = select_sql(s, m, "orders")
        self.assertIn("`total_usd` AS `amount`", sql)
        self.assertTrue(sql.endswith("WHERE `total_usd` > @p0"))
        self.assertEqual(params, [("p0", "FLOAT64", 0, False)])
        self.assertTrue(needs_query(s, "orders"))

    def test_query_needs_execute(self):
        m, s = model_and_source(where=[{"column": "amount", "op": "gt", "value": 0}])

        class FakeClient:
            def get_table(self, table_id):
                return type("T", (), {"modified": 1, "schema": [], "num_rows": 0})()

            def query(self, *a, **k):
                raise AssertionError("không được chạy query khi chưa có execute")

        with self.assertRaises(CostGuard):
            BigQuerySource(s, m, client=FakeClient()).download("orders")


class CompareSchemaTest(unittest.TestCase):
    def test_reports_missing_and_wrong_types(self):
        m, s = model_and_source(rename={"amount": "total_usd"})
        actual = {
            "customers": {"id": ("INTEGER", "NULLABLE"), "country": ("STRING", "NULLABLE"),
                          "age": ("STRING", "NULLABLE")},
            "orders": {"id": ("INTEGER", "NULLABLE"), "customer_id": ("INTEGER", "NULLABLE"),
                       "total_usd": ("FLOAT", "NULLABLE"), "status": ("STRING", "REPEATED"),
                       "created_at": ("DATETIME", "NULLABLE")},
        }
        errors = compare_schema(s, m, actual)
        self.assertEqual(len(errors), 4, errors)
        joined = "\n".join(errors)
        self.assertIn("customers.age: model ghi 'int', nguồn là STRING", joined)
        self.assertIn("REPEATED", joined)
        self.assertIn("DATETIME (→ 'chưa hỗ trợ')", joined)
        self.assertIn("không có cột 'paid'", joined)


class FakeConnector:
    def __init__(self, fail_on=None):
        self.fail_on = fail_on

    def download(self, entity, execute=False):
        if entity == self.fail_on:
            raise RuntimeError("mạng lỗi")
        cols = spec.parse_model(minimal()).entities[entity].columns
        table = pa.table({c: pa.array([None, None], type=pa.int64()) for c in cols})
        return table, {"rows": 2, "method": "fake", "bytes_billed": 0}


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.model = spec.parse_model(minimal())
        self.patch = mock.patch.object(snapshot, "model_hash", return_value="abc")
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def take(self, connector):
        return snapshot.take_snapshot("shop", self.model, type("S", (), {"dataset": "proj.shop"})(), connector,
                                      root=self.root, progress=lambda *_: None)

    def test_writes_parquet_and_manifest(self):
        path = self.take(FakeConnector())
        self.assertTrue((path / "orders.parquet").exists())
        manifest = snapshot.read_manifest(path)
        self.assertEqual(manifest["tables"]["orders"]["columns"], list(self.model.entities["orders"].columns))
        self.assertEqual(snapshot.check_manifest(manifest, self.model), [])
        self.assertEqual(snapshot.latest_snapshot("shop", root=self.root), path)

    def test_failed_download_leaves_no_snapshot(self):
        with self.assertRaises(RuntimeError):
            self.take(FakeConnector(fail_on="orders"))
        self.assertIsNone(snapshot.latest_snapshot("shop", root=self.root))
        self.assertEqual(list((self.root / "shop").iterdir()), [])

    def test_manifest_from_older_model_is_rejected(self):
        manifest = snapshot.read_manifest(self.take(FakeConnector()))
        data = minimal()
        data["entities"]["orders"]["columns"]["discount"] = "float"
        errors = snapshot.check_manifest(manifest, spec.parse_model(data))
        self.assertEqual(len(errors), 1)
        self.assertIn("'orders'", errors[0])


class LoadSqlTest(unittest.TestCase):
    def setUp(self):
        self.model = spec.parse_model(minimal())
        self.orders = self.model.entities["orders"]

    def test_create_table(self):
        sql = load.create_table_sql("shop", "orders", self.orders)
        self.assertIn('CREATE TABLE IF NOT EXISTS "ds_shop"."orders"', sql)
        self.assertIn('"id" bigint NOT NULL', sql)
        self.assertIn('"amount" double precision', sql)
        self.assertIn('"created_at" timestamptz', sql)
        self.assertIn('PRIMARY KEY ("id")', sql)

    def test_upsert_overwrites_every_fetched_column(self):
        sql = load.upsert_sql("shop", "orders", self.orders)
        self.assertIn('ON CONFLICT ("id") DO UPDATE SET', sql)
        for col in ("customer_id", "amount", "status", "created_at", "paid"):
            self.assertIn(f'"{col}" = EXCLUDED."{col}"', sql)
        self.assertNotIn('"id" = EXCLUDED', sql)
        self.assertIn('"_loaded_at" = now()', sql)

    def test_conflict_check_counts_keys_with_different_rows(self):
        sql = load.check_sql("orders", self.orders)
        self.assertIn('HAVING COUNT(DISTINCT ROW("id", "customer_id", "amount", "status", "created_at", "paid")) > 1',
                      sql)
        self.assertIn('WHERE "id" IS NULL', sql)

    def test_composite_key(self):
        data = minimal()
        data["entities"]["orders"]["key"] = ["customer_id", "created_at"]
        orders = spec.parse_model(data).entities["orders"]
        self.assertIn('PRIMARY KEY ("customer_id", "created_at")', load.create_table_sql("shop", "orders", orders))
        self.assertIn('"created_at" timestamptz NOT NULL', load.create_table_sql("shop", "orders", orders))
        upsert = load.upsert_sql("shop", "orders", orders)
        self.assertIn('ON CONFLICT ("customer_id", "created_at") DO UPDATE SET', upsert)
        self.assertNotIn('"created_at" = EXCLUDED', upsert)
        self.assertIn('"id" = EXCLUDED."id"', upsert)
        check = load.check_sql("orders", orders)
        self.assertIn('WHERE "customer_id" IS NULL OR "created_at" IS NULL', check)
        self.assertIn('GROUP BY "customer_id", "created_at"', check)

    def test_indexes_for_joins_and_time(self):
        sqls = load.index_sqls("shop", self.model)
        self.assertEqual(len(sqls), 2)
        self.assertIn('ON "ds_shop"."orders" ("customer_id")', sqls[0])
        self.assertIn('ON "ds_shop"."orders" ("created_at")', sqls[1])

    def test_orphans(self):
        sql = load.orphan_sql("shop", self.model, self.model.relationships[0])
        self.assertIn('FROM "ds_shop"."orders" a WHERE a."customer_id" IS NOT NULL', sql)
        self.assertIn('WHERE b."id" = a."customer_id"', sql)


class SqlCommandTest(unittest.TestCase):
    def test_session_is_read_only_with_timeout_and_schema(self):
        from datakit import cli

        conn = mock.MagicMock()
        conn.__enter__.return_value = conn
        conn.execute.return_value.description = []
        conn.execute.return_value.fetchmany.return_value = []
        with mock.patch("datakit.settings.pg_conninfo", side_effect=lambda: {"host": "h"}), \
                mock.patch("psycopg.connect", return_value=conn) as connect, \
                mock.patch("sys.stdout"):
            self.assertEqual(cli.main(["sql", "demo", "SELECT 1; SELECT 2", "--timeout", "5"]), 0)
        options = connect.call_args.kwargs["options"]
        self.assertIn("default_transaction_read_only=on", options)
        self.assertIn("statement_timeout=5000", options)
        self.assertIn("search_path=ds_demo", options)
        self.assertEqual(conn.execute.call_count, 2)


if __name__ == "__main__":
    unittest.main()
