"""Cấu hình kết nối PostgreSQL: đọc từ biến môi trường, bổ sung từ file .env."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BQ_PROJECT = "bigquery-learning-513215"
BQ_TABLE = "bigquery-public-data.google_ads_transparency_center.creative_stats"


def load_env(path=ROOT / ".env"):
    """Nạp .env vào môi trường; biến đã có sẵn trong môi trường được ưu tiên."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def pg_conninfo():
    """Tham số kết nối psycopg. Không bao giờ in mật khẩu."""
    load_env()
    missing = [k for k in ("PGDATABASE", "PGUSER", "PGPASSWORD") if not os.environ.get(k)]
    if missing:
        raise RuntimeError("Thiếu biến môi trường: " + ", ".join(missing) + " (đặt trong .env)")
    return {
        "host": os.environ.get("PGHOST", "127.0.0.1"),
        "port": int(os.environ.get("PGPORT", "5432")),
        "dbname": os.environ["PGDATABASE"],
        "user": os.environ["PGUSER"],
        "password": os.environ["PGPASSWORD"],
        "connect_timeout": 10,
    }
