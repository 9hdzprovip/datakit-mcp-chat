"""Kiểm thử hook .claude/hooks/guard.py (luật ép bằng máy). Không cần database/BigQuery."""

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("guard", ROOT / ".claude" / "hooks" / "guard.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def decision(command):
    out = guard.check_bash(command)
    return out["hookSpecificOutput"]["permissionDecision"] if out else "allow"


class BashTest(unittest.TestCase):
    def test_paid_bigquery_needs_approval(self):
        self.assertEqual(decision("python -m datakit snapshot x --execute"), "ask")
        self.assertEqual(decision("cd x && python scripts/crawl.py --snapshot --execute"), "ask")
        self.assertEqual(decision("bq query 'select 1'"), "ask")
        self.assertEqual(decision("bq query --dry_run 'select 1'"), "allow")

    def test_secrets_never_staged(self):
        self.assertEqual(decision("git add .env datakit/"), "deny")
        self.assertEqual(decision("git add librechat/.env.test"), "deny")
        self.assertEqual(decision("git add .env.example"), "allow")
        self.assertEqual(decision("git status && git add datakit/ tests/"), "allow")

    def test_docker_volume_deletion_needs_approval(self):
        self.assertEqual(decision("docker compose --profile chat down -v"), "ask")
        self.assertEqual(decision("docker compose down --volumes"), "ask")
        self.assertEqual(decision("docker volume rm 2026-hn-leducchinh_postgres_data"), "ask")
        self.assertEqual(decision("docker system prune -a --volumes"), "ask")
        self.assertEqual(decision("docker compose --profile chat up -d --build thelook-mcp"), "allow")
        self.assertEqual(decision("docker compose down"), "allow")
        self.assertEqual(decision("docker volume ls"), "allow")

    def test_text_is_not_a_command(self):
        """Chặn nhầm đã gặp thật: nội dung heredoc/chuỗi nhắc tới `git add .env` hay --execute không phải lệnh."""
        self.assertEqual(decision("cat > x.md <<'EOF'\nhook chặn `git add` file `.env`, dùng --execute\nEOF\nls"),
                         "allow")
        self.assertEqual(decision("git commit -m 'không commit .env, không --execute'"), "allow")
        self.assertEqual(decision('echo "chuỗi có --execute bên trong"'), "allow")


class EditTest(unittest.TestCase):
    def test_ads_code_and_env_need_approval(self):
        self.assertEqual(guard.check_edit(str(ROOT / "crawler" / "load.py"))["hookSpecificOutput"]
                         ["permissionDecision"], "ask")
        self.assertIsNotNone(guard.check_edit(str(ROOT / "mcp_server" / "ads" / "x.py")))
        self.assertIsNotNone(guard.check_edit(str(ROOT / "librechat" / ".env")))
        self.assertIsNone(guard.check_edit(str(ROOT / "datasets" / "thelook" / "model.yaml")))
        self.assertIsNone(guard.check_edit(str(ROOT / ".env.example")))


if __name__ == "__main__":
    unittest.main()
