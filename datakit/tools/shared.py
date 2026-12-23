"""Limits and small helpers used by several tools."""

from mcp.server.mcpserver.exceptions import ToolError

from .. import spec
from ..compiler import Filter

MAX_ROWS = 50           # rows per page of query (time series: MAX_TIME_ROWS)
MAX_TIME_ROWS = 100
MAX_RECORDS = 20
MAX_VALUES = 50
MAX_OFFSET = 5000
MAX_TEXT = 200          # records with several rows: longer strings are cut (a single row is returned in full)


def cut_text(rows):
    """Cut strings longer than MAX_TEXT characters (in place); return the columns that were cut."""
    cut = set()
    for r in rows:
        for k, v in r.items():
            if isinstance(v, str) and len(v) > MAX_TEXT:
                r[k] = f"{v[:MAX_TEXT]}…(còn {len(v) - MAX_TEXT} ký tự)"
                cut.add(k)
    return sorted(cut)


def round_value(value, fmt):
    if isinstance(value, float):
        return round(value, 2 if fmt in ("money", "decimal") else 4)
    return value


def check_page(limit, offset, max_limit):
    if not 1 <= limit <= max_limit:
        raise ToolError(f"limit từ 1 đến {max_limit}; cần nhiều hơn thì lật trang bằng offset")
    if not 0 <= offset <= MAX_OFFSET:
        raise ToolError(f"offset từ 0 đến {MAX_OFFSET}. Muốn xem sâu hơn thì hỏi người dùng chọn: xuất toàn bộ ra file "
                        "CSV (tool export, cho câu thống kê), hoặc thêm bộ lọc cho hẹp lại")


def measure_text(ms):
    """Measure description; with a scope, say it is already limited to it (no extra filter needed)."""
    if not ms.scope:
        return ms.description
    scope = ", ".join(f"{d} = {v}" for d, v in ms.scope.items())
    return f"{ms.description} [chỉ gồm {scope}; không cần lọc thêm theo {'các chiều' if len(ms.scope) > 1 else 'chiều'} này]"


def page(offset, returned, total, limit):
    has_more = total is not None and offset + returned < total
    return {"offset": offset, "limit": limit, "returned": returned, "total": total, "has_more": has_more,
            "next_offset": offset + returned if has_more else None}


def group_choices(m):
    """Valid group_by values: dimension names and '<time dimension>:<grain>'."""
    out = []
    for name, d in m.dimensions.items():
        out.append(name)
        if d.type == "time":
            out += [f"{name}:{g}" for g in d.grains]
    return out


def filter_choices(m):
    """Valid filters[].dimension values: dimension names and '<time dimension>:hour_of_day|day_of_week'."""
    out = []
    for name, d in m.dimensions.items():
        out.append(name)
        if d.type == "time":
            out += [f"{name}:{g}" for g in d.grains if g in spec.PART_GRAINS]
    return out


def to_filter(dimension, op, value):
    dim, _, part = dimension.partition(":")
    return Filter(dim, op, value, part or None)
