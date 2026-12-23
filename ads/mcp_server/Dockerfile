# Ads MCP server over Streamable HTTP for LibreChat. Build from the repo root (see compose.yaml).
FROM python:3.13-slim

WORKDIR /app
COPY ads/mcp_server/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# The server only reads PostgreSQL, so the crawler (and BigQuery) stays out of the image.
COPY common/ common/
COPY ads/__init__.py ads/
COPY ads/mcp_server/ ads/mcp_server/

# compose passes the PostgreSQL connection as PG* variables.
ENV MCP_HOST=0.0.0.0 MCP_PORT=8000 PYTHONUNBUFFERED=1
EXPOSE 8000
USER nobody
CMD ["python", "-m", "ads.mcp_server", "--http"]
