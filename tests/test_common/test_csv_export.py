"""Exported CSV files: names, lookup for the download route, expiry."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from common.csv_export import EXPORT_TTL_HOURS, ExportStore

GOOD = "shop_country_20261217-213000_0123456789abcdef.csv"


class ExportStoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        with mock.patch.dict(os.environ, {"DEMO_DIR": tmp.name}):
            self.store = ExportStore("DEMO", "unused")

    def write(self, name):
        (self.folder / name).write_text("a\n", encoding="utf-8")

    def test_new_file_can_be_found_and_linked(self):
        path = self.store.new_path("ads", "creatives", "by", "Ad Format")
        self.assertTrue(path.name.startswith("ads_creatives_by_ad_format_"))
        self.write(path.name)
        self.assertEqual(self.store.find(path.name), path)
        with mock.patch.dict(os.environ, {"DEMO_BASE_URL": "http://localhost:8003/"}):
            self.assertEqual(self.store.url_for(path), f"http://localhost:8003/exports/{path.name}")

    def test_unexpected_names_are_rejected(self):
        self.write(GOOD)
        self.write("secret.csv")
        self.assertIsNotNone(self.store.find(GOOD))
        for bad in ("secret.csv", "../" + GOOD, GOOD.replace(".csv", ".txt"), "Shop_x_20261217-213000_zz.csv"):
            self.assertIsNone(self.store.find(bad), bad)

    def test_expired_files_are_hidden_then_deleted(self):
        self.write(GOOD)
        old = time.time() - (EXPORT_TTL_HOURS + 1) * 3600
        os.utime(self.folder / GOOD, (old, old))
        self.assertIsNone(self.store.find(GOOD))
        self.store.clean_old()
        self.assertFalse((self.folder / GOOD).exists())


if __name__ == "__main__":
    unittest.main()
