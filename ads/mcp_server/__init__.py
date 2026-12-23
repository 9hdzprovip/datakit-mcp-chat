"""MCP server of the ads chatbot. Run it with `python -m ads.mcp_server [--http]`.

- catalog: data scope, limits, measures, group-by dimensions, filters.
- params: validate and normalise the arguments sent by the model.
- queries: build SQL (pure functions, no database): WHERE, statistics, paging, split by region.
- db: read-only database access (runner in common/readonly_db.py).
- tools: the 4 tools data_info, ads_stats, ads_export, ads_lookup.
- instructions: guidance sent to the model.
- server: create the server and register the tools.
"""
