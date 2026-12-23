"""LibreChat client with a fake API: login, test agent, reading answers."""

import unittest
from unittest import mock

from common.librechat import LibreChat


class LibreChatTest(unittest.TestCase):
    def setUp(self):
        self.chat = LibreChat("http://x/", "shop", ["query"], "test")

    def test_login_registers_only_when_asked(self):
        with mock.patch.object(self.chat, "call", side_effect=RuntimeError("404")) as call:
            with self.assertRaises(RuntimeError):
                self.chat.login("a@b.c", "pw")
            self.assertEqual(call.call_count, 1)
        with mock.patch.object(self.chat, "call", side_effect=[RuntimeError("404"), {}, {"token": "t"}]):
            self.chat.login("a@b.c", "pw", register_as="Test")
        self.assertEqual(self.chat.token, "t")

    def test_existing_agent_is_updated(self):
        agents = [{"name": "bot", "id": "1", "tools": [], "model": "old", "provider": "P"}]
        for update_model, expected in ((True, {"tools", "model", "provider"}), (False, {"tools"})):
            with mock.patch.object(self.chat, "call", side_effect=[agents, {}]) as call:
                self.assertEqual(self.chat.agent("bot", "P", "new", "d", update_model=update_model), "1")
            method, path, patch = call.call_args.args
            self.assertEqual((method, path, set(patch)), ("PATCH", "/api/agents/1", expected))

    def test_parse_splits_calls_and_text(self):
        message = {"content": [
            {"type": "tool_call", "tool_call": {"name": "query_mcp_shop", "args": '{"a": 1}', "output": "7"}},
            {"type": "text", "text": {"value": "Bảy"}}]}
        self.assertEqual(self.chat.parse(message), ([{"tool": "query", "args": {"a": 1}, "output": "7"}], "Bảy"))


if __name__ == "__main__":
    unittest.main()
