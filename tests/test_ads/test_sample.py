"""How creatives are chosen for the sample data (scripts/ads/make_sample.py); no database needed."""

import unittest

from scripts.ads.make_sample import keep


class KeepTest(unittest.TestCase):
    def test_choice_is_stable(self):
        # crc32 is the same on every machine: rebuilding gives the same sample.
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
