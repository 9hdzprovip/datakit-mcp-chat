"""Validate and normalise the arguments sent by the model; errors are ToolErrors that list the valid values."""

from datetime import date

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidationError

from .catalog import MAX_LIMIT, MAX_OFFSET, REGIONS, Filters


def _region(region):
    """Normalise a region code; None means the full scope."""
    if region is None or not str(region).strip():
        return None
    code = str(region).strip().upper()
    if code not in REGIONS:
        raise ToolError(f"Vùng '{region}' không hợp lệ; chỉ hỗ trợ {', '.join(REGIONS)}.")
    return code


def _regions(values):
    """Normalised regions in REGIONS order; None when empty or when all 3 regions are given."""
    codes = {_region(v) for v in values or ()} - {None}
    if not codes or len(codes) == len(REGIONS):
        return None
    return [r for r in REGIONS if r in codes]


def _limit(limit, maximum=MAX_LIMIT):
    if not isinstance(limit, int) or not 1 <= limit <= maximum:
        raise ToolError(f"limit phải từ 1 đến {maximum} (số dòng một trang; xem tiếp bằng offset).")
    return limit


def _offset(offset):
    if not isinstance(offset, int) or not 0 <= offset <= MAX_OFFSET:
        raise ToolError(f"offset phải từ 0 đến {MAX_OFFSET}. Muốn xem sâu hơn thì hỏi người dùng chọn: xuất toàn bộ "
                        "ra file CSV (ads_export, cùng tham số), hoặc lọc hẹp lại (theo vùng, định dạng, chủ đề, "
                        "khoảng ngày...).")
    return offset


def _page(offset, limit, returned, total, has_more):
    """Paging block of a result; total=None when the total is not counted (creative list)."""
    return {"offset": offset, "limit": limit, "returned": returned, "total": total,
            "has_more": has_more, "next_offset": offset + limit if has_more else None}


def _day(value, name):
    try:
        return value if isinstance(value, date) else date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ToolError(f"{name} phải có dạng YYYY-MM-DD, nhận được: {value!r}.") from None


def _choice(value, options, name):
    if value not in options:
        raise ToolError(f"{name} '{value}' không hợp lệ; phải là một trong: {', '.join(options)}.")
    return value


def _filters(filters):
    """Accept Filters, a dict or None (direct calls from Python/tests); errors become ToolError."""
    if filters is None:
        return Filters()
    if isinstance(filters, Filters):
        return filters
    try:
        return Filters.model_validate(filters)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        raise ToolError(f"filters không hợp lệ ({problems}). Các trường hợp lệ: "
                        f"{', '.join(Filters.model_fields)}.") from None


def _like(text):
    """ILIKE pattern "contains text", with the user's wildcards escaped."""
    text = str(text).strip()
    if len(text) < 2:
        raise ToolError("Chuỗi tìm kiếm phải có ít nhất 2 ký tự.")
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
