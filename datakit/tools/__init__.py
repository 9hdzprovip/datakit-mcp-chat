"""The 5 MCP tools shared by every dataset, built from the semantic model: describe, query, export, records, values.

Argument types (measure/dimension/grain names) come from model.yaml, so the tool schema lists exactly the valid values
of that dataset. Tools reach the database through db.run / db.export_csv so tests can replace them.

- describe.py, stats.py (query and export), records.py, values.py: what each tool does.
- shared.py: limits, paging, rounding, valid group_by/filter names.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .. import spec
from ..compiler import FILTER_OPS
from .describe import describe_dataset
from .records import find_records
from .shared import MAX_OFFSET, MAX_ROWS, filter_choices, group_choices, to_filter
from .stats import export_stats, exports, query_stats
from .values import list_values

__all__ = ["build_tools", "exports"]


def build_tools(dataset, model=None):
    """Return {name: (function, description)}. These functions only carry argument types; the modules do the work."""
    m = model or spec.load_model(dataset)
    MeasureName = Literal[tuple(m.measures)]
    GroupName = Literal[tuple(group_choices(m))]
    DimName = Literal[tuple(m.dimensions)]
    FilterDimName = Literal[tuple(filter_choices(m))]
    EntityName = Literal[tuple(m.entities)]
    all_ops = sorted(set().union(*FILTER_OPS.values()))
    Op = Literal[tuple(all_ops)]

    class FilterArg(BaseModel):
        """Một điều kiện lọc theo dimension; các điều kiện kết hợp bằng AND."""

        model_config = ConfigDict(extra="forbid")
        dimension: FilterDimName
        op: Op = Field("eq", description="eq, ne, in, not_in (value là danh sách), contains (chứa chữ, không phân "
                                         "biệt hoa thường), gt/gte/lt/lte (ngày YYYY-MM-DD), is_null, not_null. "
                                         "'<chiều>:hour_of_day': giờ 0–23; '<chiều>:day_of_week': 1–7 "
                                         "(1 = thứ Hai, 7 = Chủ nhật), vd. cuối tuần = in [6, 7]")
        value: str | int | float | bool | list[str | int | float | bool] | None = None

    def _filters(filters):
        return [to_filter(f.dimension, f.op, f.value) for f in (filters or [])]

    def describe() -> dict:
        return describe_dataset(dataset, m)

    def query(measures: list[MeasureName], group_by: list[GroupName] | None = None,
              filters: list[FilterArg] | None = None, sort: Literal["desc", "asc"] = "desc", limit: int = 20,
              offset: int = 0, rank: Literal["auto", "overall"] = "auto", per_group: int | None = None) -> dict:
        return query_stats(dataset, m, measures, group_by, _filters(filters), sort, limit, offset, rank, per_group)

    def export(measures: list[MeasureName], group_by: list[GroupName] | None = None,
               filters: list[FilterArg] | None = None, sort: Literal["desc", "asc"] = "desc",
               rank: Literal["auto", "overall"] = "auto", per_group: int | None = None) -> dict:
        return export_stats(dataset, m, measures, group_by, _filters(filters), sort, rank, per_group)

    def records(entity: EntityName, filters: list[FilterArg] | None = None, sort_by: str | None = None,
                sort: Literal["desc", "asc"] = "desc", limit: int = 10, offset: int = 0) -> dict:
        return find_records(dataset, m, entity, _filters(filters), sort_by, sort, limit, offset)

    def values(dimension: DimName, search: str | None = None, limit: int = 20, offset: int = 0) -> dict:
        return list_values(dataset, m, dimension, search, limit, offset)

    group_list = ", ".join(group_choices(m))
    return {
        "describe": (describe, f"Dataset '{m.title}': có những measure/dimension nào, dữ liệu nạp lúc nào, những gì "
                               "KHÔNG có. Gọi khi người dùng hỏi hỏi được gì, dữ liệu mới đến đâu, hoặc khi chưa rõ "
                               "dùng measure/dimension nào."),
        "query": (query, "Thống kê: đếm, tổng, trung bình, xếp hạng, phân bố, chuỗi theo thời gian, so sánh nhóm. "
                         "Ghép measures (tính gì, 1–3) + group_by (nhóm theo gì, 0–2; chiều thời gian ghi "
                         "'<chiều>:<grain>') + filters (lọc gì, AND). "
                         f"measures: {', '.join(m.measures)}. group_by: {group_list}. "
                         "Kết quả: rows (kèm <measure>_share_percent khi cộng được), totals (tổng thật không nhóm), "
                         "page (phân trang: has_more/next_offset), notes (phải đọc và nhắc lại)."),
        "export": (export, "Xuất TOÀN BỘ kết quả thống kê ra file CSV (mở bằng Excel), trả link tải; không giới hạn "
                           f"{MAX_ROWS} dòng/trang hay offset {MAX_OFFSET}. Tham số như query (measures, group_by 1–2 "
                           "chiều, filters, sort, rank, per_group), không có limit/offset; tối đa 1.000.000 dòng, cùng "
                           "thứ tự với query. Dùng khi người dùng muốn cả danh sách, muốn file/Excel/CSV, hoặc muốn "
                           "các hạng sâu hơn offset tối đa. Kết quả: url (hết hạn sau 24 giờ), rows, columns, preview "
                           "(5 dòng đầu), notes. Trả lời: đưa link dạng markdown, số dòng và vài dòng preview; không "
                           "chép dữ liệu file vào câu trả lời."),
        "records": (records, "Xem các dòng cụ thể của một entity (vd. vài đơn hàng, sản phẩm) kèm thuộc tính của "
                             "entity cha; có lọc, sắp xếp, phân trang. Không dùng để đếm (dùng query)."),
        "values": (values, "Giá trị có thật của một dimension (vd. danh mục, thương hiệu, nước), số dòng mỗi giá "
                           "trị; search để tìm gần đúng theo chữ. Dùng trước khi lọc nếu không chắc tên chính xác. "
                           "Chiều thời gian trả khoảng ngày nhỏ nhất–lớn nhất."),
    }
