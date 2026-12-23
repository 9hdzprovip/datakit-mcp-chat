"""CSV files created by the export tools: folder, file names, download links, expiry.

Each MCP container serves its own files through GET /exports/<name> on its MCP port (common/mcp_http.py). Links work on
the machine running Docker, because ports are only published on 127.0.0.1 (compose.yaml).
"""

import os
import re
import secrets
import tempfile
import time
from pathlib import Path

MAX_EXPORT_ROWS = 1_000_000   # Excel stops at 1,048,576 rows
EXPORT_TTL_HOURS = 24         # older files are deleted by the next export and their links expire

_NAME = re.compile(r"^[a-z0-9_]+_\d{8}-\d{6}_[0-9a-f]{16}\.csv$")


def _expired(path):
    return time.time() - path.stat().st_mtime > EXPORT_TTL_HOURS * 3600


class ExportStore:
    """Settings come from <env_prefix>_DIR (default: <temp>/<default_folder>) and <env_prefix>_BASE_URL."""

    def __init__(self, env_prefix, default_folder):
        self.env_prefix = env_prefix
        self.folder = Path(os.environ.get(f"{env_prefix}_DIR") or Path(tempfile.gettempdir()) / default_folder)

    @property
    def base_url(self):
        return os.environ.get(f"{self.env_prefix}_BASE_URL", "http://localhost:8000").rstrip("/")

    def clean_old(self):
        for path in self.folder.glob("*.csv"):
            try:
                if _expired(path):
                    path.unlink()
            except OSError:
                pass  # being downloaded or already gone: the next export cleans it

    def new_path(self, *labels):
        """Path for a new file: <labels>_<timestamp>_<16 random hex digits>.csv, so names cannot be guessed."""
        self.folder.mkdir(parents=True, exist_ok=True)
        self.clean_old()
        stem = re.sub(r"[^a-z0-9_]+", "_", "_".join(labels).lower()).strip("_")[:80]
        return self.folder / f"{stem}_{time.strftime('%Y%m%d-%H%M%S')}_{secrets.token_hex(8)}.csv"

    def url_for(self, path):
        return f"{self.base_url}/exports/{path.name}"

    def find(self, name):
        """File for the download route; None if the name is unexpected (path traversal), missing or expired."""
        if not _NAME.match(name):
            return None
        path = self.folder / name
        if not path.is_file() or _expired(path):
            return None
        return path
