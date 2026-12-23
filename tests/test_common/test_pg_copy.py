"""CSV encoding for COPY: NULL and the empty string must stay different."""

import unittest
from datetime import date

from common.pg_copy import batch_to_csv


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
            ",,,",                              # NULL: empty without quotes -> COPY reads NULL
            '"","2026-10-31","false","0"',      # empty string: quoted -> COPY keeps ''
        ])


if __name__ == "__main__":
    unittest.main()
