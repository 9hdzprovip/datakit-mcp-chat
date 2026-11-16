"""Lưu cuộc chat và dự án ra file JSON (gitignored), chỉ chạy local, một người dùng.

- Cuộc chat: data/chats/<id>.json, có `project_id` nếu nằm trong một dự án.
- Dự án: data/projects/<id>.json gồm tên và hướng dẫn riêng gửi kèm cho model trong mọi chat của dự án.
"""

import json
import re
import uuid
from datetime import datetime

from chat_app.config import CHATS_DIR, PROJECTS_DIR

TITLE_LENGTH = 60
_CHAT_ID = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{6}$")
_PROJECT_ID = re.compile(r"^p-[0-9]{8}-[0-9]{6}-[0-9a-f]{6}$")


def _stamp():
    return datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


# --- Cuộc chat ------------------------------------------------------------------------------

def new_id():
    return _stamp()


def _chat_path(chat_id):
    if not _CHAT_ID.match(chat_id or ""):  # chặn đường dẫn lạ (vd. '../')
        raise ValueError(f"Mã cuộc chat không hợp lệ: {chat_id!r}")
    return CHATS_DIR / f"{chat_id}.json"


def title_of(turns):
    first = next((t["text"] for t in turns if t["role"] == "user"), "Cuộc chat mới")
    first = " ".join(first.split())
    return first if len(first) <= TITLE_LENGTH else first[:TITLE_LENGTH - 1] + "…"


def save(chat_id, turns, messages, project_id=None):
    path = _chat_path(chat_id)
    old = _read(path) or {}
    _write(path, {"id": chat_id, "title": title_of(turns), "project_id": project_id,
                  "created": old.get("created", _now()), "updated": _now(), "turns": turns, "history": messages})


def load(chat_id):
    """(turns, history, project_id) của một cuộc chat."""
    data = _read(_chat_path(chat_id)) or {}
    return data.get("turns", []), data.get("history", []), data.get("project_id")


def delete(chat_id):
    _chat_path(chat_id).unlink(missing_ok=True)


def move(chat_id, project_id):
    """Chuyển cuộc chat vào dự án (hoặc ra ngoài nếu project_id=None)."""
    path = _chat_path(chat_id)
    data = _read(path)
    if data is not None:
        data["project_id"] = project_id
        _write(path, data)


ALL = object()


def recent(limit=50, project_id=ALL):
    """Cuộc chat mới sửa gần nhất: [{id, title, project_id, updated}]. project_id=None: chat ngoài dự án."""
    if not CHATS_DIR.exists():
        return []
    items = []
    for path in CHATS_DIR.glob("*.json"):
        if not _CHAT_ID.match(path.stem):
            continue
        data = _read(path)
        if data is None or (project_id is not ALL and data.get("project_id") != project_id):
            continue
        updated = data.get("updated")
        items.append({"id": path.stem, "title": data.get("title") or title_of(data.get("turns", [])),
                      "project_id": data.get("project_id"),
                      "updated": datetime.fromisoformat(updated) if updated
                      else datetime.fromtimestamp(path.stat().st_mtime)})
    return sorted(items, key=lambda c: c["updated"], reverse=True)[:limit]


def group_label(updated, today=None):
    """Nhóm hiển thị trong thanh bên: Hôm nay / Hôm qua / 7 ngày qua / Cũ hơn."""
    days = ((today or datetime.now()).date() - updated.date()).days
    if days <= 0:
        return "Hôm nay"
    if days == 1:
        return "Hôm qua"
    if days < 7:
        return "7 ngày qua"
    return "Cũ hơn"


# --- Dự án ----------------------------------------------------------------------------------

def _project_path(project_id):
    if not _PROJECT_ID.match(project_id or ""):
        raise ValueError(f"Mã dự án không hợp lệ: {project_id!r}")
    return PROJECTS_DIR / f"{project_id}.json"


def save_project(name, instructions="", project_id=None):
    """Tạo dự án mới (project_id=None) hoặc sửa dự án có sẵn; trả project_id."""
    name = " ".join((name or "").split())
    if not name:
        raise ValueError("Tên dự án không được để trống.")
    project_id = project_id or "p-" + _stamp()
    path = _project_path(project_id)
    old = _read(path) or {}
    _write(path, {"id": project_id, "name": name[:60], "instructions": (instructions or "").strip(),
                  "created": old.get("created", _now()), "updated": _now()})
    return project_id


def load_project(project_id):
    if not project_id:
        return None
    try:
        return _read(_project_path(project_id))
    except ValueError:
        return None


def projects():
    """Mọi dự án, mới tạo trước."""
    if not PROJECTS_DIR.exists():
        return []
    items = [_read(p) for p in PROJECTS_DIR.glob("p-*.json") if _PROJECT_ID.match(p.stem)]
    return sorted((p for p in items if p), key=lambda p: p.get("created", ""), reverse=True)


def delete_project(project_id, delete_chats=False):
    """Xóa dự án; các cuộc chat bên trong bị xóa theo hoặc chuyển ra ngoài dự án."""
    for chat in recent(limit=10_000, project_id=project_id):
        delete(chat["id"]) if delete_chats else move(chat["id"], None)
    _project_path(project_id).unlink(missing_ok=True)
