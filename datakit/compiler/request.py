"""What a query asks for (Request) and what the compiler returns (Compiled)."""

from dataclasses import dataclass, field


class CompileError(ValueError):
    """The request does not fit the model (wrong name, unusable operator...). The message lists the valid choices."""


@dataclass(frozen=True)
class GroupBy:
    dimension: str
    grain: str | None = None        # time dimensions only


@dataclass(frozen=True)
class Filter:
    dimension: str
    op: str
    value: object = None
    part: str | None = None         # filter by a part of a time dimension: hour_of_day, day_of_week


@dataclass
class Request:
    measures: list
    group_by: list = field(default_factory=list)
    filters: list = field(default_factory=list)
    sort: str = "desc"
    limit: int = 50
    offset: int = 0
    rank: str = "auto"              # two dimensions: auto (by the first dimension, then value) | overall (top pairs)
    per_group: int | None = None    # two dimensions: keep the first N rows of each group of the first dimension


@dataclass
class Compiled:
    sql: str
    params: list
    group_columns: list         # names of the group columns in the result
    measure_columns: list
    share_columns: dict         # measure -> share_percent column (additive measures without overlap only)
    overlap: dict               # measure -> True if one base row can belong to several groups
    notes: list


_REQUEST_KEYS = {"measures", "group_by", "filters", "sort", "limit", "offset", "rank", "per_group"}


def parse_request(data) -> Request:
    """{'measures': [...], 'group_by': ['<dimension>', '<time dimension>:month'], 'filters': [...], ...}"""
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
