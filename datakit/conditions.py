"""Dịch điều kiện (spec.Condition) sang SQL của PostgreSQL và BigQuery. Hàm thuần, test không cần database.

Quy ước NULL: ne/not_in coi NULL là "khác" (dòng NULL vẫn được giữ), để "bỏ trạng thái X" không vô tình bỏ luôn
các dòng chưa có trạng thái. Mọi giá trị đi qua tham số, không ghép vào chuỗi SQL.
"""

PG_TYPES = {"int": "bigint", "float": "double precision", "numeric": "numeric", "text": "text",
            "bool": "boolean", "date": "date", "timestamp": "timestamptz"}
BQ_TYPES = {"int": "INT64", "float": "FLOAT64", "numeric": "NUMERIC", "text": "STRING",
            "bool": "BOOL", "date": "DATE", "timestamp": "TIMESTAMP"}
COMPARE = {"eq": "=", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}


def pg_condition(column_sql, col_type, cond):
    """→ (sql, params) với placeholder %s, ép kiểu tham số theo kiểu cột."""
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
    """→ (sql, params); params là [(tên, kiểu BigQuery, giá trị, là_mảng)] để connector dựng QueryParameter."""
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
