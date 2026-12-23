"""values tool: the real values of one dimension."""

from mcp.server.mcpserver.exceptions import ToolError

from .. import db
from ..compiler import Filter, alias, dimension_sql, filter_sql
from ..naming import q, table_sql
from .shared import MAX_VALUES, check_page, page


def values_rows(dataset, m, dimension, search, limit, offset):
    """(rows with the values of a dimension and how often each occurs, number of distinct values)."""
    d = m.dimensions[dimension]
    label, order, entity = dimension_sql(m, dimension)
    base = f"FROM {table_sql(dataset, entity)} {alias(entity)}"
    params, where = [], ""
    if search:
        if d.type not in ("category",) or m.entities[entity].columns[d.column] != "text":
            raise ToolError(f"chiều '{dimension}' không tìm theo chữ được")
        sql, params, _ = filter_sql(m, Filter(dimension, "contains", search))
        where = f" WHERE {sql}"
    order_by = f"MIN({order}) ASC" if order else "COUNT(*) DESC, 1 ASC"
    sql = (f"SELECT {label} AS value, COUNT(*) AS rows, COUNT(*) OVER () AS {q('_total')} {base}{where} "
           f"GROUP BY 1 ORDER BY {order_by} LIMIT %s OFFSET %s")
    rows = db.run(dataset, sql, params + [limit, offset], cache=True)
    total = rows[0]["_total"] if rows else 0
    for r in rows:
        r.pop("_total", None)
    return rows, total


def list_values(dataset, m, dimension, search, limit, offset):
    check_page(limit, offset, MAX_VALUES)
    d = m.dimensions[dimension]
    entity = m.entities[d.entity]
    if d.type == "time":
        col = f"{alias(d.entity)}.{q(d.column)}"
        row = db.run(dataset, f"SELECT MIN({col}) AS min, MAX({col}) AS max, COUNT(*) FILTER (WHERE {col} IS "
                              f"NULL) AS nulls FROM {table_sql(dataset, d.entity)} {alias(d.entity)}", cache=True)[0]
        return {"dimension": dimension, "type": "time", "grains": d.grains, **row}
    rows, total = values_rows(dataset, m, dimension, search, limit, offset)
    return {"dimension": dimension, "description": d.description,
            "note": f"rows = số {entity.description} có giá trị này; null = không có giá trị.",
            "values": rows, "page": page(offset, len(rows), total, limit)}
