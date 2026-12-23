"""SQL of group-by dimensions and filters. User values always go through %s parameters."""

from datetime import date

from ..conditions import pg_condition
from ..naming import q
from ..spec import Condition
from .joins import alias
from .request import CompileError

FILTER_OPS = {
    "category": {"eq", "ne", "in", "not_in", "contains", "is_null", "not_null"},
    "boolean": {"eq", "is_null", "not_null"},
    "bucket": {"eq", "ne", "in", "not_in", "is_null", "not_null"},
    "time": {"eq", "gte", "lte", "gt", "lt", "is_null", "not_null"},
}

# ISO weekdays (1 = Monday ... 7 = Sunday): labels when grouping, names accepted when filtering.
WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")
PART_OPS = {"eq", "ne", "in", "not_in", "gt", "gte", "lt", "lte"}
PART_RANGE = {"hour_of_day": (0, 23), "day_of_week": (1, 7)}


def _num(x):
    return str(int(x)) if float(x).is_integer() else str(x)


def bucket_labels(dim, col_type):
    """Bucket labels in order, e.g. bins [18, 25] -> ['< 18', '18–24', '25+'] (integer column)."""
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
    """CASE over the bins; values = labels (to display) or positions (to sort)."""
    parts = [f"WHEN {col} IS NULL THEN NULL"]
    for b, v in zip(dim.bins, values):
        parts.append(f"WHEN {col} < {_num(b)} THEN {v}")
    return f"CASE {' '.join(parts)} ELSE {values[-1]} END"


def _quote_literal(text):
    return "'" + text.replace("'", "''") + "'"


def dimension_sql(m, name, grain=None):
    """-> (label expression, sort expression or None, entity)."""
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
        if grain == "week" and d.week_start == "sunday":    # date_trunc('week') always starts on Monday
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
    """Hour/weekday filter value -> integer; weekdays also accept names ('thứ bảy', 'Chủ nhật')."""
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
    column = expr[1] or expr[0]        # weekday: filter on the number 1-7, not on the label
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
        # timestamp column: compare by UTC day, so 'lte 2024-01-31' includes the whole 31st.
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
