"""Assemble the final statistics query.

Layers: one subquery per base entity -> combined CTE `r` -> final SELECT (derived measures, shares, order, page).
Column names inside the query: g0/g1 group labels, o0/o1 their sort keys, v<i>/c<i> measure values and conditions.
"""

from ..naming import q
from ..spec import formula_tokens, measure_column
from .dimensions import dimension_sql, filter_sql
from .joins import JoinTree, alias
from .measures import ADDITIVE, agg_sql, derived_sql, expand_measures, measure_parts, result_type, scope_redundant
from .notes import downward_notes, overlap_notes, scope_notes
from .request import Compiled, CompileError, Request


def compile_stats(m, dataset, req: Request, apply_scope=True) -> Compiled:
    """apply_scope=False keeps filters already implied by a measure's scope (`reconcile` uses it to check scopes)."""
    _check_request(m, req)
    groups = [dimension_sql(m, g.dimension, g.grain) for g in req.group_by]
    group_cols = _group_columns(groups)
    base_measures = expand_measures(m, req.measures)

    parts, params, fanout, dropped = _entity_parts(m, dataset, req, groups, base_measures, apply_scope)
    combined = _combine(m, parts, group_cols, base_measures)
    out_measures, share_columns, overlap = _output_measures(m, req, groups, fanout)
    select = [f"{q(f'g{i}')} AS {q(g.dimension)}" for i, g in enumerate(req.group_by)] + out_measures

    # Drop groups where no row satisfies any requested measure (count = 0, sum/avg = NULL).
    nonempty = " OR ".join(f"{q(n)} > 0" if m.measures[n].agg in ("count", "count_distinct") else f"{q(n)} IS NOT NULL"
                           for n in base_measures)
    n_groups = f"COUNT(*) OVER () AS {q('_n_groups')}"
    if req.per_group is not None:
        inner = select + [c for c in group_cols if c not in select] + [_rank_column(m, req)]
        outer = [q(g.dimension) for g in req.group_by] + [q(n) for n in req.measures] + \
            [q(c) for c in share_columns.values()]
        sql = (f"WITH r AS ({combined}), ranked AS (SELECT {', '.join(inner)} FROM r WHERE {nonempty}) "
               f"SELECT {', '.join(outer)}, {n_groups} FROM ranked WHERE {q('_rank')} <= %s")
        params.append(req.per_group)
    elif groups:
        sql = f"WITH r AS ({combined}) SELECT {', '.join(select + [n_groups])} FROM r WHERE {nonempty}"
    else:
        sql = f"WITH r AS ({combined}) SELECT {', '.join(select)} FROM r"
    if groups:
        sql += f" ORDER BY {_order_by(m, req, groups)} LIMIT %s OFFSET %s"
        params += [req.limit, req.offset]

    notes = overlap_notes(m, overlap) if groups else []
    notes += scope_notes(m, req, dropped)
    notes += downward_notes(m, req, {(n, req.filters[i].dimension) for i, names in dropped.items() for n in names})
    return Compiled(sql=sql, params=params, group_columns=[g.dimension for g in req.group_by],
                    measure_columns=list(req.measures), share_columns=share_columns, overlap=overlap, notes=notes)


def _check_request(m, req):
    if not req.measures:
        raise CompileError("cần ít nhất một measure")
    if len(req.group_by) > 2:
        raise CompileError("nhóm theo tối đa 2 chiều")
    if req.sort not in ("desc", "asc"):
        raise CompileError("sort là 'desc' hoặc 'asc'")
    if req.rank not in ("auto", "overall"):
        raise CompileError("rank là 'auto' (sắp theo chiều đầu) hoặc 'overall' (top các cặp trên toàn bộ)")
    if req.per_group is not None:
        if len(req.group_by) != 2:
            raise CompileError("per_group chỉ dùng khi nhóm theo đúng 2 chiều (top N trong mỗi nhóm của chiều đầu)")
        if req.rank == "overall":
            raise CompileError("per_group (top N mỗi nhóm) không đi cùng rank='overall' (top toàn bộ); chọn một")
        if isinstance(req.per_group, bool) or not isinstance(req.per_group, int) or req.per_group < 1:
            raise CompileError("per_group là số nguyên ≥ 1")
    for g in req.group_by:
        if g.dimension not in m.dimensions:
            raise CompileError(f"không có chiều '{g.dimension}'; chọn một trong {sorted(m.dimensions)}")
    if len({g.dimension for g in req.group_by}) != len(req.group_by):
        raise CompileError("một chiều chỉ nhóm một lần")


def _group_columns(groups):
    cols = []
    for i, (_, order, _) in enumerate(groups):
        cols.append(q(f"g{i}"))
        if order:
            cols.append(q(f"o{i}"))
    return cols


def _entity_parts(m, dataset, req, groups, base_measures, apply_scope):
    """One subquery per base entity -> ([(sql, measures)], params, {measure: fan-out}, {filter index: measures that
    skip it because their scope already implies it})."""
    filters = [filter_sql(m, f) for f in req.filters]
    by_entity = {}
    for idx, name in enumerate(base_measures):
        by_entity.setdefault(m.measures[name].entity, []).append((idx, name))
    parts, params, fanout, dropped = [], [], {}, {}
    # When grouping by the filtered dimension itself, keep the filter: otherwise other groups would show up.
    grouped = {g.dimension for g in req.group_by}
    for base, measures in by_entity.items():
        keep = []
        for i, (f, f_sql) in enumerate(zip(req.filters, filters)):
            if apply_scope and f.dimension not in grouped and all(scope_redundant(m, name, f) for _, name in measures):
                dropped.setdefault(i, []).extend(name for _, name in measures)
            else:
                keep.append(f_sql)
        sql, p, has_fanout = _entity_query(m, dataset, base, measures, groups, keep)
        parts.append((sql, measures))
        params += p
        fanout.update({name: has_fanout for _, name in measures})
    return parts, params, fanout, dropped


def _entity_query(m, dataset, base, measures, groups, filters):
    """Subquery for the measures of one base entity -> (sql, params, fan-out)."""
    tree = JoinTree(m, dataset, base)
    params = []
    select = []
    for i, (label, order, entity) in enumerate(groups):
        tree.need(entity)
        select.append(f"{label} AS {q(f'g{i}')}")
        if order:
            select.append(f"{order} AS {q(f'o{i}')}")
    # A single count_distinct: take DISTINCT (group, value) first, then COUNT. PostgreSQL hashes instead of sorting
    # every group as COUNT(DISTINCT) does (measured on 2.4M rows: 16 s -> about 2 s).
    distinct_only = len(measures) == 1 and m.measures[measures[0][1]].agg == "count_distinct"
    if not distinct_only:
        for j, col in enumerate(m.entities[base].key_columns):
            select.append(f"{alias(base)}.{q(col)} AS {q(f'_k{j}')}")
    aggs = []
    for idx, name in measures:
        value, cond, owner = measure_parts(m, name)
        tree.need(owner)
        if value:
            select.append(f"{value} AS {q(f'v{idx}')}")
        if cond:
            select.append(f"({cond[0]}) AS {q(f'c{idx}')}")
            params += cond[1]
        agg = agg_sql(m, name, idx, value is not None, cond is not None)
        if distinct_only:
            agg = agg.replace("COUNT(DISTINCT ", "COUNT(")
        aggs.append(f"{agg} AS {q(name)}")
    where = []
    for sql, p, entity in filters:
        tree.need(entity)
        where.append(sql)
        params += p
    inner = f"SELECT {'DISTINCT ' if tree.fanout or distinct_only else ''}{', '.join(select)} {tree.from_sql()}"
    if where:
        inner += " WHERE " + " AND ".join(where)
    group_cols = _group_columns(groups)
    sql = f"SELECT {', '.join(group_cols + aggs)} FROM ({inner}) s"
    if group_cols:
        sql += " GROUP BY " + ", ".join(group_cols)
    return sql, params, tree.fanout


def _combine(m, parts, group_cols, base_measures):
    """Several base entities: UNION ALL, then merge by group (GROUP BY treats NULLs as equal, unlike FULL JOIN)."""
    if len(parts) == 1:
        return parts[0][0]
    selects = []
    for sql, measures in parts:
        own = {name for _, name in measures}
        cols = group_cols + [q(n) if n in own else f"NULL::{result_type(m, n)} AS {q(n)}" for n in base_measures]
        selects.append(f"SELECT {', '.join(cols)} FROM ({sql}) p")
    agg_cols = [f"MAX({q(n)}) AS {q(n)}" for n in base_measures]
    return (f"SELECT {', '.join(group_cols + agg_cols)} FROM ({' UNION ALL '.join(selects)}) u"
            + (f" GROUP BY {', '.join(group_cols)}" if group_cols else ""))


def _output_measures(m, req, groups, fanout):
    """Requested measures in the final SELECT -> (columns, {measure: share column}, {measure: overlap})."""
    columns, share_columns, overlap = [], {}, {}
    partition = f"PARTITION BY {q('g0')}" if len(groups) == 2 else ""
    for name in req.measures:
        ms = m.measures[name]
        if ms.agg == "derived":
            columns.append(f"{derived_sql(ms)} AS {q(name)}")
            overlap[name] = any(fanout[v] for k, v in formula_tokens(ms.formula) if k == "name")
            continue
        columns.append(q(name))
        # Distinct values of a non-key column can sit in several groups even without fan-out.
        distinct_overlap = ms.agg == "count_distinct" and \
            [measure_column(m, ms)] != [(ms.entity, c) for c in m.entities[ms.entity].key_columns]
        overlap[name] = fanout[name] or (bool(groups) and distinct_overlap)
        if groups and ms.agg in ADDITIVE and not fanout[name]:
            col = f"{name}_share_percent"
            columns.append(f"ROUND((100.0 * {q(name)} / NULLIF(SUM({q(name)}) OVER ({partition}), 0))::numeric, 2) "
                           f"AS {q(col)}")
            share_columns[name] = col
    return columns, share_columns, overlap


def _direction(req):
    return "DESC" if req.sort == "desc" else "ASC"


def _rank_column(m, req):
    """per_group: number the rows inside each group of the first dimension by the first measure. A derived measure
    needs its expression here because its column name does not exist yet in the same SELECT."""
    ms = m.measures[req.measures[0]]
    key = derived_sql(ms) if ms.agg == "derived" else q(req.measures[0])
    return (f"ROW_NUMBER() OVER (PARTITION BY {q('g0')} ORDER BY {key} {_direction(req)} "
            f"NULLS LAST, {q('g1')} ASC NULLS LAST) AS {q('_rank')}")


def _order_by(m, req, groups):
    order = []
    if req.rank != "overall":
        for i, g in enumerate(req.group_by):
            natural = m.dimensions[g.dimension].type in ("time", "bucket")
            if natural or (i == 0 and len(groups) == 2):
                order.append(f"{q(f'o{i}') if groups[i][1] else q(f'g{i}')} ASC NULLS LAST")
    order.append(f"{q(req.measures[0])} {_direction(req)} NULLS LAST")
    order += [f"{q(f'g{i}')} ASC NULLS LAST" for i in range(len(groups))]
    return ", ".join(dict.fromkeys(order))
