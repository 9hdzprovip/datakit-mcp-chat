# MCP DAC Ads chạy Streamable HTTP cho LibreChat. Build từ thư mục gốc repo (xem compose.yaml).
FROM python:3.13-slim

WORKDIR /app
COPY mcp_server/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Chỉ cần phần đọc cấu hình kết nối của crawler, không cần BigQuery.
COPY crawler/__init__.py crawler/settings.py crawler/
COPY mcp_server/__init__.py mcp_server/ads_server.py mcp_server/
COPY mcp_server/ads/ mcp_server/ads/

# Kết nối PostgreSQL lấy từ biến môi trường PG* do compose truyền vào.
ENV MCP_HOST=0.0.0.0 MCP_PORT=8000 PYTHONUNBUFFERED=1
EXPOSE 8000
USER nobody
CMD ["python", "mcp_server/ads_server.py", "--http"]
