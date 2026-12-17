"""4 tool của MCP DAC Ads. Hàm thường; mcp_server/ads_server.py đăng ký chúng với MCP server.

Gọi database qua db.run / db.export_csv (không import thẳng tên) để test thay được bằng hàm giả.
"""

import csv
import os
import re
import secrets
import tempfile
import time
from pathlib import Path
from typing import Literal

from mcp.server.mcpserver.exceptions import ToolError

from . import db
from .catalog import (DIMENSIONS, EXPORT_TTL_HOURS, FINE_TIME_DIMS, KNOWN_HEAVY, LOOKUP_SORTS, MAX_EXPORT_ROWS,
                      MAX_LIMIT, MAX_LOOKUP_CREATIVES, MEASURES, NOT_AVAILABLE, PERIOD_END, PERIOD_START, SCOPE_NOTE, VERIFICATION, Filters)
from .params import _choice, _filters, _like, _limit, _offset, _page
from .queries import build_advertiser_list_query, build_stats_query, build_where, split_plan, too_slow_message


def data_info() -> dict:
    """Tình trạng dữ liệu local và danh mục những gì hỏi được.

    Chỉ gọi khi người dùng hỏi dữ liệu mới đến đâu, đã nạp đủ chưa, hoặc hỏi "tôi hỏi được gì";
    câu hỏi số liệu thông thường không cần gọi. Nếu chưa có lượt `full` nào `success` thì database mới chỉ
    có dữ liệu mẫu, mọi số đếm nhỏ hơn thực tế.
    """
    crawls = db.run("SELECT crawl_id, mode, status, rows_fetched, rows_source, rows_invalid, "
                    "scope_regions, period_start, period_end, started_at, finished_at, "
                    "LEFT(error_message, 300) AS error_message "
                    "FROM crawl_log ORDER BY crawl_id DESC LIMIT 5")
    for row in crawls:
        row["scope_regions"] = list(row["scope_regions"] or [])
    try:
        facts = db.run("SELECT crawl_id, row_count, refreshed_at, seconds FROM ad_facts_refresh")
    except ToolError:
        facts = []
    return {
        "note": SCOPE_NOTE,
        "crawls": crawls,
        "facts_table": facts[0] if facts else None,
        "db_access": db.access(),
        "hint": ("mode=full là nạp đủ phạm vi; sample/pilot/full-test chỉ là mẫu nhỏ. Số liệu của tool lấy từ "
                 "bảng ad_facts dựng sau lượt crawl facts_table.crawl_id."),
        "measures": {k: v.description for k, v in MEASURES.items()},
        "group_by": {k: v.description for k, v in DIMENSIONS.items()},
        "filters": {k: v.description for k, v in Filters.model_fields.items()},
        "not_available": NOT_AVAILABLE,
    }


Measures = Literal[tuple(MEASURES)]
Dimensions = Literal[tuple(DIMENSIONS)]


def _id_total(measure, where):
    """Số ID khác nhau với cùng bộ lọc (mẫu số của percent_of_ids). Quá giờ thì bỏ qua, giữ kết quả chính."""
    sql, params, _ = build_stats_query(measure, [], where)
    try:
        rows = db.run(sql, params, cache=True)
    except db.QueryTooSlow:
        return None
    return rows[0]["value"] if rows else None


def _prepare(filters, group_by):
    """Phần chung của ads_stats và ads_export: kiểm bộ lọc, tra tên nhà quảng cáo, dựng WHERE."""
    f = _filters(filters)
    matched = None
    if f.advertiser_name:
        matched = db._resolve_advertisers(f.advertiser_name)
    where = build_where(f, [r["advertiser_id"] for r in matched] if matched is not None else None)
    group_by = list(group_by or [])
    for name in group_by:  # chuỗi ngày/tuần không lọc ngày: mặc định lọc theo kỳ dữ liệu
        dim = DIMENSIONS.get(name)
        if name in FINE_TIME_DIMS and not (getattr(f, f"{dim.time_col}_from") or getattr(f, f"{dim.time_col}_to")):
            where.clauses.append(f"{dim.time_col} BETWEEN %s AND %s")
            where.params.extend([PERIOD_START, PERIOD_END])
            where.notes.append(f"Không có bộ lọc ngày nên chỉ lấy {dim.time_col} trong 01–31/10/2026.")
    return f, matched, where, group_by


def ads_stats(measure: Measures = "creatives", group_by: list[Dimensions] | None = None,
              filters: Filters | None = None, sort: Literal["desc", "asc"] = "desc", limit: int = 10,
              offset: int = 0) -> dict:
    """Thống kê quảng cáo: đếm, phân bố, xếp hạng, tỷ lệ, chuỗi theo ngày/tuần/tháng, so sánh các vùng.

    Ghép 3 phần: measure (đếm gì) + group_by (nhóm theo gì, 0–2 chiều) + filters (lọc gì).
    Kết quả: rows (kèm share_percent, trừ khi một ID nằm được ở nhiều dòng), total (tổng các nhóm, cùng điều
    kiện), percent_of_ids + id_total (một chiều có trùng ID: % số ID khác nhau có mặt ở nhóm, cộng lại có thể
    quá 100%), note (cách đọc số — phải nhắc lại),
    n_groups (tổng số nhóm, không chỉ số dòng trả về), page (phân trang), matched_advertisers (khi lọc theo tên).

    measure: creatives (creative khác nhau), advertisers (nhà quảng cáo khác nhau), region_records
      (bản ghi vùng, cộng được giữa các vùng), records_with_bounds, avg_duration_days.
    group_by: region, region_set, region_count, advertiser, advertiser_location, verification_status,
      ad_format, topic, funded_by, is_grant, has_bounds, impression_group, duration_bucket,
      first_shown_day/week/month/year, last_shown_day/week. Với 2 chiều, share_percent tính trong từng nhóm
      của chiều đầu. Chiều ngày/tuần không có bộ lọc ngày thì tự lọc 01–31/10/2026.
    sort/limit: xếp theo số giảm dần (desc) hoặc tăng dần (asc); chiều thời gian xếp theo thời gian.
      limit 1–50 (chiều thời gian tới 100) là số dòng một trang, áp cho cả chiều 1 và chiều 2.
    offset: phân trang, bỏ qua bao nhiêu nhóm (hai chiều: nhóm của chiều 1), 0–1000. Kết quả có
      page={offset, limit, returned, total, has_more, next_offset}; trang sau gọi lại y hệt với
      offset=next_offset. Người dùng xin nhiều hơn 50 dòng (vd. top 500): trả trang đầu, nói rõ đang hiện
      1–50 trên tổng page.total, mời gõ "xem tiếp"; không tự gọi liền nhiều trang.
    Câu nặng (không lọc vùng) được server tự chia theo vùng rồi ghép, kết quả vẫn chính xác. Nếu vẫn quá
      giờ (hoặc là tổ hợp đã đo là chậm), lỗi trả về kèm kế hoạch trả lời từng phần (parts, merge_rule): gọi
      phần đầu rồi mời người dùng gõ "tiếp"/"tất cả"; không gọi lại y hệt.

    Ví dụ:
    - Tổng số nhà quảng cáo toàn phạm vi: measure=advertisers (không group_by). Theo vùng: group_by=[region].
    - Top 10 nhà quảng cáo ở Đức: measure=creatives, group_by=[advertiser], filters={region:[DE]}.
    - Zalando có bao nhiêu creative ở Đức: filters={advertiser_name:"zalando", region:[DE]}.
    - Top nhà quảng cáo trụ sở Việt Nam: group_by=[advertiser], filters={advertiser_location:[VN]}.
    - Tỷ lệ video ở Pháp: group_by=[ad_format], filters={region:[FR]}.
    - So sánh VIDEO giữa 3 vùng: group_by=[region], filters={ad_format:[VIDEO]}.
    - Creative chạy ở cả 3 vùng: filters={region_count:3}; phân bố theo tập vùng: group_by=[region_set].
    - Creative mới mỗi ngày tháng 10 tại Pháp: group_by=[first_shown_day], filters={region:[FR]}.
    - Đang chạy ngày 15/10 ở Đức: filters={region:[DE], active_from:"2026-10-15", active_to:"2026-10-15"}.
    - Tỷ lệ bản ghi có số lượt hiển thị theo vùng: measure=region_records, group_by=[region, has_bounds].
    - Phân bố lượt hiển thị ở Đức: group_by=[impression_group], filters={region:[DE]}.
    - Creative Google Ad Grants theo vùng: group_by=[region], filters={is_grant:true}.
    """
    started = time.monotonic()
    f, matched, where, group_by = _prepare(filters, group_by)
    sql, params, meta = build_stats_query(measure, group_by, where, sort, limit, offset)
    measured = KNOWN_HEAVY.get((measure, frozenset(group_by)))
    if measured and not f.model_dump(exclude_none=True):  # đúng điều kiện đã đo: cả phạm vi, không bộ lọc
        raise ToolError(too_slow_message(
            f"Câu này đã đo là chậm khi chạy cả phạm vi một lần ({measured}) nên không chạy cả khối.",
            split_plan(measure, group_by, f)))
    try:
        rows = db.run(sql, params, cache=True)
    except db.QueryTooSlow as exc:
        raise ToolError(too_slow_message(exc, split_plan(measure, group_by, f))) from None
    if offset == 0 and (not rows or (not group_by and rows[0]["value"] is None)):
        db._ensure_facts()

    result_rows, total, n_groups = [], None, None
    if not group_by:
        total = rows[0]["value"] if rows else 0
        result_rows = [{measure: total}]
    else:
        # Số liệu chung của cả kết quả lấy trước khi cắt trang (khối PAGE_WINDOW có thể rộng hơn trang).
        if rows:
            n_groups = rows[0]["n_groups"]
            if len(group_by) == 1 and meta["share"]:
                total = rows[0]["group_sum"]
        if meta["slice"]:
            rows = rows[meta["slice"][0]:meta["slice"][1]]
        names = db._names({r[f"g{group_by.index('advertiser') + 1}"] for r in rows}) if "advertiser" in group_by else {}
        for r in rows:
            out = {}
            for i, dim_name in enumerate(group_by):
                key = r[f"g{i + 1}"]
                out[dim_name] = key
                if dim_name == "advertiser":
                    out["advertiser_name"] = names.get(key)
            out[measure] = r["value"]
            if meta["share"] and r["group_sum"]:
                out["share_percent"] = round(100 * r["value"] / r["group_sum"], 2)
            result_rows.append(out)
        ordered = DIMENSIONS[group_by[0]].order
        if ordered and len(group_by) == 1:
            result_rows.sort(key=lambda row: ordered.index(row[group_by[0]]) if row[group_by[0]] in ordered else 99)

    # Một chiều mà một ID nằm được ở nhiều dòng: không có share_percent, thay bằng % trên số ID khác nhau
    # (cùng bộ lọc), để câu "bao nhiêu % nhà quảng cáo..." có số đúng mà mô hình không phải tự chia.
    id_total = None
    if len(group_by) == 1 and meta["share_overlap"] and result_rows:
        id_total = _id_total(measure, where)
        if id_total:
            for row in result_rows:
                row["percent_of_ids"] = round(100 * row[measure] / id_total, 2)
            meta["notes"].append(f"percent_of_ids = % trong id_total={id_total} {measure} khác nhau (cùng bộ lọc) "
                                 "có mặt ở nhóm đó; các nhóm cộng lại có thể quá 100%.")

    result = {
        "measure": measure,
        "group_by": group_by,
        "filters": f.model_dump(exclude_none=True, mode="json"),
        "note": " ".join([SCOPE_NOTE, *meta["notes"]]),
        "total": total,
        "n_groups": n_groups,
        "rows": result_rows,
        "elapsed_ms": round(1000 * (time.monotonic() - started)),
    }
    if id_total:
        result["id_total"] = id_total
    if group_by:
        # Trang tính theo nhóm của chiều 1 (một chiều: mỗi nhóm một dòng).
        returned = len({r[group_by[0]] for r in result_rows}) if len(group_by) == 2 else len(result_rows)
        known = n_groups or 0
        result["page"] = _page(offset, meta["limit"], returned, n_groups, offset + meta["limit"] < known)
        if offset and not result_rows:
            result["note"] += f" offset={offset} vượt quá số nhóm, không còn dòng nào."
    if matched is not None:
        result["matched_advertisers"] = matched
        if not matched:
            result["note"] += f" Không có nhà quảng cáo nào có tên chứa '{f.advertiser_name}'."
    return result


# File CSV nằm trong thư mục tạm của máy/container; server phục vụ qua GET /exports/<tên> (ads_server.py).
# Link dùng được trên máy chạy Docker (cổng 8000 chỉ mở cho 127.0.0.1, xem compose.yaml).
EXPORT_DIR = Path(os.environ.get("ADS_EXPORT_DIR") or Path(tempfile.gettempdir()) / "ads_exports")
EXPORT_BASE_URL = os.environ.get("ADS_EXPORT_BASE_URL", "http://localhost:8000").rstrip("/")
_EXPORT_NAME = re.compile(r"^ads_[a-z0-9_]+_\d{8}-\d{6}_[0-9a-f]{16}\.csv$")
SPLIT_EXPORT_HINT = ("Thêm bộ lọc rồi xuất lại; câu không lọc vùng thì xuất từng vùng (filters.region=[DE], rồi [FR], "
                     "[ES]), mỗi vùng một file. Không cộng creatives/advertisers giữa các file: một ID có thể chạy "
                     "ở nhiều vùng.")


def _expired(path):
    return time.time() - path.stat().st_mtime > EXPORT_TTL_HOURS * 3600


def _clean_old_exports():
    for path in EXPORT_DIR.glob("ads_*.csv"):
        try:
            if _expired(path):
                path.unlink()
        except OSError:
            pass  # file đang được tải hoặc vừa bị xóa: bỏ qua, lần sau dọn


def export_path(name):
    """Đường dẫn file CSV cho route tải về; None nếu tên lạ (chống đọc file khác), không có hoặc đã hết hạn."""
    if not _EXPORT_NAME.match(name):
        return None
    path = EXPORT_DIR / name
    if not path.is_file() or _expired(path):
        return None
    return path


def ads_export(measure: Measures = "creatives", group_by: list[Dimensions] | None = None,
               filters: Filters | None = None, sort: Literal["desc", "asc"] = "desc") -> dict:
    """Xuất TOÀN BỘ kết quả thống kê ra file CSV (mở bằng Excel), trả link tải; không giới hạn 50 dòng/trang.

    Dùng khi người dùng muốn cả danh sách, muốn file/Excel/CSV, hoặc muốn xem các hạng sâu hơn dòng ~1.000
    (ads_stats chỉ lật trang tới offset 1000), vd. "xuất tất cả nhà quảng cáo ở Đức", "hạng 5.000–5.100".
    Tham số giống ads_stats (measure, group_by 1–2 chiều, filters, sort); không có limit/offset. File có cột theo
    tên chiều nhóm, advertiser_name (khi nhóm theo advertiser), measure, share_percent (nếu ads_stats cũng có),
    cùng thứ tự với ads_stats; tối đa 1.000.000 dòng.

    Kết quả: url (link tải, hết hạn sau 24 giờ), rows (số dòng), columns, preview (5 dòng đầu), note.
    Trả lời: đưa link dạng markdown, nói số dòng và 5 dòng đầu; không chép dữ liệu file vào câu trả lời.

    Ví dụ: tất cả nhà quảng cáo ở Đức theo số creative: measure=creatives, group_by=[advertiser],
    filters={region:[DE]}.
    """
    started = time.monotonic()
    f, matched, where, group_by = _prepare(filters, group_by)
    sql, params, meta = build_stats_query(measure, group_by, where, sort, export=True)
    measured = KNOWN_HEAVY.get((measure, frozenset(group_by)))
    if measured and not f.model_dump(exclude_none=True):
        raise ToolError(f"Câu này đã đo là chậm khi chạy cả phạm vi ({measured}), không xuất được một lần. "
                        + SPLIT_EXPORT_HINT)
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    _clean_old_exports()
    name = f"ads_{measure}_by_{'_'.join(group_by)}_{time.strftime('%Y%m%d-%H%M%S')}_{secrets.token_hex(8)}.csv"
    path = EXPORT_DIR / name
    try:
        rows = db.export_csv(sql, params, str(path))
    except db.QueryTooSlow as exc:
        raise ToolError(f"{exc} {SPLIT_EXPORT_HINT}") from None
    if not rows:
        db._ensure_facts()
    with open(path, encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        preview = [row for _, row in zip(range(5), reader)]
        columns = reader.fieldnames or []

    notes = [SCOPE_NOTE, *meta["notes"], f"Link dùng được trên máy chạy hệ thống, hết hạn sau {EXPORT_TTL_HOURS} giờ."]
    if rows >= MAX_EXPORT_ROWS:
        notes.append(f"File dừng ở {MAX_EXPORT_ROWS:,} dòng đầu; lọc hẹp hơn để lấy phần còn lại.")
    if not rows:
        notes.append("Không có dòng nào khớp bộ lọc.")
    result = {
        "measure": measure,
        "group_by": group_by,
        "filters": f.model_dump(exclude_none=True, mode="json"),
        "url": f"{EXPORT_BASE_URL}/exports/{name}",
        "rows": rows,
        "columns": columns,
        "preview": preview,
        "note": " ".join(notes),
        "elapsed_ms": round(1000 * (time.monotonic() - started)),
    }
    if matched is not None:
        result["matched_advertisers"] = matched
    return result


def ads_lookup(what: Literal["advertisers", "creatives"], name: str | None = None,
               filters: Filters | None = None,
               sort: Literal["newest", "oldest", "last_seen", "longest", "most_impressions"] = "newest",
               limit: int = 10, offset: int = 0) -> dict:
    """Tra cứu chi tiết (không phải thống kê).

    what="advertisers": thông tin nhà quảng cáo. Mỗi dòng: advertiser_id, tên, tên pháp lý, nước đăng ký,
      trạng thái xác minh, số creative ở DE/FR/ES và tổng (creative khác nhau). Xếp theo tổng giảm dần.
      Có hai cách: tìm theo tên (name, tìm gần đúng), hoặc không có name mà liệt kê theo filters (vd.
      advertiser_location:[VN], verification_status, region, ad_format...); khi đó số creative chỉ tính
      creative thỏa bộ lọc và có thêm n_matches (tổng số nhà quảng cáo khớp). name chỉ dùng cho tên thật
      của nhà quảng cáo: "trụ sở Việt Nam" là filters.advertiser_location=[VN], không phải name="vietnam".
    what="creatives": liệt kê creative cụ thể kèm link xem quảng cáo, theo filters (giống ads_stats; tên nhà
      quảng cáo đặt ở filters.advertiser_name). Mỗi dòng là một creative tại một vùng: ngày ghi nhận đầu/cuối,
      khoảng lượt hiển thị, tập vùng. sort: newest, oldest, last_seen, longest (khoảng ghi nhận dài nhất),
      most_impressions (cận dưới lượt hiển thị lớn nhất).
    limit: số dòng một trang, 1–50 với advertisers, 1–20 với creatives (mặc định 10).
    offset: phân trang, 0–1000. Kết quả có page={offset, limit, returned, total, has_more, next_offset};
      trang sau gọi lại y hệt với offset=next_offset. Người dùng xin nhiều hơn một trang (vd. 200 quảng
      cáo): trả trang đầu, nói rõ đang hiện bao nhiêu dòng đầu, mời gõ "xem tiếp"; không tự gọi liền nhiều trang.

    Ví dụ: "Zalando đăng ký ở đâu, đã xác minh chưa?" → what=advertisers, name="zalando".
    "Cho xem vài nhà quảng cáo trụ sở Việt Nam" → what=advertisers, filters={advertiser_location:[VN]}.
    "Cho xem 5 quảng cáo video mới nhất của Booking ở Pháp" → what=creatives,
    filters={advertiser_name:"booking", ad_format:[VIDEO], region:[FR]}, sort=newest, limit=5.
    """
    _choice(what, ("advertisers", "creatives"), "what")
    _choice(sort, tuple(LOOKUP_SORTS), "sort")
    limit = _limit(limit, MAX_LOOKUP_CREATIVES if what == "creatives" else MAX_LIMIT)
    offset = _offset(offset)
    f = _filters(filters)
    started = time.monotonic()
    try:
        return _lookup(what, name, f, sort, limit, offset, started)
    except db.QueryTooSlow as exc:
        raise ToolError(f"{exc} KHÔNG gọi lại cùng tham số. Thêm bộ lọc (vùng, định dạng, chủ đề, khoảng ngày) "
                        "hoặc dùng sort=newest; nếu không rõ nên lọc gì thì hỏi người dùng, gợi ý 2–3 cách.") from None


def _lookup(what, name, f, sort, limit, offset, started):
    extra = None
    if what == "advertisers" and not (name or f.advertiser_name or f.advertiser_id):
        where = build_where(f)
        if not where.clauses:  # không có bộ lọc nào thật sự (kể cả danh sách rỗng): không liệt kê cả phạm vi
            raise ToolError(
                "what='advertisers' cần name (tên thật của nhà quảng cáo, vd. 'zalando'), filters.advertiser_id, "
                "hoặc ít nhất một bộ lọc để liệt kê (vd. filters={advertiser_location:[VN]} cho nhà quảng cáo "
                "trụ sở Việt Nam). Không đặt name là tên nước hay từ khóa chung để thay cho bộ lọc. Nếu câu "
                "hỏi chưa rõ muốn xem nhà quảng cáo nào, hỏi lại người dùng.")
        rows = db.run(*build_advertiser_list_query(where, limit, offset))
        # Trang rỗng do offset quá lớn thì không biết tổng (n_matches đi kèm từng dòng).
        n_matches = rows[0]["n_matches"] if rows else (0 if offset == 0 else None)
        extra = {"n_matches": n_matches,
                 "page": _page(offset, limit, len(rows), n_matches, offset + limit < (n_matches or 0))}
        for row in rows:
            row.pop("n_matches")
        note = " ".join([SCOPE_NOTE, *where.notes,
                         "Danh sách nhà quảng cáo có creative thỏa bộ lọc, xếp theo số creative thỏa bộ lọc "
                         "giảm dần (creative khác nhau; creatives_total nhỏ hơn hoặc bằng tổng ba vùng). "
                         "n_matches là tổng số nhà quảng cáo khớp, không chỉ số dòng trả về."])
        if not rows:
            note += " Không có nhà quảng cáo nào khớp bộ lọc."
    elif what == "advertisers":
        if name or f.advertiser_name:
            pattern = _like(name or f.advertiser_name)
            match, params = "(a.advertiser_name ILIKE %s OR a.advertiser_legal_name ILIKE %s)", [pattern, pattern]
        else:
            match, params = "a.advertiser_id = ANY(%s)", [list(f.advertiser_id)]
        # Bộ lọc thuộc về nhà quảng cáo vẫn áp dụng khi tìm theo tên (vd. tên chứa "hasaki" và trụ sở VN).
        if f.advertiser_location:
            match += " AND a.advertiser_location = ANY(%s)"
            params.append([c.strip().upper() for c in f.advertiser_location])
        if f.verification_status:
            match += " AND a.verification_status = %s"
            params.append(_choice(f.verification_status.strip().upper(), VERIFICATION, "verification_status"))
        rows = db.run(
            "WITH m AS (SELECT * FROM advertisers a WHERE " + match + " LIMIT 200) "
            "SELECT m.advertiser_id, m.advertiser_name, m.advertiser_legal_name, m.advertiser_location, "
            "m.verification_status, COUNT(*) FILTER (WHERE x.region_code = 'DE') AS creatives_de, "
            "COUNT(*) FILTER (WHERE x.region_code = 'FR') AS creatives_fr, "
            "COUNT(*) FILTER (WHERE x.region_code = 'ES') AS creatives_es, "
            "COUNT(*) FILTER (WHERE x.is_primary) AS creatives_total "
            "FROM m LEFT JOIN ad_facts x ON x.advertiser_id = m.advertiser_id "
            "GROUP BY 1, 2, 3, 4, 5 ORDER BY creatives_total DESC, m.advertiser_name, m.advertiser_id "
            "LIMIT %s OFFSET %s",
            [*params, limit + 1, offset])
        extra = {"page": _page(offset, limit, min(len(rows), limit), None, len(rows) > limit)}
        rows = rows[:limit]
        note = (SCOPE_NOTE + " Số creative đếm creative khác nhau; một creative có thể chạy ở nhiều vùng nên "
                "creatives_total nhỏ hơn hoặc bằng tổng ba vùng.")
        if not rows:
            note += " Không tìm thấy nhà quảng cáo nào khớp."
    else:
        matched = db._resolve_advertisers(f.advertiser_name) if f.advertiser_name else None
        where = build_where(f, [r["advertiser_id"] for r in matched] if matched is not None else None)
        where_sql = (" WHERE " + " AND ".join(where.clauses)) if where.clauses else ""
        order = LOOKUP_SORTS[sort]
        # Khóa phụ (creative_id, region_code) để thứ tự cố định giữa các trang.
        rows = db.run(
            "SELECT x.creative_id, x.region_code, x.advertiser_id, a.advertiser_name, x.ad_format, x.topic, "
            "x.ad_funded_by, x.is_grant, x.first_shown, x.last_shown, x.lower_bound AS impressions_lower_bound, "
            "x.upper_bound AS impressions_upper_bound, x.region_set, c.creative_page_url "
            "FROM (SELECT * FROM ad_facts" + where_sql + " ORDER BY " + order +
            ", creative_id, region_code LIMIT %s OFFSET %s) x "
            "JOIN advertisers a ON a.advertiser_id = x.advertiser_id "
            "JOIN creatives c ON c.creative_id = x.creative_id "
            "ORDER BY " + order.replace("first_shown", "x.first_shown").replace("last_shown", "x.last_shown")
            .replace("lower_bound", "x.lower_bound") + ", x.creative_id, x.region_code",
            [*where.params, limit + 1, offset])
        extra = {"page": _page(offset, limit, min(len(rows), limit), None, len(rows) > limit)}
        rows = rows[:limit]
        note = " ".join([SCOPE_NOTE, *where.notes,
                         "Khoảng lượt hiển thị là của cả kỳ thống kê nguồn, không riêng tháng 10."])
        if matched is not None and not matched:
            note += f" Không có nhà quảng cáo nào có tên chứa '{f.advertiser_name}'."

    result = {"what": what, "note": note, "rows": rows, **(extra or {}),
              "elapsed_ms": round(1000 * (time.monotonic() - started))}
    if what == "creatives" and matched is not None:
        result["matched_advertisers"] = matched
    return result

