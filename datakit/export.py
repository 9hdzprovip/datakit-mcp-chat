"""File CSV của tool export: chỗ để file, tên file, link tải, dọn file cũ.

Mỗi container MCP phục vụ file của mình qua GET /exports/<tên> trên cùng cổng (server.py). Link dùng được trên máy
chạy Docker (cổng chỉ mở cho 127.0.0.1, xem compose.yaml); DATAKIT_EXPORT_BASE_URL đặt theo cổng máy của từng server.
"""

import os
import re
import secrets
import tempfile
import time
from pathlib import Path

MAX_EXPORT_ROWS = 1_000_000   # giới hạn dòng của Excel là 1.048.576
EXPORT_TTL_HOURS = 24         # file cũ hơn bị xóa ở lần xuất sau, link hết hạn

EXPORT_DIR = Path(os.environ.get("DATAKIT_EXPORT_DIR") or Path(tempfile.gettempdir()) / "datakit_exports")
_NAME = re.compile(r"^[a-z0-9_]+_\d{8}-\d{6}_[0-9a-f]{16}\.csv$")


def base_url():
    return os.environ.get("DATAKIT_EXPORT_BASE_URL", "http://localhost:8000").rstrip("/")


def _expired(path):
    return time.time() - path.stat().st_mtime > EXPORT_TTL_HOURS * 3600


def clean_old():
    for path in EXPORT_DIR.glob("*.csv"):
        try:
            if _expired(path):
                path.unlink()
        except OSError:
            pass  # file đang được tải hoặc vừa bị xóa: bỏ qua, lần sau dọn


def new_path(dataset, label):
    """Đường dẫn cho file mới: <dataset>_<nhãn>_<thời điểm>_<16 ký tự ngẫu nhiên>.csv (khó đoán)."""
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    clean_old()
    stem = re.sub(r"[^a-z0-9_]+", "_", f"{dataset}_{label}".lower()).strip("_")[:80]
    return EXPORT_DIR / f"{stem}_{time.strftime('%Y%m%d-%H%M%S')}_{secrets.token_hex(8)}.csv"


def url_for(path):
    return f"{base_url()}/exports/{path.name}"


def find(name):
    """Đường dẫn file cho route tải về; None nếu tên lạ (chống đọc file khác), không có hoặc đã hết hạn."""
    if not _NAME.match(name):
        return None
    path = EXPORT_DIR / name
    if not path.is_file() or _expired(path):
        return None
    return path
