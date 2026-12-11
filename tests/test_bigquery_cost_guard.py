"""Quét code tìm query BigQuery có thể tính tiền mà không đặt trần byte (issue #34, lỗi 7).

Hook `guard.py` chỉ dò chữ `--execute`/`bq query` trong lệnh shell; script gọi thẳng API thì hook không thấy.
Test này kiểm trong code (đọc AST, không chạy gì):

- mọi `QueryJobConfig(...)` phải là dry run (`dry_run=True`) hoặc có `maximum_bytes_billed=...`;
- nếu config dựng trong hàm bọc nhận `**kwargs` thì mỗi chỗ gọi hàm bọc đó trong cùng file phải thỏa điều trên;
- mọi `<client>.query(sql, ...)` phải truyền `job_config=` (không truyền = không có trần byte).
"""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN_DIRS = ("crawler", "datakit", "scripts", "mcp_server", "chat_app")


def bigquery_files():
    for d in SCAN_DIRS:
        for path in sorted((ROOT / d).rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            if "google.cloud" in text and "bigquery" in text:
                yield path, ast.parse(text, filename=str(path))


def _name(func):
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return None


def _safe_keywords(keywords):
    """Có dry_run=True (hằng) hoặc có maximum_bytes_billed."""
    for kw in keywords:
        if kw.arg == "maximum_bytes_billed":
            return True
        if kw.arg == "dry_run" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
            return True
    return False


def find_problems(tree, rel):
    problems = []
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    def enclosing_function(node):
        while node in parents:
            node = parents[node]
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return node
        return None

    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    for call in calls:
        name = _name(call.func)
        if name == "QueryJobConfig":
            if _safe_keywords(call.keywords):
                continue
            passthrough = any(kw.arg is None for kw in call.keywords)
            wrapper = enclosing_function(call)
            if not (passthrough and wrapper):
                problems.append(f"{rel}:{call.lineno} QueryJobConfig không dry_run=True, không maximum_bytes_billed")
                continue
            # Config dựng qua hàm bọc nhận **kwargs: kiểm từng chỗ gọi hàm bọc.
            uses = [c for c in calls if _name(c.func) == wrapper.name and c is not call]
            if not uses:
                problems.append(f"{rel}:{call.lineno} hàm bọc {wrapper.name} không có chỗ gọi để kiểm")
            for use in uses:
                if not _safe_keywords(use.keywords):
                    problems.append(f"{rel}:{use.lineno} gọi {wrapper.name} không dry_run=True, "
                                    "không maximum_bytes_billed")
        elif name == "query" and isinstance(call.func, ast.Attribute) and call.args:
            if not any(kw.arg == "job_config" for kw in call.keywords):
                problems.append(f"{rel}:{call.lineno} .query(...) không truyền job_config (không có trần byte)")
    return problems


class BigQueryCostGuardTest(unittest.TestCase):
    def test_every_query_is_dry_run_or_capped(self):
        files = list(bigquery_files())
        self.assertTrue(files, "không tìm thấy file nào gọi BigQuery: kiểm lại SCAN_DIRS")
        problems = []
        for path, tree in files:
            problems += find_problems(tree, path.relative_to(ROOT).as_posix())
        self.assertEqual(problems, [], "\n".join(problems))

    def test_detects_uncapped_query(self):
        bad = ast.parse(
            "from google.cloud import bigquery\n"
            "c.query(sql)\n"
            "cfg = bigquery.QueryJobConfig(use_query_cache=False)\n"
            "def mk(**kw):\n    return bigquery.QueryJobConfig(**kw)\n"
            "c.query(sql, job_config=mk(use_query_cache=False))\n"
        )
        problems = find_problems(bad, "x.py")
        self.assertEqual(len(problems), 3, problems)

    def test_accepts_dry_run_and_cap(self):
        good = ast.parse(
            "from google.cloud import bigquery\n"
            "c.query(sql, job_config=bigquery.QueryJobConfig(dry_run=True))\n"
            "c.query(sql, job_config=bigquery.QueryJobConfig(maximum_bytes_billed=10))\n"
            "def mk(**kw):\n    return bigquery.QueryJobConfig(**kw)\n"
            "c.query(sql, job_config=mk(maximum_bytes_billed=10))\n"
        )
        self.assertEqual(find_problems(good, "x.py"), [])


if __name__ == "__main__":
    unittest.main()
