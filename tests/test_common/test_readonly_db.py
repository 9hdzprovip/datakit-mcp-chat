"""Read-only runner with a fake connection: cache, slow-query memo, error messages, CSV export."""

import os
import tempfile
import unittest
from datetime import date, datetime
from decimal import Decimal
from unittest import mock

import psycopg
from mcp.server.mcpserver.exceptions import ToolError

from ads.mcp_server import db as ads_db
from common.readonly_db import QueryTooSlow, ReadOnlyDb, to_json
from datakit import db as datakit_db

VERSION_SQL = "SELECT version"


class FakeConnection:
    """Records SQL, returns a data version and one row."""

    def __init__(self, log, fail=None, version=1):
        self.log, self.fail, self.version = log, fail, version

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.log.append(sql)
        if self.fail and sql.startswith("SELECT 1"):
            raise self.fail
        cursor = mock.MagicMock()
        cursor.fetchone.return_value = {"v": self.version}
        cursor.fetchall.return_value = [{"value": Decimal("7")}]
        return cursor


def connect_to(connection):
    return mock.patch("psycopg.connect", return_value=connection)


class JsonTest(unittest.TestCase):
    def test_non_json_types_are_converted(self):
        self.assertEqual(to_json(Decimal("12.50")), 12.5)
        self.assertEqual(to_json(date(2026, 10, 1)), "2026-10-01")
        self.assertTrue(to_json(datetime(2026, 10, 1, 8, 0)).startswith("2026-10-01T08:00"))
        self.assertEqual(to_json("x"), "x")


class RunTest(unittest.TestCase):
    def setUp(self):
        self.db = ReadOnlyDb(dict, 5000, cache_size=2, setup=["SET x"],
                             errors=[(psycopg.errors.UndefinedTable, "no table"),
                                     (psycopg.OperationalError, "down: {exc}")])
        self.log = []

    def queries(self):
        return sum(sql.startswith("SELECT 1") for sql in self.log)

    def test_session_is_read_only_with_timeout(self):
        with connect_to(FakeConnection(self.log)) as connect:
            self.assertEqual(self.db.run("SELECT 1"), [{"value": 7.0}])
        options = connect.call_args.kwargs["options"]
        for part in ("default_transaction_read_only=on", "statement_timeout=5000", "lock_timeout=5000"):
            self.assertIn(part, options)
        self.assertEqual(self.log, ["SET x", "SELECT 1"])

    def test_cache_reuses_rows_until_version_changes(self):
        with connect_to(FakeConnection(self.log)):
            self.db.run("SELECT 1", version_sql=VERSION_SQL)[0]["value"] = "changed by the caller"
            self.assertEqual(self.db.run("SELECT 1", version_sql=VERSION_SQL), [{"value": 7.0}])
        self.assertEqual(self.queries(), 1)
        with connect_to(FakeConnection(self.log, version=2)):
            self.db.run("SELECT 1", version_sql=VERSION_SQL)
        self.assertEqual(self.queries(), 2)

    def test_cache_drops_oldest(self):
        with connect_to(FakeConnection(self.log)):
            for i in (1, 2, 3, 1):
                self.db.run("SELECT 1", [i], version_sql=VERSION_SQL)
        self.assertEqual(self.queries(), 4)

    def test_timed_out_query_is_refused_without_running_again(self):
        with connect_to(FakeConnection(self.log, fail=psycopg.errors.QueryCanceled())):
            with self.assertRaises(QueryTooSlow):
                self.db.run("SELECT 1")
            with self.assertRaises(QueryTooSlow) as ctx:
                self.db.run("SELECT 1")
        self.assertEqual(self.queries(), 1)
        self.assertIn("không chạy lại", str(ctx.exception))

    def test_errors_become_messages(self):
        for error, message in ((psycopg.errors.UndefinedTable("x"), "no table"),
                               (psycopg.OperationalError("refused"), "down: refused")):
            with connect_to(FakeConnection(self.log, fail=error)), self.assertRaises(ToolError) as ctx:
                self.db.run("SELECT 1")
            self.assertEqual(str(ctx.exception), message)
        with connect_to(FakeConnection(self.log, fail=psycopg.errors.SyntaxError("bad"))):
            with self.assertRaises(psycopg.errors.SyntaxError):
                self.db.run("SELECT 1")


class ServerSettingsTest(unittest.TestCase):
    """Each chatbot caches by its own data version and explains a missing table with its own command."""

    def setUp(self):
        datakit_db.reader.cache_clear()
        self.addCleanup(datakit_db.reader.cache_clear)
        self.log = []

    def connect(self, fail=None):
        env = {"PGDATABASE": "d", "PGUSER": "u", "PGPASSWORD": "p"}
        return mock.patch.dict(os.environ, env), connect_to(FakeConnection(self.log, fail))

    def test_version_queries(self):
        env, connection = self.connect()
        with env, connection:
            ads_db.run("SELECT 1 AS ads_settings_test", cache=True)
            datakit_db.run("shop", "SELECT 1", cache=True)
        self.assertTrue(any("FROM ad_facts_refresh" in sql for sql in self.log))
        self.assertTrue(any('FROM "ds_shop"."load_log"' in sql for sql in self.log))

    def test_missing_table_names_the_command(self):
        env, connection = self.connect(psycopg.errors.UndefinedTable("x"))
        with env, connection:
            with self.assertRaisesRegex(ToolError, "scripts.ads.crawl --refresh-facts"):
                ads_db.run("SELECT 1")
            with self.assertRaisesRegex(ToolError, "datakit load shop"):
                datakit_db.run("shop", "SELECT 1")


class ExportCsvTest(unittest.TestCase):
    def setUp(self):
        self.db = ReadOnlyDb(dict, 5000, cache_size=2)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "out.csv")

    def connect(self, chunks=(), fail=None):
        copy = mock.MagicMock()
        copy.__enter__.side_effect = fail
        copy.__enter__.return_value = iter(chunks)
        self.cursor = mock.MagicMock(rowcount=2)
        self.cursor.copy.return_value = copy
        self.cursor.__enter__.return_value = self.cursor
        connection = mock.MagicMock()
        connection.__enter__.return_value = connection
        connection.__exit__.return_value = False
        connection.cursor.return_value = self.cursor
        return connect_to(connection)

    def test_writes_bom_and_copy_output(self):
        with self.connect([b"a,b\n", b"1,2\n", b"3,4\n"]):
            self.assertEqual(self.db.export_csv("SELECT 1", [], self.path), 2)
        with open(self.path, "rb") as fh:
            self.assertEqual(fh.read(), "\ufeffa,b\n1,2\n3,4\n".encode())
        self.assertTrue(self.cursor.copy.call_args[0][0].startswith("COPY (SELECT 1) TO STDOUT"))

    def test_timeout_removes_partial_file_and_is_remembered(self):
        with self.connect(fail=psycopg.errors.QueryCanceled()):
            with self.assertRaises(QueryTooSlow):
                self.db.export_csv("SELECT 1", [], self.path)
            self.assertFalse(os.path.exists(self.path))
            with self.assertRaises(QueryTooSlow) as ctx:
                self.db.export_csv("SELECT 1", [], self.path)
        self.assertIn("không chạy lại", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
