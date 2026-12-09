"""Cấu hình máy chạy (không thuộc dataset nào): kết nối PostgreSQL, project trả tiền BigQuery, thư mục dữ liệu."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "datakit"         # snapshot Parquet (gitignored cùng data/)
DEFAULT_BQ_PROJECT = "bigquery-learning-513215"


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


def bq_project():
    """Project trả tiền khi gọi BigQuery (không phải project chứa dữ liệu nguồn)."""
    load_env()
    return os.environ.get("DATAKIT_BQ_PROJECT") or DEFAULT_BQ_PROJECT


def pg_conninfo(prefix="PG"):
    """Tham số kết nối psycopg từ <prefix>HOST/PORT/DATABASE/USER/PASSWORD. Không bao giờ in mật khẩu."""
    load_env()
    env = {k: os.environ.get(prefix + k) for k in ("HOST", "PORT", "DATABASE", "USER", "PASSWORD")}
    if prefix != "PG":     # vd. MCP_PG*: thiếu host/port/database thì dùng chung với PG*
        for k in ("HOST", "PORT", "DATABASE"):
            env[k] = env[k] or os.environ.get("PG" + k)
    missing = [prefix + k for k in ("DATABASE", "USER", "PASSWORD") if not env[k]]
    if missing:
        raise RuntimeError("Thiếu biến môi trường: " + ", ".join(missing) + " (đặt trong .env)")
    return {"host": env["HOST"] or "127.0.0.1", "port": int(env["PORT"] or 5432), "dbname": env["DATABASE"],
            "user": env["USER"], "password": env["PASSWORD"], "connect_timeout": 10}


def readonly_conninfo(dataset, timeout=60):
    """Phiên chỉ đọc trên schema của dataset (lệnh `sql`, đáp án answer_sql khi chấm): ghi/xóa bị PostgreSQL từ chối,
    tên bảng viết trần nhờ search_path."""
    from .load import schema_name

    info = pg_conninfo()
    info["options"] = (f"-c default_transaction_read_only=on -c statement_timeout={int(timeout * 1000)} "
                       f"-c search_path={schema_name(dataset)} -c TimeZone=UTC")
    return info
