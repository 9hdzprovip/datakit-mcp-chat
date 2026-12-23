"""SQL of measures: aggregates, derived formulas, and filters already implied by a measure's scope."""

from ..conditions import PG_TYPES, pg_condition
from ..naming import q
from ..spec import formula_tokens, measure_column
from .joins import alias
from .request import CompileError

ADDITIVE = {"count", "sum"}       # add up across groups when there is no fan-out (count_distinct does not)


def expand_measures(m, names):
    """Requested measures -> basic measures to compute (derived ones are replaced by their parts)."""
    base = []
    for name in names:
        ms = m.measures.get(name)
        if ms is None:
            raise CompileError(f"không có measure '{name}'; chọn một trong {sorted(m.measures)}")
        parts = [v for k, v in formula_tokens(ms.formula) if k == "name"] if ms.agg == "derived" else [name]
        for p in parts:
            if p not in base:
                base.append(p)
    return base


def derived_sql(ms):
    """Formula -> SQL over the aggregated measure columns; division by zero gives NULL."""
    tokens = formula_tokens(ms.formula)
    out, i = [], 0
    while i < len(tokens):
        kind, value = tokens[i]
        if kind == "op" and value == "/":
            nxt_kind, nxt_value = tokens[i + 1]
            if nxt_value == "(":
                depth, j = 0, i + 1
                while True:
                    depth += {"(": 1, ")": -1}.get(tokens[j][1], 0)
                    if depth == 0:
                        break
                    j += 1
                inner = _render(tokens[i + 2:j])
                out.append(f"/ NULLIF(({inner}), 0)")
                i = j + 1
            else:
                out.append(f"/ NULLIF({_render([tokens[i + 1]])}, 0)")
                i += 2
            continue
        out.append(_render([tokens[i]]))
        i += 1
    return " ".join(out)


def _render(tokens):
    parts = []
    for kind, value in tokens:
        if kind == "name":
            parts.append(f"{q(value)}::numeric")
        elif kind == "num":
            parts.append(value)
        else:
            parts.append(value)
    return " ".join(parts)


def measure_parts(m, name):
    """-> (value expression or None, (condition sql, params) or None, entity to join for the column)."""
    ms = m.measures[name]
    owner, column = measure_column(m, ms)
    value = f"{alias(owner)}.{q(column)}" if column else None
    cond = None
    if ms.where:
        clauses, params = [], []
        for c in ms.where:
            sql, p = pg_condition(f"{alias(ms.entity)}.{q(c.column)}", m.entities[ms.entity].columns[c.column], c)
            clauses.append(sql)
            params += p
        cond = (" AND ".join(clauses), params)
    return value, cond, owner


def agg_sql(m, name, idx, has_value, has_cond):
    ms = m.measures[name]
    v, c = q(f"v{idx}"), q(f"c{idx}")
    filt = f" FILTER (WHERE {c})" if has_cond else ""
    if ms.agg == "count":
        return f"COUNT({v if has_value else '*'}){filt}"
    if ms.agg == "count_distinct":
        return f"COUNT(DISTINCT {v}){filt}"
    if ms.agg == "percentile":
        return f"percentile_cont({float(ms.p)!r}) WITHIN GROUP (ORDER BY {v}){filt}"
    return f"{ms.agg.upper()}({v}){filt}"


def result_type(m, name):
    """PostgreSQL type of a basic measure. Used for placeholder NULLs when several entities are UNIONed: untyped NULLs
    in the first two branches are inferred as text and then clash with numbers in a later branch.
    """
    ms = m.measures[name]
    if ms.agg in ("count", "count_distinct"):
        return "bigint"
    if ms.agg == "percentile":
        return "double precision"
    owner, col = measure_column(m, ms)
    col_type = m.entities[owner].columns[col]
    if ms.agg in ("min", "max"):
        return PG_TYPES[col_type]
    return "double precision" if col_type == "float" else "numeric"     # sum/avg of bigint/numeric is numeric


def _same_value(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return str(a).lower() == str(b).lower()
    return str(a) == str(b)


def scope_redundant(m, measure, f):
    """Filter f adds nothing to the measure: its scope declares {dimension: v} and f is eq v or in [..., v, ...]."""
    ms = m.measures.get(measure)
    if ms is None or f.part is not None or f.dimension not in ms.scope:
        return False
    v = ms.scope[f.dimension]
    if f.op == "eq":
        return not isinstance(f.value, (list, tuple)) and _same_value(f.value, v)
    if f.op == "in":
        return isinstance(f.value, (list, tuple)) and any(_same_value(x, v) for x in f.value)
    return False
