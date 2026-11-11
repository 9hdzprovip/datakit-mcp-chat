"""Kiểm thử phần lọc và biến đổi của crawler; không cần BigQuery hay PostgreSQL.

Chạy: python -m unittest discover -s tests
"""

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crawler.transform import DataConflict, extract, parse_date  # noqa: E402

START, END = date(2026, 10, 1), date(2026, 10, 31)


def region(code, first="2026-10-05", last="2026-10-20", **extra):
    return {"region_code": code, "first_shown": first, "last_shown": last,
            "times_shown_lower_bound": 10, "times_shown_upper_bound": 20, **extra}


def row(creative="CR1", advertiser="AR1", regions=(), **extra):
    return {"creative_id": creative, "advertiser_id": advertiser,
            "advertiser_disclosed_name": "Ten A", "ad_format_type": "TEXT",
            "region_stats": list(regions), **extra}


class ParseDateTest(unittest.TestCase):
    def test_valid_and_invalid(self):
        self.assertEqual(parse_date("2026-10-01"), date(2026, 10, 1))
        self.assertIsNone(parse_date("2026-13-01"))
        self.assertIsNone(parse_date(None))
        self.assertIsNone(parse_date(""))


class ExtractTest(unittest.TestCase):
    def test_keeps_only_wanted_regions(self):
        data = extract([row(regions=[region("DE"), region("IT"), region("EEA")])], ["DE", "FR"], START, END)
        self.assertEqual(list(data.regions), [("CR1", "DE")])

    def test_period_overlap_includes_boundaries(self):
        rows = [row("C1", regions=[region("DE", "2026-09-01", "2026-10-01")]),   # chạm ngày đầu
                row("C2", regions=[region("DE", "2026-10-31", "2026-11-30")]),   # chạm ngày cuối
                row("C3", regions=[region("DE", "2026-09-01", "2026-09-30")]),   # trước kỳ
                row("C4", regions=[region("DE", "2026-11-01", "2026-11-05")])]   # sau kỳ
        data = extract(rows, ["DE"], START, END)
        self.assertEqual(sorted(c for c, _ in data.regions), ["C1", "C2"])
        self.assertEqual(data.stats["outside_period"], 2)

    def test_invalid_main_date_is_counted_and_skipped(self):
        data = extract([row(regions=[region("DE", first="bad")])], ["DE"], START, END)
        self.assertEqual(data.regions, {})
        self.assertEqual(data.stats["invalid_main_dates"], 1)
        self.assertEqual(data.stats["rows_invalid"], 1)

    def test_invalid_optional_date_becomes_null(self):
        data = extract([row(regions=[region("DE", times_shown_start_date="xx")])], ["DE"], START, END)
        values = data.regions[("CR1", "DE")]
        self.assertIsNone(values[2])
        self.assertEqual(data.stats["invalid_optional_dates"], 1)

    def test_creative_without_scope_regions_is_not_loaded(self):
        data = extract([row(regions=[region("IT")])], ["DE"], START, END)
        self.assertEqual((data.advertisers, data.creatives), ({}, {}))

    def test_identical_duplicates_are_merged(self):
        data = extract([row(regions=[region("DE")]), row(regions=[region("DE")])], ["DE"], START, END)
        self.assertEqual(len(data.regions), 1)
        self.assertEqual(data.stats["duplicate_identical_regions"], 1)

    def test_conflicting_duplicates_stop(self):
        rows = [row(regions=[region("DE")]), row(regions=[region("DE", last="2026-10-25")])]
        with self.assertRaises(DataConflict):
            extract(rows, ["DE"], START, END)

    def test_creative_with_two_advertisers_stops(self):
        rows = [row(advertiser="AR1", regions=[region("DE")]), row(advertiser="AR2", regions=[region("FR")])]
        with self.assertRaises(DataConflict):
            extract(rows, ["DE", "FR"], START, END)


if __name__ == "__main__":
    unittest.main()
