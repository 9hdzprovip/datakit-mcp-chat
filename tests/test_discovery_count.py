"""Bảng tổng hợp trong datasets/*/discovery.md phải khớp số đếm từ bảng từng câu (issue #34, lỗi 8)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import discovery_count  # noqa: E402

SAMPLE = """# x

| Loại | Nghĩa | Số câu |
|---|---|---|
| A | được | 2 |
| A* | tự tính | 1 |
| C | thiếu engine | 1 |

## Từng câu

| ID | Câu hỏi | Loại | Lời gọi |
|---|---|---|---|
| D01 | a | A | x |
| D02 | b | **A*** | x |
| D03 | c | A | x |
| D04 | d | **C** + D | x |

## Sau khi lấp

| ID | Trước | Sau | Lời gọi |
|---|---|---|---|
| D04 | C | A | x |
"""


class DiscoveryCountTest(unittest.TestCase):
    def test_parse_counts_detail_table_only(self):
        summary, counted = discovery_count.parse(SAMPLE)
        self.assertEqual(summary, {"A": 2, "A*": 1, "C": 1})
        self.assertEqual(counted, {"A": 2, "A*": 1, "C": 1})

    def test_mismatch_is_reported(self):
        summary, counted = discovery_count.parse(SAMPLE.replace("| A | được | 2 |", "| A | được | 3 |"))
        self.assertNotEqual(summary["A"], counted["A"])

    def test_committed_discovery_files_match(self):
        paths = sorted((ROOT / "datasets").glob("*/discovery.md"))
        problems = [p for path in paths for p in discovery_count.check(path)]
        self.assertEqual(problems, [], "\n".join(problems))


if __name__ == "__main__":
    unittest.main()
