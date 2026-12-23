"""Print random keys for librechat/.env (CREDS_KEY, CREDS_IV, JWT_*, MEILI_MASTER_KEY).

Run python -m scripts.ops.gen_librechat_secrets and paste the output into librechat/.env.
Writes no file and sends nothing anywhere.
"""

import secrets

# Lengths required by LibreChat: CREDS_KEY 32 bytes, CREDS_IV 16 bytes (hex).
for name, size in (("CREDS_KEY", 32), ("CREDS_IV", 16), ("JWT_SECRET", 32),
                   ("JWT_REFRESH_SECRET", 32), ("MEILI_MASTER_KEY", 16)):
    print(f"{name}={secrets.token_hex(size)}")
