"""Client for the LibreChat API used by the web UI: log in, prepare a test agent, ask, read the answer.

Used to grade the chatbots, so the model gets the same system prompt and MCP tools as a real user.
"""

import json
import time
import urllib.error
import urllib.request
import uuid

NO_PARENT = "00000000-0000-0000-0000-000000000000"
# LibreChat rejects requests without a browser User-Agent (uaParser middleware).
BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130.0 Safari/537.36"


class LibreChat:
    """server: MCP server name in librechat.yaml. tools: names of the MCP tools the test agent may use."""

    def __init__(self, base_url, server, tools, client_name):
        self.base, self.server, self.tools = base_url.rstrip("/"), server, tuple(tools)
        self.user_agent = f"{BROWSER} {client_name}"
        self.suffix = f"_mcp_{server}"
        self.token, self.credentials = None, None

    def call(self, method, path, body=None, retry=True):
        headers = {"User-Agent": self.user_agent, "Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                status, text = response.status, response.read().decode()
        except urllib.error.HTTPError as exc:
            status, text = exc.code, exc.read().decode(errors="replace")
        # The session can expire during a long run (> 10 minutes): log in again and retry once.
        if status == 401 and retry and self.credentials and "expired" in text:
            self.login(**self.credentials)
            return self.call(method, path, body, retry=False)
        if status not in (200, 201):
            raise RuntimeError(f"{method} {path} -> {status}: {text[:300]}")
        return json.loads(text) if text.strip().startswith(("{", "[")) else text

    def login(self, email, password, register_as=None):
        """register_as: display name used to create the account when the login fails (None: do not register)."""
        self.credentials, self.token = {"email": email, "password": password}, None
        try:
            self.token = self.call("POST", "/api/auth/login", self.credentials)["token"]
        except RuntimeError:
            if register_as is None:
                raise
            self.call("POST", "/api/auth/register", {"name": register_as, "username": "",
                                                     "confirm_password": password, **self.credentials})
            self.token = self.call("POST", "/api/auth/login", self.credentials)["token"]

    def agent(self, name, provider, model, description, update_model=True):
        """Find the test agent by name (create it if missing) and give it the current tool list."""
        tools = [f"sys__server__sys{self.suffix}", *(t + self.suffix for t in self.tools)]
        found = self.call("GET", "/api/agents")
        for agent in found.get("data", found) if isinstance(found, dict) else found:
            if agent.get("name") != name:
                continue
            patch = {}
            if sorted(agent.get("tools") or []) != sorted(tools):
                patch["tools"] = tools
            if update_model and (agent.get("model") != model or agent.get("provider") != provider):
                patch.update(model=model, provider=provider)
            if patch:
                self.call("PATCH", f"/api/agents/{agent['id']}", patch)
            return agent["id"]
        return self.call("POST", "/api/agents", {"name": name, "provider": provider, "model": model, "tools": tools,
                                                 "description": description})["id"]

    def ask(self, agent_id, text, conversation_id=None, parent_id=NO_PARENT, timeout=240):
        """Send one question and wait -> (conversation id, saved answer message)."""
        started = self.call("POST", "/api/agents/chat/agents", {
            "text": text, "sender": "User", "isCreatedByUser": True, "endpoint": "agents", "agent_id": agent_id,
            "conversationId": conversation_id, "parentMessageId": parent_id, "messageId": str(uuid.uuid4()),
            "isContinued": False, "isTemporary": False})
        conversation_id = started["conversationId"]
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            time.sleep(1.5)
            if self.call("GET", f"/api/agents/chat/status/{conversation_id}").get("active"):
                continue
            messages = self.call("GET", f"/api/messages/{conversation_id}")
            answers = [m for m in messages if not m.get("isCreatedByUser")]
            # The answer is saved right after the job ends; if it is not there yet, poll again.
            if answers and len(answers) * 2 >= len(messages):
                return conversation_id, max(answers, key=lambda m: m.get("createdAt", ""))
        raise TimeoutError(f"Quá {timeout} giây chưa có câu trả lời (hội thoại {conversation_id})")

    def parse(self, message):
        """Split a saved message -> ([{tool, args, output}], answer text)."""
        calls, texts = [], []
        for part in message.get("content") or []:
            if part.get("type") == "tool_call":
                call = part["tool_call"]
                args = call.get("args") or {}
                calls.append({"tool": call.get("name", "").removesuffix(self.suffix),
                              "args": json.loads(args) if isinstance(args, str) and args.strip() else args or {},
                              "output": call.get("output")})
            elif part.get("type") == "text":
                value = part.get("text")
                texts.append(value.get("value", "") if isinstance(value, dict) else value or "")
        return calls, "\n".join(texts).strip() or (message.get("text") or "")
