---
paths:
  - "compose.yaml"
  - "librechat/**"
  - "ads/mcp_server/Dockerfile"
  - "datakit/Dockerfile"
  - "common/**"
---

# Docker và hệ thống chạy local

- Dữ liệu nằm trong volume (`postgres_data` ~ dữ liệu crawl, `mongo_data` ~ tài khoản/hội thoại LibreChat). Không
  `docker compose down -v`, `docker volume rm`, `docker volume prune`, `docker system prune --volumes`: nạp lại
  mất hàng giờ. Ép bằng máy: hook `guard.py` bắt người bấm duyệt các lệnh này.
- Image MCP chép code và `datasets/` lúc build: sửa code/model mà không `--build` thì container vẫn chạy bản cũ.
  LibreChat chỉ đọc danh sách tool lúc khởi động → restart sau khi build MCP.
- Mọi cổng chỉ mở ở 127.0.0.1. MCP chỉ nhận Host có trong `MCP_ALLOWED_HOSTS`; LibreChat chỉ gọi MCP có trong
  `mcpSettings.allowedDomains`. Đừng nới rộng hai danh sách này để "chữa cháy".
- MCP đọc PostgreSQL bằng tài khoản chỉ đọc (`MCP_PGUSER`). Không đổi sang tài khoản ghi để vượt lỗi quyền; cấp
  SELECT đúng schema.
- Quy trình chuẩn: skill `local-deploy`. Trục trặc: agent `stack-doctor`.
