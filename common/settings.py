"""Machine settings: repo root, `.env`, PostgreSQL connection, BigQuery billing project."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BQ_PROJECT = "bigquery-learning-513215"     # project that pays for BigQuery jobs, not the one holding the data


def load_env(path=ROOT / ".env"):
    """Load a .env file into the environment; variables that are already set win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def pg_conninfo(prefix="PG"):
    """psycopg connection arguments from <prefix>HOST/PORT/DATABASE/USER/PASSWORD. Never print the password."""
    load_env()
    env = {k: os.environ.get(prefix + k) for k in ("HOST", "PORT", "DATABASE", "USER", "PASSWORD")}
    if prefix != "PG":     # e.g. MCP_PG*: host, port and database fall back to PG*
        for k in ("HOST", "PORT", "DATABASE"):
            env[k] = env[k] or os.environ.get("PG" + k)
    missing = [prefix + k for k in ("DATABASE", "USER", "PASSWORD") if not env[k]]
    if missing:
        raise RuntimeError("Thiếu biến môi trường: " + ", ".join(missing) + " (đặt trong .env)")
    return {"host": env["HOST"] or "127.0.0.1", "port": int(env["PORT"] or 5432), "dbname": env["DATABASE"],
            "user": env["USER"], "password": env["PASSWORD"], "connect_timeout": 10}
