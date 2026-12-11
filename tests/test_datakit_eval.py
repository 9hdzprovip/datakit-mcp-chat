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

    def test_filter_redundant_by_scope_is_not_extra(self):
        """Bộ lọc trùng scope của measure được hỏi không đổi nghĩa → không coi là thừa; trái scope thì vẫn thừa."""
        import copy
        raw = copy.deepcopy(spec.read_yaml(spec.dataset_dir("thelook") / "model.yaml"))
        raw["measures"]["revenue"]["scope"] = {"country": "Brasil"}
        m = spec.parse_model(raw)
        exp = {"tool": "query", "measures": ["revenue"], "group_by": []}
        same = call(measures=["revenue", "orders"], filters=[{"dimension": "country", "op": "eq", "value": "Brasil"}])
        self.assertTrue(ev.grade(m, [same], exp))
        other = call(measures=["revenue"], filters=[{"dimension": "country", "op": "eq", "value": "Japan"}])
        self.assertFalse(ev.grade(m, [other], exp))
        self.assertFalse(ev.grade(M, [same], exp), "không khai báo scope thì vẫn là bộ lọc thừa")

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

    def test_any_call(self):
        exp = {"any_call": True}
        self.assertTrue(ev.grade(M, [], exp))
        self.assertTrue(ev.grade(M, [call("query", measures=["orders"])], exp))
        self.assertFalse(ev.grade(M, [call("query", measures=["orders"])], {"none_ok": True, "any": [{"tool": "describe"}]}))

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

    def test_scaled_number_with_one_separator_is_decimal(self):
        """'3,106 tỷ' là 3,106 × 10⁹, không phải 3106 tỷ."""
        self.assertEqual([v for _, v, _ in ev.answer_numbers("tổng 3,106 tỷ USD")], [3.106e9])

    def test_numbers_inside_tool_strings_count(self):
        calls = [call(output={"rows": [{"impressions": "450000-500000", "ads": 12}]})]
        self.assertEqual(ev.unverified_numbers("khoảng 450.000–500.000 lượt", calls), [])


class AnswerSqlTest(unittest.TestCase):
    """answer_sql: mọi giá trị đáp án (tính bằng SQL lúc chấm) phải có trong câu trả lời."""

    def test_numbers_with_rounding_and_scale(self):
        answer = "Tổng chi là 3,47 tỷ USD (3.471.094.000), gồm 1.642.734 quảng cáo."
        self.assertEqual(ev.missing_values(answer, [3471094000, 1642734]), [])
        self.assertEqual(ev.missing_values(answer, [3600000000]), ["3600000000"])

    def test_dates_in_several_formats(self):
        from datetime import date
        d = date(2026, 11, 29)
        for answer in ("tuần cuối bắt đầu 2026-11-29", "tuần 29/11/2026", "Chủ nhật 29/11"):
            with self.subTest(answer=answer):
                self.assertEqual(ev.missing_values(answer, [d]), [])
        self.assertEqual(ev.missing_values("tuần cuối bắt đầu 23/11/2026", [d]), ["2026-11-29"])

    def test_text_case_insensitive_and_nulls_skipped(self):
        self.assertEqual(ev.missing_values("Bang CA đứng đầu", ["ca", None]), [])
        self.assertEqual(ev.missing_values("Bang TX đứng đầu", ["CA"]), ["CA"])


if __name__ == "__main__":
    unittest.main()


class SummarizeTest(unittest.TestCase):
    def test_pass_rate_and_unstable_cases(self):
        rows = [{"run": run, "code": code, "ok": ok} for run, code, ok in [
            (1, "M01", True), (2, "M01", True), (3, "M01", True),
            (1, "M02", True), (2, "M02", False), (3, "M02", True),
            (1, "M03", False), (2, "M03", False), (3, "M03", False)]]
        s = ev.summarize(rows)
        self.assertEqual((s["passed"], s["total"], s["percent"]), (5, 9, 55.6))
        self.assertEqual(s["always_ok"], ["M01"])
        self.assertEqual(s["unstable"], {"M02": "2/3"})
        self.assertEqual(s["always_fail"], ["M03"])

    def test_empty(self):
        self.assertEqual(ev.summarize([])["percent"], 0.0)


class PassedTest(unittest.TestCase):
    def test_tool_path_or_sql_checked(self):
        self.assertTrue(ev.passed(True, True, False))
        self.assertTrue(ev.passed(False, True, True))      # đường gọi khác, số khớp answer_sql
        self.assertFalse(ev.passed(False, True, False))    # không có answer_sql: chấm theo đường gọi
        self.assertFalse(ev.passed(True, False, True))     # số sai thì trượt
        self.assertFalse(ev.passed(False, False, True))
