"""What a query asks for (Request) and what the compiler returns (Compiled)."""

from dataclasses import dataclass, field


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
