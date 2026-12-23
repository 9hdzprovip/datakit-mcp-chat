"""Code shared by the ads chatbot (`ads/`) and the generic engine (`datakit/`).

Nothing here may import `ads`, `datakit` or `scripts` (enforced by tests/test_repo/test_dependencies.py).

- settings: repo root, `.env`, PostgreSQL connection, BigQuery billing project.
- readonly_db: run read-only SQL for MCP tools (timeout, cache, slow-query memo, CSV export).
- csv_export: where exported CSV files live, their names, links and expiry.
- pg_copy: CSV encoding for PostgreSQL COPY.
- mcp_http: HTTP transport for MCP servers (allowed hosts, CSV download route).
- librechat: client for the LibreChat API, used to grade the chatbots.
"""
