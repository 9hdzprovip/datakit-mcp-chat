"""Kiểm thử phần chấm của datakit eval (không gọi LibreChat hay mô hình)."""

import json
import unittest

from datakit import evaluate as ev
from datakit import spec

M = spec.load_model("thelook")


def call(tool="query", output=None, **args):
    return {"tool": tool, "args": args, "output": json.dumps(output) if output is not None else None}


class GradeTest(unittest.TestCase):
    def test_measures_subset_and_group_by_set(self):
        exp = {"tool": "query", "measures": ["revenue"], "group_by": ["category"]}
        self.assertTrue(ev.grade(M, [call(measures=["revenue", "profit"], group_by=["category"])], exp))
        self.assertFalse(ev.grade(M, [call(measures=["profit"], group_by=["category"])], exp))
        self.assertFalse(ev.grade(M, [call(measures=["revenue"], group_by=["category", "brand"])], exp))

    def test_default_grain_is_equivalent(self):
        exp = {"tool": "query", "measures": ["orders"], "group_by": ["order_date:month"]}
        self.assertTrue(ev.grade(M, [call(measures=["orders"], group_by=["order_date"])], exp))
        self.assertFalse(ev.grade(M, [call(measures=["orders"], group_by=["order_date:week"])], exp))

    def test_filters_value_case_and_extra_filter(self):
        exp = {"tool": "query", "measures": ["customers"], "filters": [{"dimension": "country", "value": "Brasil"}]}
        ok = call(measures=["customers"], filters=[{"dimension": "country", "op": "eq", "value": "brasil"}])
        self.assertTrue(ev.grade(M, [ok], exp))
        as_list = call(measures=["customers"], filters=[{"dimension": "country", "op": "in", "value": ["Brasil"]}])
        self.assertTrue(ev.grade(M, [as_list], exp))
        extra = call(measures=["customers"], filters=[{"dimension": "country", "op": "eq", "value": "Brasil"},
                                                      {"dimension": "gender", "op": "eq", "value": "F"}])
        self.assertFalse(ev.grade(M, [extra], exp), "lọc thêm giới tính làm đổi nghĩa câu hỏi")

    def test_group_by_dimension_counts_as_single_value_filter(self):
        """Nhóm theo kênh rồi đọc dòng Facebook cũng trả lời đúng câu "lượt mua từ Facebook"."""
        exp = {"tool": "query", "measures": ["purchase_events"],
               "filters": [{"dimension": "visit_traffic_source", "value": "Facebook"}]}
        self.assertTrue(ev.grade(M, [call(measures=["purchase_events"], group_by=["visit_traffic_source"])], exp))
        self.assertFalse(ev.grade(M, [call(measures=["purchase_events"], group_by=["browser"])], exp))
        exp_grouped = dict(exp, group_by=["browser"])     # expect có group_by riêng thì vẫn phải có bộ lọc
        self.assertFalse(ev.grade(M, [call(measures=["purchase_events"], group_by=["visit_traffic_source"])],
                                  exp_grouped))

    def test_date_range_equivalent_forms(self):
        exp = {"tool": "query", "measures": ["revenue"], "group_by": ["order_date:month"],
               "date_range": {"dimension": "order_date", "from": "2025-01-01", "to": "2025-12-31"}}
        a = call(measures=["revenue"], group_by=["order_date:month"],
                 filters=[{"dimension": "order_date", "op": "gte", "value": "2025-01-01"},
                          {"dimension": "order_date", "op": "lt", "value": "2026-01-01"}])
        self.assertTrue(ev.grade(M, [a], exp))
        b = call(measures=["revenue"], group_by=["order_date:month"],
                 filters=[{"dimension": "order_date", "op": "gte", "value": "2025-01-01"}])
        self.assertFalse(ev.grade(M, [b], exp))

    def test_any_and_none_ok(self):
        exp = {"none_ok": True, "any": [{"tool": "describe"}]}
        self.assertTrue(ev.grade(M, [], exp))
        self.assertTrue(ev.grade(M, [call("describe")], exp))
        self.assertFalse(ev.grade(M, [], {"tool": "query", "measures": ["orders"]}))

    def test_records_entity(self):
        exp = {"tool": "records", "entity": "orders", "filters": [{"dimension": "order_status", "value": "Returned"}]}
        self.assertTrue(ev.grade(M, [call("records", entity="orders", filters=[
            {"dimension": "order_status", "op": "eq", "value": "Returned"}])], exp))
        self.assertFalse(ev.grade(M, [call("records", entity="order_items", filters=[
            {"dimension": "order_status", "op": "eq", "value": "Returned"}])], exp))

    def test_example_files_parse(self):
        q = spec.read_yaml(spec.dataset_dir("thelook") / "questions.yaml")
        self.assertTrue(q["main"] and q["holdout"])
        self.assertFalse(set(q["main"]) & set(q["holdout"]))
        for case in [*q["main"].values(), *q["holdout"].values()]:
            for option in case["expect"].get("any") or [case["expect"]]:
                for name in option.get("measures", []):
                    self.assertIn(name, M.measures)
                for g in option.get("group_by", []):
                    self.assertIn(g.split(":")[0], M.dimensions)
                for f in option.get("filters", []):
                    self.assertIn(f["dimension"], M.dimensions)


class ClipTest(unittest.TestCase):
    def test_tool_output_is_kept_and_clipped(self):
        self.assertIsNone(ev._clip(None))
        self.assertEqual(ev._clip({"rows": [1]}), '{"rows": [1]}')
        long = ev._clip("x" * 5000)
        self.assertTrue(long.startswith("x" * 4000) and long.endswith("(cắt, dài 5000 ký tự)"))


class NumberTest(unittest.TestCase):
    def test_parse_formats(self):
        for text, value in [("8.128.346,70", 8128346.7), ("8,128,346.70", 8128346.7), ("4,22", 4.22),
                            ("125.212", 125212), ("12,5", 12.5), ("8 128 346", 8128346)]:
            with self.subTest(text=text):
                self.assertAlmostEqual(ev.parse_number(text), value)

    def test_answer_numbers_skip_years_and_small(self):
        found = ev.answer_numbers("Năm 2024 doanh thu 8.128.346,70 USD, 26 danh mục, tăng 4,22 triệu")
        self.assertEqual([(raw, scaled) for raw, _, scaled in found], [("8.128.346,70", False), ("4,22 triệu", True)])

    def test_unverified_numbers(self):
        calls = [call(output={"rows": [{"revenue": 8128346.7, "profit": 4222310.85}], "page": {"total": 26}})]
        self.assertEqual(ev.unverified_numbers("Doanh thu 8.128.346,70, lãi 4,22 triệu", calls), [])
        self.assertEqual(ev.unverified_numbers("Doanh thu 9.000.000", calls), ["9.000.000"])


if __name__ == "__main__":
    unittest.main()
