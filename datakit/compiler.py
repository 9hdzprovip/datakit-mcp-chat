"""Dựng SQL PostgreSQL từ yêu cầu (measures × group_by × filters) theo semantic model. Hàm thuần, test không cần DB.

Chống đếm trùng: mỗi measure có entity gốc (dòng được tính). Compiler join từ entity gốc tới entity của các chiều/bộ
lọc theo cây quan hệ:
- chỉ đi LÊN (nhiều → một): mỗi dòng gốc có đúng một giá trị mỗi chiều → gộp thường; tỷ lệ % cộng được.
- có đoạn đi XUỐNG (một → nhiều, "fan-out"): một dòng gốc có thể gặp nhiều dòng con. Compiler lấy DISTINCT theo
  (giá trị nhóm, khóa dòng gốc) trước khi gộp, nên mỗi dòng gốc được tính MỘT lần trong mỗi nhóm, nhưng có thể nằm ở
  nhiều nhóm → không trả share_percent, kèm ghi chú (overlap).
Mọi giá trị người dùng đi qua tham số %s; tên bảng/cột đã được spec kiểm tra (IDENT).
"""

from collections import deque
from dataclasses import dataclass, field
from datetime import date

from .conditions import PG_TYPES, pg_condition
from .load import q, schema_name
from .spec import Condition, formula_tokens, measure_column

ADDITIVE = {"count", "sum"}       # cộng được giữa các nhóm khi không có fan-out (count_distinct thì không)
FILTER_OPS = {
    "category": {"eq", "ne", "in", "not_in", "contains", "is_null", "not_null"},
    "boolean": {"eq", "is_null", "not_null"},
    "bucket": {"eq", "ne", "in", "not_in", "is_null", "not_null"},
    "time": {"eq", "gte", "lte", "gt", "lt", "is_null", "not_null"},
}


class CompileError(ValueError):
    """Yêu cầu không hợp lệ với model (tên sai, phép lọc không dùng được...). Thông báo kèm lựa chọn hợp lệ."""


@dataclass(frozen=True)
class GroupBy:
    dimension: str
    grain: str | None = None        # chỉ cho chiều thời gian


@dataclass(frozen=True)
class Filter:
    dimension: str
    op: str
    value: object = None
    part: str | None = None         # lọc theo một phần của chiều thời gian: hour_of_day, day_of_week


# Thứ trong tuần theo ISO (1 = thứ Hai … 7 = Chủ nhật): nhãn khi nhóm, và tên nhận được khi lọc.
WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")
PART_OPS = {"eq", "ne", "in", "not_in", "gt", "gte", "lt", "lte"}
PART_RANGE = {"hour_of_day": (0, 23), "day_of_week": (1, 7)}


@dataclass
class Request:
    measures: list
    group_by: list = field(default_factory=list)
    filters: list = field(default_factory=list)
    sort: str = "desc"
    limit: int = 50
    offset: int = 0
    rank: str = "auto"              # nhóm 2 chiều: auto (theo chiều đầu, rồi số đo) | overall (top cặp toàn bộ)
    per_group: int | None = None    # nhóm 2 chiều: chỉ giữ N dòng đầu trong mỗi nhóm của chiều đầu


@dataclass
class Compiled:
    sql: str
    params: list
    group_columns: list         # tên cột nhóm trong kết quả
    measure_columns: list
    share_columns: dict         # measure → cột share_percent (chỉ measure cộng được, không overlap)
    overlap: dict               # measure → True nếu một dòng gốc có thể thuộc nhiều nhóm
    notes: list


# --- Cây quan hệ ------------------------------------------------------------------------------------------------


def tree_path(m, start, target):
    """Đường đi trong cây quan hệ: [(entity_kế, hướng 'up'/'down', relationship)]. None nếu không nối được."""
    adjacent = {name: [] for name in m.entities}
    for r in m.relationships:
        adjacent[r.from_entity].append((r.to, "up", r))
        adjacent[r.to].append((r.from_entity, "down", r))
    prev = {start: None}
    queue = deque([start])
    while queue:
        current = queue.popleft()
        if current == target:
            break
        for nxt, direction, r in adjacent[current]:
            if nxt not in prev:
                prev[nxt] = (current, direction, r)
                queue.append(nxt)
    if target not in prev:
        return None
    steps, node = [], target
    while prev[node] is not None:
        parent, direction, r = prev[node]
        steps.append((node, direction, r))
        node = parent
    return steps[::-1]


def alias(entity):
    return q(f"t_{entity}")


class _JoinTree:
    """Các entity cần join, xuất phát từ entity gốc; nhớ có đi xuống (fan-out) hay không."""

    def __init__(self, m, dataset, base):
        self.m, self.dataset, self.base = m, dataset, base
        self.joined = {base}
        self.joins = []
        self.fanout = False

    def need(self, entity):
        path = tree_path(self.m, self.base, entity)
        if path is None:
            raise CompileError(f"'{entity}' không nối được với '{self.base}' qua quan hệ đã khai báo")
        current = self.base
        for nxt, direction, r in path:
            if direction == "down":
                self.fanout = True
            if nxt not in self.joined:
                # Đích của quan hệ luôn có khóa một cột (spec kiểm).
                if direction == "up":   # current có khóa ngoại trỏ lên nxt
                    key = self.m.entities[nxt].key_columns[0]
                    on = f"{alias(nxt)}.{q(key)} = {alias(current)}.{q(r.from_column)}"
                else:                   # nxt có khóa ngoại trỏ lên current
                    key = self.m.entities[current].key_columns[0]
                    on = f"{alias(nxt)}.{q(r.from_column)} = {alias(current)}.{q(key)}"
                self.joins.append(f"LEFT JOIN {q(schema_name(self.dataset))}.{q(nxt)} {alias(nxt)} ON {on}")
                self.joined.add(nxt)
            current = nxt

    def from_sql(self):
        return " ".join([f"FROM {q(schema_name(self.dataset))}.{q(self.base)} {alias(self.base)}", *self.joins])


# --- Chiều và bộ lọc --------------------------------------------------------------------------------------------


def _num(x):
    return str(int(x)) if float(x).is_integer() else str(x)


def bucket_labels(dim, col_type):
    """Nhãn các khoảng của chiều bucket theo thứ tự, vd. bins [18, 25] → ['< 18', '18–24', '25+'] (cột nguyên)."""
    bins = dim.bins
    labels = [f"< {_num(bins[0])}"]
    for a, b in zip(bins, bins[1:]):
        if col_type == "int" and float(a).is_integer() and float(b).is_integer():
            labels.append(f"{_num(a)}–{_num(b - 1)}")
        else:
            labels.append(f"{_num(a)}–<{_num(b)}")
    labels.append(f"{_num(bins[-1])}+")
    return labels


def _bucket_case(col, dim, col_type, values):
    """CASE theo bins; values = nhãn (để hiển thị) hoặc số thứ tự (để sắp xếp)."""
    parts = [f"WHEN {col} IS NULL THEN NULL"]
    for b, v in zip(dim.bins, values):
        parts.append(f"WHEN {col} < {_num(b)} THEN {v}")
    return f"CASE {' '.join(parts)} ELSE {values[-1]} END"


def _quote_literal(text):
    return "'" + text.replace("'", "''") + "'"


def dimension_sql(m, name, grain=None):
    """→ (biểu thức nhãn, biểu thức sắp xếp hoặc None, entity)."""
    d = m.dimensions[name]
    col_type = m.entities[d.entity].columns[d.column]
    col = f"{alias(d.entity)}.{q(d.column)}"
    if d.type == "time":
        grain = grain or ("month" if "month" in d.grains else d.grains[0])
        if grain not in d.grains:
            raise CompileError(f"chiều '{name}' không có độ chi tiết '{grain}'; chọn một trong {d.grains}")
        local = f"({col} AT TIME ZONE 'UTC')" if col_type == "timestamp" else col
        if grain == "hour_of_day":
            return f"extract(hour from {local})::int", None, d.entity
        if grain == "day_of_week":
            dow = f"extract(isodow from {local})::int"
            names = " ".join(f"WHEN {i} THEN {_quote_literal(n)}" for i, n in enumerate(WEEKDAYS, 1))
            return f"CASE {dow} {names} END", dow, d.entity
        if grain == "week" and d.week_start == "sunday":    # date_trunc('week') luôn ra thứ Hai
            return f"(date_trunc('week', {local} + interval '1 day') - interval '1 day')::date", None, d.entity
        return f"date_trunc('{grain}', {local})::date", None, d.entity
    if grain is not None:
        raise CompileError(f"chỉ chiều thời gian mới có grain; '{name}' là chiều {d.type}")
    if d.type == "bucket":
        labels = bucket_labels(d, col_type)
        return (_bucket_case(col, d, col_type, [_quote_literal(x) for x in labels]),
                _bucket_case(col, d, col_type, [str(i) for i in range(len(labels))]), d.entity)
    return col, None, d.entity


def _escape_like(text):
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _as_date(value, name):
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise CompileError(f"bộ lọc '{name}': cần ngày dạng YYYY-MM-DD, nhận '{value}'") from None


def _part_value(v, part, name):
    """Giá trị lọc giờ/thứ → số nguyên; thứ nhận cả tên ('thứ bảy', 'Chủ nhật')."""
    lo, hi = PART_RANGE[part]
    if part == "day_of_week" and isinstance(v, str):
        names = {n.lower(): i for i, n in enumerate(WEEKDAYS, 1)}
        if v.strip().lower() in names:
            return names[v.strip().lower()]
    if isinstance(v, str) and v.strip().isdigit():
        v = int(v.strip())
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        hint = "số 1–7 (1 = thứ Hai, 7 = Chủ nhật) hoặc tên thứ" if part == "day_of_week" else "giờ 0–23"
        raise CompileError(f"bộ lọc '{name}:{part}': giá trị '{v}' không hợp lệ; cần {hint}")
    return v


def _part_filter_sql(m, f, d):
    name = f.dimension
    if d.type != "time" or f.part not in (d.grains or []) or f.part not in PART_RANGE:
        parts = [g for g in (d.grains or []) if g in PART_RANGE]
        raise CompileError(f"chiều '{name}' không lọc được theo '{f.part}'"
                           + (f"; chọn một trong {parts}" if parts else ""))
    if f.op not in PART_OPS:
        raise CompileError(f"lọc '{name}:{f.part}' không dùng được '{f.op}'; dùng {sorted(PART_OPS)}")
    if f.op in ("in", "not_in"):
        if not isinstance(f.value, (list, tuple)) or not f.value:
            raise CompileError(f"bộ lọc '{name}:{f.part}' {f.op}: cần danh sách giá trị không rỗng")
        value = [_part_value(v, f.part, name) for v in f.value]
    elif f.value is None or isinstance(f.value, (list, tuple)):
        raise CompileError(f"bộ lọc '{name}:{f.part}' {f.op}: cần một giá trị")
    else:
        value = _part_value(f.value, f.part, name)
    expr = dimension_sql(m, name, f.part)
    column = expr[1] or expr[0]        # thứ: lọc trên số 1–7, không trên nhãn
    sql, params = pg_condition(column, "int", Condition(column="x", op=f.op, value=value))
    return sql, params, d.entity


def filter_sql(m, f):
    """→ (sql, params, entity)."""
    d = m.dimensions.get(f.dimension)
    if d is None:
        raise CompileError(f"không có chiều '{f.dimension}' để lọc; chọn một trong {sorted(m.dimensions)}")
    if f.part is not None:
        return _part_filter_sql(m, f, d)
    allowed = FILTER_OPS[d.type]
    if f.op not in allowed:
        raise CompileError(f"chiều '{f.dimension}' ({d.type}) không lọc được bằng '{f.op}'; dùng {sorted(allowed)}")
    col_type = m.entities[d.entity].columns[d.column]
    col = f"{alias(d.entity)}.{q(d.column)}"
    if f.op in ("is_null", "not_null"):
        return f"{col} IS {'NOT ' if f.op == 'not_null' else ''}NULL", [], d.entity
    if f.op in ("in", "not_in"):
        if not isinstance(f.value, (list, tuple)) or not f.value:
            raise CompileError(f"bộ lọc '{f.dimension}' {f.op}: cần danh sách giá trị không rỗng")
    elif f.value is None or isinstance(f.value, (list, tuple)):
        raise CompileError(f"bộ lọc '{f.dimension}' {f.op}: cần một giá trị")
    if f.op == "contains":
        if col_type != "text":
            raise CompileError(f"chiều '{f.dimension}' không phải chữ, không dùng 'contains'")
        return f"{col} ILIKE %s", [f"%{_escape_like(str(f.value))}%"], d.entity
    if d.type == "bucket":
        label, _, _ = dimension_sql(m, f.dimension)
        valid = bucket_labels(d, col_type)
        values = list(f.value) if isinstance(f.value, (list, tuple)) else [f.value]
        bad = [v for v in values if v not in valid]
        if bad:
            raise CompileError(f"chiều '{f.dimension}' không có nhóm {bad}; các nhóm: {valid}")
        sql, params = pg_condition(f"({label})", "text", Condition(column="x", op=f.op, value=f.value))
        return sql, params, d.entity
    if d.type == "time":
        day = _as_date(f.value, f.dimension)
        if col_type == "date":
            sql, params = pg_condition(col, "date", Condition(column="x", op=f.op, value=day))
            return sql, params, d.entity
        # Cột timestamp: so theo ngày UTC, 'lte 2024-01-31' gồm cả ngày 31.
        start = "(%s::date)::timestamp AT TIME ZONE 'UTC'"
        end = "(%s::date + 1)::timestamp AT TIME ZONE 'UTC'"
        sql = {"gte": f"{col} >= {start}", "gt": f"{col} >= {end}", "lt": f"{col} < {start}",
               "lte": f"{col} < {end}", "eq": f"({col} >= {start} AND {col} < {end})"}[f.op]
        return sql, [day] * sql.count("%s"), d.entity
    if d.type == "boolean" and f.op in ("eq", "ne", "in", "not_in"):
        values = f.value if isinstance(f.value, (list, tuple)) else [f.value]
        if any(not isinstance(v, bool) for v in values):
            raise CompileError(f"chiều '{f.dimension}' (boolean): value là true hoặc false")
    if col_type == "text" and f.op in ("eq", "in", "ne", "not_in"):
        values = f.value if isinstance(f.value, (list, tuple)) else [f.value]
        if any(not isinstance(v, str) for v in values):
            raise CompileError(f"bộ lọc '{f.dimension}': giá trị phải là chữ")
    try:
        cond = Condition(column="x", op=f.op, value=list(f.value) if isinstance(f.value, tuple) else f.value)
    except ValueError as exc:
        raise CompileError(f"bộ lọc '{f.dimension}': giá trị không hợp lệ ({exc})") from None
    sql, params = pg_condition(col, col_type, cond)
    return sql, params, d.entity


# --- Measure ----------------------------------------------------------------------------------------------------


def expand_measures(m, names):
    """Measure được hỏi → danh sách measure cơ bản cần tính (derived được tách ra thành thành phần)."""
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


def _derived_sql(ms):
    """Formula → SQL trên các cột measure đã gộp; chia cho 0 ra NULL."""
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


def _measure_parts(m, name, idx):
    """→ (biểu thức giá trị hoặc None, (sql điều kiện, params) hoặc None, entity cần join cho cột)."""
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


def _agg_sql(m, name, idx, has_value, has_cond):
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


def _result_type(m, name):
    """Kiểu PostgreSQL của kết quả measure gốc. Dùng cho NULL giữ chỗ khi UNION ALL nhiều entity: NULL không kiểu ở
    hai nhánh đầu bị suy thành text rồi va với số ở nhánh sau."""
    ms = m.measures[name]
    if ms.agg in ("count", "count_distinct"):
        return "bigint"
    if ms.agg == "percentile":
        return "double precision"
    owner, col = measure_column(m, ms)
    col_type = m.entities[owner].columns[col]
    if ms.agg in ("min", "max"):
        return PG_TYPES[col_type]
    return "double precision" if col_type == "float" else "numeric"     # sum/avg của bigint/numeric ra numeric


# --- Ghép câu ---------------------------------------------------------------------------------------------------


def _entity_query(m, dataset, base, measures, groups, filters):
    """Câu con cho các measure cùng entity gốc → (sql, params, fanout)."""
    tree = _JoinTree(m, dataset, base)
    params = []
    select = []
    for i, (label, order, entity) in enumerate(groups):
        tree.need(entity)
        select.append(f"{label} AS {q(f'g{i}')}")
        if order:
            select.append(f"{order} AS {q(f'o{i}')}")
    # Chỉ một measure đếm giá trị khác nhau: lấy DISTINCT (nhóm, giá trị) trước rồi COUNT — PostgreSQL gộp bằng
    # hash thay vì sắp xếp từng nhóm như COUNT(DISTINCT) (số phiên theo loại sự kiện, 2,4 triệu dòng: 16 → ~2 s).
    distinct_only = len(measures) == 1 and m.measures[measures[0][1]].agg == "count_distinct"
    if not distinct_only:
        for j, col in enumerate(m.entities[base].key_columns):
            select.append(f"{alias(base)}.{q(col)} AS {q(f'_k{j}')}")
    aggs = []
    for idx, name in measures:
        value, cond, owner = _measure_parts(m, name, idx)
        tree.need(owner)
        if value:
            select.append(f"{value} AS {q(f'v{idx}')}")
        if cond:
            select.append(f"({cond[0]}) AS {q(f'c{idx}')}")
            params += cond[1]
        agg = _agg_sql(m, name, idx, value is not None, cond is not None)
        if distinct_only:
            agg = agg.replace("COUNT(DISTINCT ", "COUNT(")
        aggs.append(f"{agg} AS {q(name)}")
    where, where_params = [], []
    for sql, p, entity in filters:
        tree.need(entity)
        where.append(sql)
        where_params += p
    params += where_params
    inner = f"SELECT {'DISTINCT ' if tree.fanout or distinct_only else ''}{', '.join(select)} {tree.from_sql()}"
    if where:
        inner += " WHERE " + " AND ".join(where)
    group_cols = []
    for i, (_, order, _) in enumerate(groups):
        group_cols.append(q(f"g{i}"))
        if order:
            group_cols.append(q(f"o{i}"))
    outer_select = group_cols + aggs
    sql = f"SELECT {', '.join(outer_select)} FROM ({inner}) s"
    if group_cols:
        sql += " GROUP BY " + ", ".join(group_cols)
    return sql, params, tree.fanout


def compile_stats(m, dataset, req: Request, apply_scope=True) -> Compiled:
    """apply_scope=False: giữ cả bộ lọc trùng scope của measure (để `reconcile` kiểm khai báo scope)."""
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
    groups = [dimension_sql(m, g.dimension, g.grain) for g in req.group_by]
    filters = [filter_sql(m, f) for f in req.filters]
    base_measures = expand_measures(m, req.measures)
    by_entity = {}
    for idx, name in enumerate(base_measures):
        by_entity.setdefault(m.measures[name].entity, []).append((idx, name))

    parts, params, fanout = [], [], {}
    dropped = {}            # chỉ số bộ lọc → measure (gốc) không áp bộ lọc đó vì trùng scope
    grouped = {g.dimension for g in req.group_by}   # nhóm theo đúng chiều đó: giữ bộ lọc, không thì hiện nhóm trái lọc
    for base, measures in by_entity.items():
        keep = []
        for i, (f, f_sql) in enumerate(zip(req.filters, filters)):
            if apply_scope and f.dimension not in grouped and all(scope_redundant(m, name, f) for _, name in measures):
                dropped.setdefault(i, []).extend(name for _, name in measures)
            else:
                keep.append(f_sql)
        sql, p, fo = _entity_query(m, dataset, base, measures, groups, keep)
        parts.append((sql, measures))
        params += p
        for _, name in measures:
            fanout[name] = fo

    group_cols = []
    for i, (_, order, _) in enumerate(groups):
        group_cols.append(q(f"g{i}"))
        if order:
            group_cols.append(q(f"o{i}"))
    if len(parts) == 1:
        combined = parts[0][0]
    else:   # nhiều entity gốc: UNION ALL rồi gộp theo nhóm (GROUP BY coi NULL bằng nhau, khác FULL JOIN)
        selects = []
        for sql, measures in parts:
            own = {name for _, name in measures}
            cols = group_cols + [q(n) if n in own else f"NULL::{_result_type(m, n)} AS {q(n)}"
                                 for n in base_measures]
            selects.append(f"SELECT {', '.join(cols)} FROM ({sql}) p")
        agg_cols = [f"MAX({q(n)}) AS {q(n)}" for n in base_measures]
        combined = (f"SELECT {', '.join(group_cols + agg_cols)} FROM ({' UNION ALL '.join(selects)}) u"
                    + (f" GROUP BY {', '.join(group_cols)}" if group_cols else ""))

    # Lớp cuối: measure được hỏi (derived tính ở đây), tỷ lệ, tổng số nhóm, sắp xếp, phân trang.
    out_groups = [f"{q(f'g{i}')} AS {q(g.dimension)}" for i, g in enumerate(req.group_by)]
    out_measures, share_columns, overlap = [], {}, {}
    partition = f"PARTITION BY {q('g0')}" if len(groups) == 2 else ""
    for name in req.measures:
        ms = m.measures[name]
        if ms.agg == "derived":
            out_measures.append(f"{_derived_sql(ms)} AS {q(name)}")
            parts_of = [v for k, v in formula_tokens(ms.formula) if k == "name"]
            overlap[name] = any(fanout[p] for p in parts_of)
            continue
        out_measures.append(f"{q(name)}")
        # Đếm giá trị khác nhau của cột không phải khóa (vd. số phiên theo loại sự kiện): một giá trị nằm được ở
        # nhiều nhóm dù không có fan-out.
        distinct_overlap = ms.agg == "count_distinct" and \
            [measure_column(m, ms)] != [(ms.entity, c) for c in m.entities[ms.entity].key_columns]
        overlap[name] = fanout[name] or (bool(groups) and distinct_overlap)
        if groups and ms.agg in ADDITIVE and not fanout[name]:
            col = f"{name}_share_percent"
            out_measures.append(f"ROUND((100.0 * {q(name)} / NULLIF(SUM({q(name)}) OVER ({partition}), 0))::numeric, 2) "
                                f"AS {q(col)}")
            share_columns[name] = col
    select = out_groups + out_measures
    direction = "DESC" if req.sort == "desc" else "ASC"
    first_measure = q(req.measures[0])
    # Bỏ nhóm không có dòng nào thỏa điều kiện của mọi measure được hỏi (đếm = 0, tổng/trung bình = NULL).
    nonempty = " OR ".join(f"{q(n)} > 0" if m.measures[n].agg in ("count", "count_distinct") else f"{q(n)} IS NOT NULL"
                           for n in base_measures)
    n_groups = f"COUNT(*) OVER () AS {q('_n_groups')}"
    if req.per_group is not None:
        # Top N mỗi nhóm của chiều đầu: đánh số trong từng nhóm theo measure đầu (derived: dùng biểu thức, vì
        # chưa có tên cột ở cùng lớp SELECT), rồi lọc ở lớp ngoài; tổng số nhóm đếm sau khi lọc.
        ms = m.measures[req.measures[0]]
        rank_key = _derived_sql(ms) if ms.agg == "derived" else first_measure
        keep_cols = [c for c in group_cols if c not in select]
        inner = select + keep_cols + [f"ROW_NUMBER() OVER (PARTITION BY {q('g0')} ORDER BY {rank_key} {direction} "
                                      f"NULLS LAST, {q('g1')} ASC NULLS LAST) AS {q('_rank')}"]
        outer = [q(g.dimension) for g in req.group_by] + [q(n) for n in req.measures] +             [q(c) for c in share_columns.values()]
        sql = (f"WITH r AS ({combined}), ranked AS (SELECT {', '.join(inner)} FROM r WHERE {nonempty}) "
               f"SELECT {', '.join(outer)}, {n_groups} FROM ranked WHERE {q('_rank')} <= %s")
        params.append(req.per_group)
    elif groups:
        sql = f"WITH r AS ({combined}) SELECT {', '.join(select + [n_groups])} FROM r WHERE {nonempty}"
    else:
        sql = f"WITH r AS ({combined}) SELECT {', '.join(select)} FROM r"

    if groups:
        order = []
        for i, g in enumerate(req.group_by):
            if req.rank == "overall":
                break
            _, ord_expr, _ = groups[i]
            d = m.dimensions[g.dimension]
            natural = d.type in ("time", "bucket")
            key = q(f"o{i}") if ord_expr else q(f"g{i}")
            if natural or (i == 0 and len(groups) == 2):
                order.append(f"{key} ASC NULLS LAST")
        order.append(f"{first_measure} {direction} NULLS LAST")
        order += [f"{q(f'g{i}')} ASC NULLS LAST" for i in range(len(groups))]
        sql += " ORDER BY " + ", ".join(dict.fromkeys(order))
        sql += " LIMIT %s OFFSET %s"
        params += [req.limit, req.offset]

    notes = []
    for name, is_overlap in overlap.items():
        if is_overlap and groups:
            what = m.entities[m.measures[name].entity].description
            notes.append(f"{name}: một {what} (hoặc một giá trị được đếm) có thể thuộc nhiều nhóm, nên không cộng "
                         "các nhóm với nhau; tổng thật xem totals.")
    notes += _scope_notes(m, req, dropped)
    notes += _downward_notes(m, req, {(n, req.filters[i].dimension) for i, names in dropped.items() for n in names})
    return Compiled(sql=sql, params=params, group_columns=[g.dimension for g in req.group_by],
                    measure_columns=list(req.measures), share_columns=share_columns, overlap=overlap, notes=notes)


def _downward_child(m, base, entity):
    """Entity cuối cùng đi xuống (một → nhiều) trên đường từ base tới entity; None nếu chỉ đi lên."""
    child = None
    for nxt, direction, _ in tree_path(m, base, entity) or []:
        if direction == "down":
            child = nxt
    return child


def _same_value(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return str(a).lower() == str(b).lower()
    return str(a) == str(b)


def scope_redundant(m, measure, f):
    """Bộ lọc f thừa với measure: measure khai báo scope {chiều: v} và f là eq v hoặc in [..., v, ...]."""
    ms = m.measures.get(measure)
    if ms is None or f.part is not None or f.dimension not in ms.scope:
        return False
    v = ms.scope[f.dimension]
    if f.op == "eq":
        return not isinstance(f.value, (list, tuple)) and _same_value(f.value, v)
    if f.op == "in":
        return isinstance(f.value, (list, tuple)) and any(_same_value(x, v) for x in f.value)
    return False


def _show(f):
    name = f"{f.dimension}:{f.part}" if f.part else f.dimension
    return f"'{name}' {f.op} {f.value}" if f.value is not None else f"'{name}' {f.op}"


def _scope_notes(m, req, dropped):
    notes = []
    for i, names in dropped.items():
        f = req.filters[i]
        each = ", ".join(f"{n} (chỉ gồm '{f.dimension}' = {m.measures[n].scope[f.dimension]})"
                         for n in dict.fromkeys(names))
        notes.append(f"{each}: bộ lọc {_show(f)} trùng phạm vi sẵn có nên không áp dụng; kết quả như không lọc "
                     "theo chiều này.")
    return notes


def _downward_notes(m, req, skip=frozenset()):
    """Lọc/nhóm theo chiều của entity "con" đổi nghĩa measure của entity "cha": tính mọi cha có ít nhất một con thỏa
    điều kiện (vd. tổng của cả <cha>, không chỉ phần gắn với <con> đó). Ghi rõ để mô hình không đọc nhầm.
    skip: {(measure, chiều)} — bộ lọc đã bỏ vì trùng scope, không ghi chú."""
    by_base = {}
    for name in req.measures:
        by_base.setdefault(m.measures[name].entity, []).append(name)
    notes = []
    for base, names in by_base.items():
        parent = m.entities[base].description
        for kind, dims in (("lọc", dict.fromkeys(f.dimension for f in req.filters)),
                           ("nhóm", dict.fromkeys(g.dimension for g in req.group_by))):
            for dim in dims:
                child = _downward_child(m, base, m.dimensions[dim].entity)
                shown = [n for n in names if kind == "nhóm" or not _skipped(m, n, dim, skip)]
                if child is None or not shown:
                    continue
                c = m.entities[child].description
                what = (f"tính TOÀN BỘ mỗi {parent} có ít nhất một {c} thỏa điều kiện" if kind == "lọc" else
                        f"mỗi {parent} được tính trọn vào mọi nhóm mà nó có ít nhất một {c}")
                notes.append(f"{', '.join(shown)}: {kind} theo '{dim}' (thuộc {c}; một {parent} có nhiều {c}) nên "
                             f"{what}, không phải chỉ phần gắn với {c} đó.")
    return notes


def _skipped(m, name, dim, skip):
    """Measure (cả derived: mọi thành phần) không áp bộ lọc theo dim vì trùng scope."""
    parts = expand_measures(m, [name])
    return all((p, dim) in skip for p in parts)


# --- Đọc yêu cầu từ dict (tool MCP, file reconcile.yaml) ---------------------------------------------------------

_REQUEST_KEYS = {"measures", "group_by", "filters", "sort", "limit", "offset", "rank", "per_group"}


def parse_request(data) -> Request:
    """{'measures': [...], 'group_by': ['<chiều>', '<chiều thời gian>:month'], 'filters': [{dimension, op, value}], ...}"""
    if not isinstance(data, dict):
        raise CompileError("yêu cầu phải là object")
    extra = set(data) - _REQUEST_KEYS
    if extra:
        raise CompileError(f"khóa không hợp lệ {sorted(extra)}; dùng {sorted(_REQUEST_KEYS)}")
    measures = data.get("measures") or []
    if isinstance(measures, str):
        measures = [measures]
    group_by = []
    for g in data.get("group_by") or []:
        if isinstance(g, dict):
            group_by.append(GroupBy(g.get("dimension"), g.get("grain")))
        else:
            dim, _, grain = str(g).partition(":")
            group_by.append(GroupBy(dim, grain or None))
    filters = []
    for f in data.get("filters") or []:
        if not isinstance(f, dict) or set(f) - {"dimension", "op", "value"} or "dimension" not in f or "op" not in f:
            raise CompileError(f"bộ lọc {f!r}: cần dạng {{dimension, op, value}}")
        dim, _, part = str(f["dimension"]).partition(":")
        filters.append(Filter(dim, f["op"], f.get("value"), part or None))
    return Request(list(measures), group_by, filters, data.get("sort", "desc"), int(data.get("limit", 50)),
                   int(data.get("offset", 0)), data.get("rank", "auto"), data.get("per_group"))
