"""Translate conditions (spec.Condition) to PostgreSQL and BigQuery SQL. Pure functions, no database needed.

NULL rule: ne/not_in treat NULL as "different" (rows with NULL are kept), so "exclude status X" does not silently drop
rows without a status. Values always go through parameters, never into the SQL text.
"""

PG_TYPES = {"int": "bigint", "float": "double precision", "numeric": "numeric", "text": "text",
            "bool": "boolean", "date": "date", "timestamp": "timestamptz"}
BQ_TYPES = {"int": "INT64", "float": "FLOAT64", "numeric": "NUMERIC", "text": "STRING",
            "bool": "BOOL", "date": "DATE", "timestamp": "TIMESTAMP"}
COMPARE = {"eq": "=", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}


def pg_condition(column_sql, col_type, cond):
    """-> (sql, params) with %s placeholders, parameters cast to the column type."""
    t, v = PG_TYPES[col_type], cond.value
    if cond.op == "is_null":
        return f"{column_sql} IS NULL", []
    if cond.op == "not_null":
        return f"{column_sql} IS NOT NULL", []
    if cond.op == "ne":
        return f"{column_sql} IS DISTINCT FROM %s::{t}", [v]
    if cond.op == "in":
        return f"{column_sql} = ANY(%s::{t}[])", [list(v)]
    if cond.op == "not_in":
        return f"({column_sql} IS NULL OR {column_sql} <> ALL(%s::{t}[]))", [list(v)]
    return f"{column_sql} {COMPARE[cond.op]} %s::{t}", [v]


def bq_condition(column_sql, col_type, cond, name):
    """-> (sql, params); params is [(name, BigQuery type, value, is_array)] for the connector's QueryParameters."""
    t, v, p = BQ_TYPES[col_type], cond.value, f"@{name}"
    if cond.op == "is_null":
        return f"{column_sql} IS NULL", []
    if cond.op == "not_null":
        return f"{column_sql} IS NOT NULL", []
    if cond.op == "ne":
        return f"({column_sql} IS NULL OR {column_sql} != {p})", [(name, t, v, False)]
    if cond.op == "in":
        return f"{column_sql} IN UNNEST({p})", [(name, t, list(v), True)]
    if cond.op == "not_in":
        return f"({column_sql} IS NULL OR {column_sql} NOT IN UNNEST({p}))", [(name, t, list(v), True)]
    return f"{column_sql} {COMPARE[cond.op]} {p}", [(name, t, v, False)]
