"""Hook của Claude Code cho repo này: biến các luật "kiểm được bằng máy" trong .claude/rules/ thành chặn thật.

Đọc JSON sự kiện từ stdin (PreToolUse / PostToolUse), in JSON quyết định ra stdout. Chỉ dùng thư viện chuẩn,
riêng bước chạy test thì gọi Python của .venv. Chạy tay để thử:
    echo '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":"x --execute"}}' | python guard.py

Luật (lý do ghi ở .claude/rules/):
- Bash có `--execute` hoặc `bq query` (không --dry_run) → hỏi người (query BigQuery tính tiền).
- `git add`/`git commit` đụng tới file .env (trừ .env.example) → chặn hẳn.
- Lệnh Docker xóa volume (`compose down -v`, `volume rm/prune`, `system prune --volumes`) → hỏi người (mất dữ liệu).
- Sửa file trong mcp_server/ hoặc crawler/ (code ads) → hỏi người.
- Sửa/ghi file .env → hỏi người.
- Sau khi sửa datakit/*.py → chạy test "lõi không nhắc tên dataset"; lỗi thì báo lại cho Claude.
"""

import json
import os
import re
import subprocess
import sys

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LEAK_TEST = "tests.test_datakit_spec.TheLookTest.test_core_does_not_mention_thelook"


def rel(path):
    """Đường dẫn tương đối so với gốc repo, dấu '/', chữ thường (Windows không phân biệt hoa thường)."""
    try:
        path = os.path.relpath(path, ROOT)
    except ValueError:          # khác ổ đĩa
        pass
    return path.replace("\\", "/").lower()


def is_env_file(path):
    name = rel(path).rsplit("/", 1)[-1]
    return name.startswith(".env") and name != ".env.example"


def pre_decision(decision, reason):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                   "permissionDecisionReason": reason}}


HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?\n\s*\2\s*(\n|$)", re.S)
QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")


def segments(command):
    """Các lệnh con thật của một dòng Bash: bỏ nội dung heredoc (văn bản ghi ra file, không phải lệnh) rồi tách
    theo ; && || | và xuống dòng. Chuỗi trong ngoặc giữ nguyên để còn thấy tên file."""
    command = HEREDOC.sub("\n", command)
    return [s.strip() for s in re.split(r"\n|;|&&|\|\||\|", command) if s.strip()]


def words(segment):
    return [w.strip("'\"") for w in segment.split()]


def deletes_docker_volume(w):
    if w[:1] != ["docker"]:
        return False
    rest = w[1:]
    if rest[:1] == ["compose"] and "down" in rest and ("-v" in rest or "--volumes" in rest):
        return True
    if rest[:1] == ["volume"] and len(rest) > 1 and rest[1] in ("rm", "prune"):
        return True
    return rest[:2] == ["system", "prune"] and "--volumes" in rest


def check_bash(command):
    for seg in segments(command):
        bare = QUOTED.sub("''", seg)            # cờ nằm trong chuỗi (vd. echo "--execute") không phải cờ thật
        if re.search(r"(^|\s)--execute\b", bare) or (re.search(r"\bbq\s+query\b", bare) and "--dry_run" not in bare):
            return pre_decision("ask", "Lệnh này chạy query BigQuery TÍNH TIỀN (luật cost-safety). Chỉ đồng ý khi đã "
                                       "xem dry run/estimate và người dùng đã duyệt số GB.")
        w = words(seg)
        if deletes_docker_volume(w):
            return pre_decision("ask", "Lệnh này XÓA volume Docker (dữ liệu PostgreSQL/LibreChat; nạp lại mất hàng giờ — "
                                       "luật docker-local). Chỉ đồng ý khi người dùng yêu cầu rõ.")
        if w[:1] == ["git"] and "add" in w[1:3]:
            for token in w[2:]:
                if is_env_file(token):
                    return pre_decision("deny", f"Không được đưa {token} vào git (chứa mật khẩu/khóa API).")
    if any(words(s)[:1] == ["git"] and "commit" in words(s)[1:3] for s in segments(command)):
        staged = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=ROOT, capture_output=True,
                                text=True).stdout.split()
        bad = [f for f in staged if is_env_file(f)]
        if bad:
            return pre_decision("deny", f"Đang staged file bí mật {bad}; bỏ ra bằng `git restore --staged` rồi commit lại.")
    return None


def check_edit(path):
    p = rel(path)
    if p.startswith(("mcp_server/", "crawler/")):
        return pre_decision("ask", f"{p} là code chatbot ads (luật: việc datakit không đụng code ads). Chỉ đồng ý "
                                   "nếu người dùng yêu cầu sửa ads.")
    if is_env_file(path):
        return pre_decision("ask", f"{p} chứa mật khẩu/khóa API; chỉ sửa khi người dùng yêu cầu.")
    return None


def after_edit(path):
    p = rel(path)
    if not (p.startswith("datakit/") and p.endswith(".py")):
        return None
    run = subprocess.run([sys.executable, "-m", "unittest", LEAK_TEST], cwd=ROOT, capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    if run.returncode == 0:
        return None
    detail = re.findall(r"(datakit[\\/]\S+ nhắc tới \[[^\]]*\])", run.stderr) or run.stderr.splitlines()[-5:]
    return {"decision": "block",
            "reason": "Lõi datakit/ vừa nhắc tới tên bảng/cột/measure của một dataset cụ thể (luật datakit-core): "
                      + " | ".join(detail) + ". Thay bằng ví dụ chung chung."}


def main():
    event = json.load(sys.stdin)
    name, tool_input = event.get("tool_name"), event.get("tool_input") or {}
    out = None
    if event.get("hook_event_name") == "PreToolUse":
        if name == "Bash":
            out = check_bash(tool_input.get("command", ""))
        elif name in ("Edit", "Write", "NotebookEdit"):
            out = check_edit(tool_input.get("file_path", ""))
    elif event.get("hook_event_name") == "PostToolUse" and name in ("Edit", "Write"):
        out = after_edit(tool_input.get("file_path", ""))
    if out:
        print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
