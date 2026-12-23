"""records tool: individual rows of one entity with the attributes of its parent entities."""

from mcp.server.mcpserver.exceptions import ToolError

from .. import db
from ..compiler import CompileError, JoinTree, alias, dimension_sql, filter_sql, tree_path
from ..naming import q
from .shared import MAX_RECORDS, MAX_TEXT, check_page, cut_text, page


def _upward_dims(m, entity):
    """Dimensions of parent entities (reachable upwards) -> exactly one value per row, shown with the record."""
    out = []
    for name, d in m.dimensions.items():
        if d.entity == entity:
            continue
        path = tree_path(m, entity, d.entity)
        if path and all(direction == "up" for _, direction, _ in path):
            out.append(name)
    return out


def find_records(dataset, m, entity, filters, sort_by, sort, limit, offset):
    check_page(limit, offset, MAX_RECORDS)
    ent = m.entities[entity]
    visible = [c for c in ent.columns if c not in ent.hidden]
    extra = _upward_dims(m, entity)
    display = JoinTree(m, dataset, entity)
    select = [f"{alias(entity)}.{q(c)} AS {q(c)}" for c in visible]
    for name in extra:
        label, _, owner = dimension_sql(m, name)
        display.need(owner)
        if name not in visible:
            select.append(f"{label} AS {q(name)}")
    params, where = [], []
    try:
        compiled = [filter_sql(m, f) for f in filters]
    except CompileError as exc:
        raise ToolError(str(exc)) from None
    if compiled:
        keys = JoinTree(m, dataset, entity)
        for sql, p, owner in compiled:
            keys.need(owner)
            where.append(sql)
            params += p
        key = ", ".join(f"{alias(entity)}.{q(c)}" for c in ent.key_columns)
        where = [f"({key}) IN (SELECT {key} {keys.from_sql()} WHERE {' AND '.join(where)})"]
    if sort_by is None:
        time_cols = [c for c in visible if ent.columns[c] in ("date", "timestamp")]
        sort_expr = f"{alias(entity)}.{q(time_cols[0] if time_cols else ent.key_columns[0])}"
    elif sort_by in visible:
        sort_expr = f"{alias(entity)}.{q(sort_by)}"
    elif sort_by in m.dimensions and m.dimensions[sort_by].entity == entity:
        sort_expr = f"{alias(entity)}.{q(m.dimensions[sort_by].column)}"   # names of the entity's own dimensions
    elif sort_by in extra:
        sort_expr = q(sort_by)
    else:
        own = [n for n, d in m.dimensions.items() if d.entity == entity]
        raise ToolError(f"sort_by '{sort_by}' không hợp lệ; chọn một trong {visible + own + extra}")
    sql = (f"SELECT {', '.join(select)}, COUNT(*) OVER () AS {q('_total')} {display.from_sql()}"
           + (f" WHERE {where[0]}" if where else "")
           + f" ORDER BY {sort_expr} {'DESC' if sort == 'desc' else 'ASC'} NULLS LAST, "
             + ", ".join(f"{alias(entity)}.{q(c)}" for c in ent.key_columns) + " LIMIT %s OFFSET %s")
    rows = db.run(dataset, sql, params + [limit, offset])
    total = rows[0]["_total"] if rows else 0
    for r in rows:
        r.pop("_total", None)
    result = {"entity": entity, "description": ent.description, "rows": rows,
              "page": page(offset, len(rows), total, limit)}
    cut = cut_text(rows) if len(rows) > 1 else []
    if cut:
        result["notes"] = [f"Cột {', '.join(cut)} có chuỗi dài, đã cắt còn {MAX_TEXT} ký tự đầu. Xem đủ: gọi lại "
                           "records lọc đúng một bản ghi (hoặc limit=1)."]
    return result
