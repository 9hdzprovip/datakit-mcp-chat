"""Keep the dependency direction: scripts -> ads, datakit -> common. ads and datakit never import each other."""

import ast
import unittest

from common.settings import ROOT

ALLOWED = {
    "common": set(),
    "ads": {"common"},
    "datakit": {"common"},
    "scripts": {"ads", "common", "datakit"},
}


def imported_packages(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield node.module.split(".")[0]


class DependencyTest(unittest.TestCase):
    def test_packages_only_import_what_they_may(self):
        for package, allowed in ALLOWED.items():
            forbidden = set(ALLOWED) - allowed - {package}
            for path in (ROOT / package).rglob("*.py"):
                bad = forbidden & set(imported_packages(path))
                self.assertFalse(bad, f"{path.relative_to(ROOT)} must not import {sorted(bad)}")

    def test_mcp_server_does_not_need_the_crawler(self):
        """The ads image contains ads/mcp_server without ads/crawler (see its Dockerfile)."""
        for path in (ROOT / "ads" / "mcp_server").rglob("*.py"):
            self.assertNotIn("ads.crawler", path.read_text(encoding="utf-8"), path.name)

    def test_no_sys_path_patches(self):
        for package in ALLOWED:
            for path in (ROOT / package).rglob("*.py"):
                self.assertNotIn("sys.path", path.read_text(encoding="utf-8"), path.name)


if __name__ == "__main__":
    unittest.main()
