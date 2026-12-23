"""The hook .claude/hooks/guard.py (machine-enforced rules). Needs neither a database nor BigQuery."""

import importlib.util
import unittest

from common.settings import ROOT

spec = importlib.util.spec_from_file_location("guard", ROOT / ".claude" / "hooks" / "guard.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def decision(command):
    out = guard.check_bash(command)
    return out["hookSpecificOutput"]["permissionDecision"] if out else "allow"


class BashTest(unittest.TestCase):
    def test_paid_bigquery_needs_approval(self):
        self.assertEqual(decision("python -m datakit snapshot x --execute"), "ask")
        self.assertEqual(decision("cd x && python -m scripts.ads.crawl --snapshot --execute"), "ask")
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
        """Real false alarms: a heredoc or string mentioning `git add .env` or --execute is not a command."""
        self.assertEqual(decision("cat > x.md <<'EOF'\nhook chặn `git add` file `.env`, dùng --execute\nEOF\nls"),
                         "allow")
        self.assertEqual(decision("git commit -m 'không commit .env, không --execute'"), "allow")
        self.assertEqual(decision('echo "chuỗi có --execute bên trong"'), "allow")


class EditTest(unittest.TestCase):
    def test_ads_code_and_env_need_approval(self):
        self.assertEqual(guard.check_edit(str(ROOT / "ads" / "crawler" / "load.py"))["hookSpecificOutput"]
                         ["permissionDecision"], "ask")
        self.assertIsNotNone(guard.check_edit(str(ROOT / "ads" / "mcp_server" / "x.py")))
        self.assertIsNotNone(guard.check_edit(str(ROOT / "librechat" / ".env")))
        self.assertIsNone(guard.check_edit(str(ROOT / "datasets" / "thelook" / "model.yaml")))
        self.assertIsNone(guard.check_edit(str(ROOT / ".env.example")))


if __name__ == "__main__":
    unittest.main()
