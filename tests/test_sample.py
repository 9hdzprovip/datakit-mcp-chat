"""Kiểm thử cách chọn creative cho dữ liệu mẫu (scripts/make_sample.py); không cần database."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from make_sample import keep  # noqa: E402


class KeepTest(unittest.TestCase):
    def test_choice_is_stable(self):
        # crc32 cố định giữa các máy: mẫu tạo lại phải giống hệt.
        ids = [f"CR{i:020d}" for i in range(5000)]
        self.assertEqual([i for i in ids if keep(i, 10)], [i for i in ids if keep(i, 10)])

    def test_rate_controls_share(self):
        ids = [f"CR{i:020d}" for i in range(20000)]
        share = sum(keep(i, 10) for i in ids) / len(ids)
        self.assertAlmostEqual(share, 0.1, delta=0.02)

    def test_missing_id_is_skipped(self):
        self.assertFalse(keep(None, 1))


if __name__ == "__main__":
    unittest.main()
