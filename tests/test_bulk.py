"""Kiểm thử phần dựng SQL và CSV của luồng nạp đủ; không cần BigQuery hay PostgreSQL.

Chạy: python -m unittest discover -s tests
"""

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crawler.bulk import OK_VIEW, STAGING_DDL, batch_to_csv, conflict_sql, psql_args  # noqa: E402
from crawler.load import CREATIVE_COLS, REGION_COLS, upsert_sql  # noqa: E402
from crawler.snapshot import SNAPSHOT_COLUMNS, scope_name  # noqa: E402


class SnapshotLayoutTest(unittest.TestCase):
    def test_scope_name_encodes_scope(self):
        self.assertEqual(scope_name(["DE", "FR", "ES"], date(2026, 10, 1), date(2026, 10, 31)),
                         "scope_de_fr_es_20261001_20261031")

    def test_staging_has_one_column_per_snapshot_column(self):
        columns = [c.split()[0] for c in STAGING_DDL.split("(", 1)[1].rsplit(")", 1)[0].split(",") if c.strip()]
        self.assertEqual(len(columns), len(SNAPSHOT_COLUMNS))
        self.assertEqual(columns.index("creative_page_url_override"),
                         SNAPSHOT_COLUMNS.index("creative_page_url_override"))

    def test_ok_view_rebuilds_every_target_column(self):
        select_list = OK_VIEW.split(" FROM stg_scope")[0]
        names = {part.strip().split()[-1] for part in select_list.split("SELECT", 2)[-1].split(", ")}
        for column in CREATIVE_COLS + REGION_COLS:
            self.assertIn(column, names)
        self.assertIn("END AS creative_page_url", OK_VIEW)   # URL được tạo lại, không lấy cột override


class PsqlArgsTest(unittest.TestCase):
    INFO = {"host": "127.0.0.1", "port": 5432, "user": "ads_user", "dbname": "ads_local", "password": "x"}

    def test_host_psql_gets_host_and_port_and_no_password(self):
        args = psql_args(["psql"], self.INFO, via_docker=False)
        self.assertEqual(args[:5], ["psql", "-h", "127.0.0.1", "-p", "5432"])
        self.assertEqual(args[-1], r"\copy stg_scope FROM STDIN WITH (FORMAT csv)")
        self.assertNotIn("x", args)   # mật khẩu đi qua biến môi trường, không lộ trên dòng lệnh

    def test_docker_psql_uses_container_socket(self):
        args = psql_args(["docker", "exec", "-i", "dac-postgres", "psql"], self.INFO, via_docker=True)
        self.assertNotIn("-h", args)
        self.assertIn("ON_ERROR_STOP=1", args)


class UpsertSqlTest(unittest.TestCase):
    def test_values_form_updates_non_key_columns(self):
        sql = upsert_sql("advertisers", ("advertiser_id", "advertiser_name"), ("advertiser_id",), True)
        self.assertIn("VALUES (%s, %s)", sql)
        self.assertIn("ON CONFLICT (advertiser_id) DO UPDATE SET advertiser_name = EXCLUDED.advertiser_name", sql)
        self.assertIn("updated_at = NOW()", sql)
        self.assertNotIn("advertiser_id = EXCLUDED", sql)

    def test_regions_have_no_updated_at(self):
        sql = upsert_sql("creative_regions", REGION_COLS, ("creative_id", "region_code"), False,
                         source="SELECT 1")
        self.assertNotIn("updated_at", sql)
        self.assertIn("ON CONFLICT (creative_id, region_code)", sql)

    def test_conflict_sql_groups_by_key_and_compares_other_columns(self):
        sql = conflict_sql(("creative_id", "advertiser_id", "topic"), ("creative_id",))
        self.assertIn("GROUP BY creative_id", sql)
        self.assertIn("ROW(advertiser_id, topic)", sql)


class BatchToCsvTest(unittest.TestCase):
    def test_null_is_unquoted_and_empty_string_is_quoted(self):
        import pyarrow as pa

        batch = pa.record_batch({
            "id": ["CR1", None, ""],
            "day": pa.array([date(2026, 10, 1), None, date(2026, 10, 31)], pa.date32()),
            "ok": [True, None, False],
            "n": pa.array([10, None, 0], pa.int64()),
        })
        self.assertEqual(batch_to_csv(batch).decode("utf-8").splitlines(), [
            '"CR1","2026-10-01","true","10"',
            ",,,",                              # NULL: trống, không ngoặc → COPY hiểu là NULL
            '"","2026-10-31","false","0"',      # chuỗi rỗng: có ngoặc → COPY giữ là ''
        ])


if __name__ == "__main__":
    unittest.main()
