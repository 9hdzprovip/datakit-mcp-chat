"""Shared helpers for the ads MCP tests."""

import re

from ads.mcp_server import params as p, queries as q


def where(**filters):
    return q.build_where(p._filters(filters))


def query(measure="creatives", group_by=None, sort="desc", limit=10, offset=0, **filters):
    return q.build_stats_query(measure, group_by, where(**filters), sort, limit, offset)


def export_query(measure="creatives", group_by=None, sort="desc", **filters):
    return q.build_stats_query(measure, group_by, where(**filters), sort, export=True)


def placeholders_match(test, sql, params, msg=None):
    test.assertEqual(len(re.findall(r"%s", sql)), len(params), msg)
