"""The 5 MCP tools shared by every dataset, built from the semantic model: describe, query, export, records, values.

build_tools(dataset) returns {name: (function, description)}. Argument types (measure/dimension/grain names) come from
model.yaml, so the tool schema lists exactly the valid values of that dataset. Tools reach the database through
db.run / db.export_csv so tests can replace them.
"""

import csv
from typing import Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from common.csv_export import EXPORT_TTL_HOURS, MAX_EXPORT_ROWS, ExportStore

from . import db, spec
from .compiler import (FILTER_OPS, PART_OPS, CompileError, Filter, GroupBy, Request, JoinTree, alias,
                       bucket_labels, compile_stats, dimension_sql, filter_sql, tree_path)
from .naming import q, schema_name

exports = ExportStore("DATAKIT_EXPORT", "datakit_exports")

MAX_ROWS = 50           # rows per page of query (time series: MAX_TIME_ROWS)
MAX_TIME_ROWS = 100
MAX_RECORDS = 20
MAX_VALUES = 50
MAX_OFFSET = 5000
SPLIT_PARTS = 12        # most parts listed in the split plan after a timeout
MAX_TEXT = 200          # records with several rows: longer strings are cut (a single row is returned in full)


def _cut_text(rows):
    """Cut strings longer than MAX_TEXT characters (in place); return the columns that were cut."""
    cut = set()
    for r in rows:
        for k, v in r.items():
            if isinstance(v, str) and len(v) > MAX_TEXT:
                r[k] = f"{v[:MAX_TEXT]}…(còn {len(v) - MAX_TEXT} ký tự)"
                cut.add(k)
    return sorted(cut)


def _round(value, fmt):
    if isinstance(value, float):
        return round(value, 2 if fmt in ("money", "decimal") else 4)
    return value


def _check_page(limit, offset, max_limit):
    if not 1 <= limit <= max_limit:
        raise ToolError(f"limit từ 1 đến {max_limit}; cần nhiều hơn thì lật trang bằng offset")
    if not 0 <= offset <= MAX_OFFSET:
        raise ToolError(f"offset từ 0 đến {MAX_OFFSET}. Muốn xem sâu hơn thì hỏi người dùng chọn: xuất toàn bộ ra file "
                        "CSV (tool export, cho câu thống kê), hoặc thêm bộ lọc cho hẹp lại")


def _measure_text(ms):
    """Measure description; with a scope, say it is already limited to it (no extra filter needed)."""
    if not ms.scope:
        return ms.description
    scope = ", ".join(f"{d} = {v}" for d, v in ms.scope.items())
    return f"{ms.description} [chỉ gồm {scope}; không cần lọc thêm theo {'các chiều' if len(ms.scope) > 1 else 'chiều'} này]"


def _page(offset, returned, total, limit):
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


def build_tools(dataset, model=None):
    m = model or spec.load_model(dataset)
    schema = q(schema_name(dataset))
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

    # --- describe -------------------------------------------------------------------------------------------

    def describe() -> dict:
        try:
            log = db.run(dataset, f"SELECT load_id, snapshot, source_created_at, finished_at, rows "
                                  f"FROM {schema}.load_log WHERE status = 'success' ORDER BY load_id DESC LIMIT 1")
        except ToolError as exc:
            log, error = [], str(exc)
        else:
            error = None
        dims = {}
        for name, d in m.dimensions.items():
            info = {"description": d.description, "type": d.type}
            if d.type == "time":
                info["grains"] = d.grains
            if d.type == "bucket":
                info["groups"] = bucket_labels(d, m.entities[d.entity].columns[d.column])
            dims[name] = info
        latest = log[0] if log else None
        return {
            "dataset": m.name, "title": m.title, "description": m.description.strip(),
            "data": ({"snapshot_at": latest["source_created_at"], "loaded_at": latest["finished_at"],
                      "rows": {k: v["snapshot_rows"] for k, v in (latest["rows"] or {}).items()}}
                     if latest else {"error": error or "chưa nạp lần nào thành công"}),
            "measures": {k: _measure_text(v) for k, v in m.measures.items()},
            "dimensions": dims,
            "filter_ops": {**{k: sorted(v) for k, v in FILTER_OPS.items()},
                           "time_part": sorted(PART_OPS)},
            "records_entities": {k: e.description for k, e in m.entities.items()},
            "not_available": m.not_available,
            "synonyms": m.synonyms,
        }

    # --- query ----------------------------------------------------------------------------------------------

    def _split_hint(req):
        hint = [f"Thu hẹp: thêm filters theo '{m.default_time}' (vd. một năm), bớt chiều nhóm hoặc bớt measure."
                if m.default_time else "Thu hẹp: thêm bộ lọc, bớt chiều nhóm hoặc bớt measure."]
        if m.split_by and all(f.dimension != m.split_by for f in req.filters):
            try:
                parts = [r["value"] for r in _values_rows(m.split_by, None, SPLIT_PARTS, 0)[0]]
            except ToolError:
                parts = []
            if parts:
                hint.append(f"Hoặc trả lời từng phần theo '{m.split_by}': gọi lại query y hệt, thêm filter "
                            f"{{dimension: '{m.split_by}', op: 'eq', value: <một giá trị>}}, lần lượt với {parts}. "
                            "Trả lời phần đầu, mời người dùng gõ 'tiếp' để xem phần sau. Không cộng ID khác nhau "
                            "giữa các phần.")
        return " ".join(hint)

    def query(measures: list[MeasureName], group_by: list[GroupName] | None = None,
              filters: list[FilterArg] | None = None, sort: Literal["desc", "asc"] = "desc", limit: int = 20,
              offset: int = 0, rank: Literal["auto", "overall"] = "auto", per_group: int | None = None) -> dict:
        groups = [GroupBy(*(g.split(":", 1) if ":" in g else (g, None))) for g in (group_by or [])]
        time_first = bool(groups) and m.dimensions[groups[0].dimension].type == "time"
        _check_page(limit, offset, MAX_TIME_ROWS if time_first else MAX_ROWS)
        req = Request(list(measures), groups, _filters(filters), sort, limit, offset, rank, per_group)
        try:
            comp = compile_stats(m, dataset, req)
            total_comp = compile_stats(m, dataset, Request(list(measures), [], req.filters)) if groups else None
        except CompileError as exc:
            raise ToolError(str(exc)) from None
        try:
            rows = db.run(dataset, comp.sql, comp.params, cache=True)
        except db.QueryTooSlow as exc:
            raise ToolError(f"{exc} {_split_hint(req)}") from None
        totals = None
        if total_comp is not None:
            try:
                totals = db.run(dataset, total_comp.sql, total_comp.params, cache=True)[0]
            except db.QueryTooSlow:
                totals = None
        elif rows:
            totals = rows[0]
        n_groups = rows[0].get("_n_groups", 0) if rows else 0
        fmt = {k: v.format for k, v in m.measures.items()}
        out_rows = []
        for r in rows:
            r.pop("_n_groups", None)
            for name in measures:
                if comp.overlap.get(name) and m.measures[name].agg in ("count", "count_distinct") and totals \
                        and totals.get(name):
                    r[f"{name}_percent_of_total"] = round(100 * r[name] / totals[name], 2)
            out_rows.append({k: _round(v, fmt.get(k)) for k, v in r.items()})
        notes = list(comp.notes)
        if any(r.get(g.dimension) is None for r in out_rows for g in groups):
            notes.append("Nhóm null: không có giá trị, hoặc không có dòng liên quan (vd. không liên kết được tới "
                         "bảng của chiều đó).")
        if len(groups) == 2 and rank == "auto" and per_group is None and n_groups > offset + len(out_rows):
            notes.append(f"Đang sắp theo '{groups[0].dimension}' trước rồi mới tới số đo, nên trang này KHÔNG phải top "
                         f"các cặp. Hỏi top cặp trên toàn bộ: gọi lại với rank='overall'; top N mỗi "
                         f"'{groups[0].dimension}': per_group=N.")
        if len(groups) == 2 and comp.share_columns:
            notes.append(f"share_percent tính trong từng nhóm của '{groups[0].dimension}'.")
        if any(k.endswith("_percent_of_total") for r in out_rows for k in r):
            notes.append("<measure>_percent_of_total = % trên tổng (totals) không nhóm; một dòng gốc có thể thuộc "
                         "nhiều nhóm nên cộng lại có thể quá 100%.")
        result = {"rows": out_rows,
                  "measures": {n: _measure_text(m.measures[n]) for n in measures},
                  "notes": notes}
        if groups:
            result["totals"] = ({k: _round(v, fmt.get(k)) for k, v in totals.items()} if totals
                                else "không tính được (quá giờ)")
            result["page"] = _page(offset, len(out_rows), n_groups, limit)
        return result

    # --- export ---------------------------------------------------------------------------------------------

    def export(measures: list[MeasureName], group_by: list[GroupName] | None = None,
               filters: list[FilterArg] | None = None, sort: Literal["desc", "asc"] = "desc",
               rank: Literal["auto", "overall"] = "auto", per_group: int | None = None) -> dict:
        groups = [GroupBy(*(g.split(":", 1) if ":" in g else (g, None))) for g in (group_by or [])]
        if not groups:
            raise ToolError("export cần group_by (1–2 chiều). Một con số tổng thì dùng query, không cần xuất file.")
        req = Request(list(measures), groups, _filters(filters), sort, MAX_EXPORT_ROWS, 0, rank, per_group)
        try:
            comp = compile_stats(m, dataset, req)
        except CompileError as exc:
            raise ToolError(str(exc)) from None
        # Wrap the query (already sorted, with LIMIT) to drop the internal _n_groups column; row order is kept.
        cols = comp.group_columns + comp.measure_columns + list(comp.share_columns.values())
        sql = f"SELECT {', '.join(q(c) for c in cols)} FROM ({comp.sql}) x"
        path = exports.new_path(dataset, "_".join(g.dimension for g in groups))
        try:
            n_rows = db.export_csv(dataset, sql, comp.params, str(path))
        except db.QueryTooSlow as exc:
            raise ToolError(f"{exc} {_split_hint(req)} Mỗi phần xuất một file.") from None
        with open(path, encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            preview = [row for _, row in zip(range(5), reader)]
            columns = reader.fieldnames or []
        notes = list(comp.notes)
        if len(groups) == 2 and comp.share_columns:
            notes.append(f"share_percent tính trong từng nhóm của '{groups[0].dimension}'.")
        notes.append(f"Link dùng được trên máy chạy hệ thống, hết hạn sau {EXPORT_TTL_HOURS} giờ.")
        if n_rows >= MAX_EXPORT_ROWS:
            notes.append(f"File dừng ở {MAX_EXPORT_ROWS:,} dòng đầu; thêm bộ lọc để lấy phần còn lại.")
        if not n_rows:
            notes.append("Không có dòng nào khớp bộ lọc.")
        return {"url": exports.url_for(path), "rows": n_rows, "columns": columns, "preview": preview,
                "measures": {n: _measure_text(m.measures[n]) for n in measures}, "notes": notes}

    # --- records --------------------------------------------------------------------------------------------

    def _upward_dims(entity):
        """Dimensions of parent entities (reachable upwards) -> exactly one value per row, shown with the record."""
        out = []
        for name, d in m.dimensions.items():
            if d.entity == entity:
                continue
            path = tree_path(m, entity, d.entity)
            if path and all(direction == "up" for _, direction, _ in path):
                out.append(name)
        return out

    def records(entity: EntityName, filters: list[FilterArg] | None = None, sort_by: str | None = None,
                sort: Literal["desc", "asc"] = "desc", limit: int = 10, offset: int = 0) -> dict:
        _check_page(limit, offset, MAX_RECORDS)
        ent = m.entities[entity]
        visible = [c for c in ent.columns if c not in ent.hidden]
        extra = _upward_dims(entity)
        display = JoinTree(m, dataset, entity)
        select = [f"{alias(entity)}.{q(c)} AS {q(c)}" for c in visible]
        for name in extra:
            label, _, owner = dimension_sql(m, name)
            display.need(owner)
            if name not in visible:
                select.append(f"{label} AS {q(name)}")
        params, where = [], []
        try:
            compiled = [filter_sql(m, f) for f in _filters(filters)]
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
                  "page": _page(offset, len(rows), total, limit)}
        cut = _cut_text(rows) if len(rows) > 1 else []
        if cut:
            result["notes"] = [f"Cột {', '.join(cut)} có chuỗi dài, đã cắt còn {MAX_TEXT} ký tự đầu. Xem đủ: gọi lại "
                               "records lọc đúng một bản ghi (hoặc limit=1)."]
        return result

    # --- values ---------------------------------------------------------------------------------------------

    def _values_rows(dimension, search, limit, offset):
        d = m.dimensions[dimension]
        label, order, entity = dimension_sql(m, dimension)
        base = f"FROM {schema}.{q(entity)} {alias(entity)}"
        params, where = [], ""
        if search:
            if d.type not in ("category",) or m.entities[entity].columns[d.column] != "text":
                raise ToolError(f"chiều '{dimension}' không tìm theo chữ được")
            sql, params, _ = filter_sql(m, Filter(dimension, "contains", search))
            where = f" WHERE {sql}"
        order_by = f"MIN({order}) ASC" if order else "COUNT(*) DESC, 1 ASC"
        sql = (f"SELECT {label} AS value, COUNT(*) AS rows, COUNT(*) OVER () AS {q('_total')} {base}{where} "
               f"GROUP BY 1 ORDER BY {order_by} LIMIT %s OFFSET %s")
        rows = db.run(dataset, sql, params + [limit, offset], cache=True)
        total = rows[0]["_total"] if rows else 0
        for r in rows:
            r.pop("_total", None)
        return rows, total

    def values(dimension: DimName, search: str | None = None, limit: int = 20, offset: int = 0) -> dict:
        _check_page(limit, offset, MAX_VALUES)
        d = m.dimensions[dimension]
        entity = m.entities[d.entity]
        if d.type == "time":
            col = f"{alias(d.entity)}.{q(d.column)}"
            row = db.run(dataset, f"SELECT MIN({col}) AS min, MAX({col}) AS max, COUNT(*) FILTER (WHERE {col} IS "
                                  f"NULL) AS nulls FROM {schema}.{q(d.entity)} {alias(d.entity)}", cache=True)[0]
            return {"dimension": dimension, "type": "time", "grains": d.grains, **row}
        rows, total = _values_rows(dimension, search, limit, offset)
        return {"dimension": dimension, "description": d.description,
                "note": f"rows = số {entity.description} có giá trị này; null = không có giá trị.",
                "values": rows, "page": _page(offset, len(rows), total, limit)}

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
