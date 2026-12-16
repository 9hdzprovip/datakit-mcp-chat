"""Chạy SQL chỉ đọc trên database quảng cáo (schema public), in kết quả ra màn hình.

Phiên read-only (ghi/xóa bị PostgreSQL từ chối) và có giới hạn thời gian. Dùng để viết đáp án độc lập cho bộ câu
đánh giá chatbot ads (agent eval-writer): câu trên 3 bảng gốc có thể mất vài phút, nên timeout mặc định 600 giây.

  python scripts/ads_sql.py "SELECT COUNT(*) FROM advertisers"
  python scripts/ads_sql.py "SELECT ...; SELECT ..." --limit 20 --timeout 300
"""

import argparse
import sys
import time
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crawler.settings import pg_conninfo  # noqa: E402


def readonly_conninfo(timeout):
    info = pg_conninfo()
    info["options"] = (f"-c default_transaction_read_only=on -c statement_timeout={int(timeout * 1000)} "
                       "-c lock_timeout=5000 -c TimeZone=UTC")
    return info


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("query", help="một hoặc nhiều câu SELECT, cách nhau bằng ';'")
    parser.add_argument("--limit", type=int, default=50, help="số dòng in tối đa mỗi câu")
    parser.add_argument("--timeout", type=int, default=600, help="giây tối đa mỗi câu")
    args = parser.parse_args()
    with psycopg.connect(**readonly_conninfo(args.timeout)) as conn:
        conn.execute("SET work_mem = '256MB'")
        for sql in [s for s in args.query.split(";") if s.strip()]:
            started = time.monotonic()
            cur = conn.execute(sql)
            cols = [d.name for d in cur.description or []]
            rows = cur.fetchmany(args.limit + 1)
            print("-- " + " ".join(sql.split())[:160] + f"  ({time.monotonic() - started:.1f} s)")
            print(" | ".join(cols))
            for r in rows[:args.limit]:
                print(" | ".join("NULL" if v is None else str(v) for v in r))
            if len(rows) > args.limit:
                print(f"... (cắt ở {args.limit} dòng)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
