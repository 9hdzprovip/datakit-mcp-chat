"""In các khóa ngẫu nhiên cho librechat/.env (CREDS_KEY, CREDS_IV, JWT_*, MEILI_MASTER_KEY).

Chạy: python -m scripts.ops.gen_librechat_secrets   rồi dán kết quả vào librechat/.env.
Không ghi file, không gửi đi đâu.
"""

import secrets

# Độ dài theo yêu cầu của LibreChat: CREDS_KEY 32 byte, CREDS_IV 16 byte (dạng hex).
for name, size in (("CREDS_KEY", 32), ("CREDS_IV", 16), ("JWT_SECRET", 32),
                   ("JWT_REFRESH_SECRET", 32), ("MEILI_MASTER_KEY", 16)):
    print(f"{name}={secrets.token_hex(size)}")
