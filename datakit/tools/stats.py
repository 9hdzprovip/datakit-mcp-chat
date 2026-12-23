"""query and export tools: compile a request, run it, and explain the numbers. query returns a page, export a CSV file."""

import csv

from mcp.server.mcpserver.exceptions import ToolError

from common.csv_export import EXPORT_TTL_HOURS, MAX_EXPORT_ROWS, ExportStore

from .. import db
from ..compiler import CompileError, GroupBy, Request, compile_stats
from ..naming import q
from .shared import MAX_ROWS, MAX_TIME_ROWS, check_page, measure_text, page, round_value
from .values import values_rows

exports = ExportStore("DATAKIT_EXPORT", "datakit_exports")

SPLIT_PARTS = 12        # most parts listed in the split plan after a timeout


def _groups(group_by):
    """'<dimension>' or '<time dimension>:<grain>' -> GroupBy."""
    return [GroupBy(*(g.split(":", 1) if ":" in g else (g, None))) for g in (group_by or [])]


def _split_hint(dataset, m, req):
    """What to do when the query is too slow: narrow it, or answer part by part along the model's split_by dimension."""
    hint = [f"Thu hẹp: thêm filters theo '{m.default_time}' (vd. một năm), bớt chiều nhóm hoặc bớt measure."
            if m.default_time else "Thu hẹp: thêm bộ lọc, bớt chiều nhóm hoặc bớt measure."]
    if m.split_by and all(f.dimension != m.split_by for f in req.filters):
        try:
            parts = [r["value"] for r in values_rows(dataset, m, m.split_by, None, SPLIT_PARTS, 0)[0]]
        except ToolError:
            parts = []
        if parts:
            hint.append(f"Hoặc trả lời từng phần theo '{m.split_by}': gọi lại query y hệt, thêm filter "
                        f"{{dimension: '{m.split_by}', op: 'eq', value: <một giá trị>}}, lần lượt với {parts}. "
                        "Trả lời phần đầu, mời người dùng gõ 'tiếp' để xem phần sau. Không cộng ID khác nhau "
                        "giữa các phần.")
    return " ".join(hint)


def _totals(dataset, total_query, rows):
    """Ungrouped values of the same measures; None when they take too long. Without groups, the only row is the total."""
    if total_query is None:
        return rows[0] if rows else None
    try:
        return db.run(dataset, total_query.sql, total_query.params, cache=True)[0]
    except db.QueryTooSlow:
        return None


def _add_percent_of_total(m, comp, measures, rows, totals):
    """For counts whose groups overlap there is no share_percent: add the percentage of the ungrouped total instead."""
    for name in measures:
        if comp.overlap.get(name) and m.measures[name].agg in ("count", "count_distinct") and totals \
                and totals.get(name):
            for r in rows:
                r[f"{name}_percent_of_total"] = round(100 * r[name] / totals[name], 2)


def _share_note(groups):
    return f"share_percent tính trong từng nhóm của '{groups[0].dimension}'."


def _query_notes(comp, req, rows, n_groups):
    groups, notes = req.group_by, list(comp.notes)
    if any(r.get(g.dimension) is None for r in rows for g in groups):
        notes.append("Nhóm null: không có giá trị, hoặc không có dòng liên quan (vd. không liên kết được tới "
                     "bảng của chiều đó).")
    if len(groups) == 2 and req.rank == "auto" and req.per_group is None and n_groups > req.offset + len(rows):
        notes.append(f"Đang sắp theo '{groups[0].dimension}' trước rồi mới tới số đo, nên trang này KHÔNG phải top "
                     f"các cặp. Hỏi top cặp trên toàn bộ: gọi lại với rank='overall'; top N mỗi "
                     f"'{groups[0].dimension}': per_group=N.")
    if len(groups) == 2 and comp.share_columns:
        notes.append(_share_note(groups))
    if any(k.endswith("_percent_of_total") for r in rows for k in r):
        notes.append("<measure>_percent_of_total = % trên tổng (totals) không nhóm; một dòng gốc có thể thuộc "
                     "nhiều nhóm nên cộng lại có thể quá 100%.")
    return notes


def query_stats(dataset, m, measures, group_by, filters, sort, limit, offset, rank, per_group):
    groups = _groups(group_by)
    time_first = bool(groups) and m.dimensions[groups[0].dimension].type == "time"
    check_page(limit, offset, MAX_TIME_ROWS if time_first else MAX_ROWS)
    req = Request(list(measures), groups, filters, sort, limit, offset, rank, per_group)
    try:
        comp = compile_stats(m, dataset, req)
        total_query = compile_stats(m, dataset, Request(list(measures), [], filters)) if groups else None
    except CompileError as exc:
        raise ToolError(str(exc)) from None
    try:
        rows = db.run(dataset, comp.sql, comp.params, cache=True)
    except db.QueryTooSlow as exc:
        raise ToolError(f"{exc} {_split_hint(dataset, m, req)}") from None
    totals = _totals(dataset, total_query, rows)
    n_groups = rows[0].get("_n_groups", 0) if rows else 0
    for r in rows:
        r.pop("_n_groups", None)
    _add_percent_of_total(m, comp, measures, rows, totals)

    def rounded(row):
        return {k: round_value(v, m.measures[k].format if k in m.measures else None) for k, v in row.items()}

    rows = [rounded(r) for r in rows]
    result = {"rows": rows,
              "measures": {n: measure_text(m.measures[n]) for n in measures},
              "notes": _query_notes(comp, req, rows, n_groups)}
    if groups:
        result["totals"] = rounded(totals) if totals else "không tính được (quá giờ)"
        result["page"] = page(offset, len(rows), n_groups, limit)
    return result


def export_stats(dataset, m, measures, group_by, filters, sort, rank, per_group):
    groups = _groups(group_by)
    if not groups:
        raise ToolError("export cần group_by (1–2 chiều). Một con số tổng thì dùng query, không cần xuất file.")
    req = Request(list(measures), groups, filters, sort, MAX_EXPORT_ROWS, 0, rank, per_group)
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
        raise ToolError(f"{exc} {_split_hint(dataset, m, req)} Mỗi phần xuất một file.") from None
    with open(path, encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        preview = [row for _, row in zip(range(5), reader)]
        columns = reader.fieldnames or []
    notes = list(comp.notes)
    if len(groups) == 2 and comp.share_columns:
        notes.append(_share_note(groups))
    notes.append(f"Link dùng được trên máy chạy hệ thống, hết hạn sau {EXPORT_TTL_HOURS} giờ.")
    if n_rows >= MAX_EXPORT_ROWS:
        notes.append(f"File dừng ở {MAX_EXPORT_ROWS:,} dòng đầu; thêm bộ lọc để lấy phần còn lại.")
    if not n_rows:
        notes.append("Không có dòng nào khớp bộ lọc.")
    return {"url": exports.url_for(path), "rows": n_rows, "columns": columns, "preview": preview,
            "measures": {n: measure_text(m.measures[n]) for n in measures}, "notes": notes}
