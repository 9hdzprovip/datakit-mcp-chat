"""Dựng câu SQL cho các tool. Hàm thuần: không đụng database, test được đầy đủ.

Mọi giá trị người dùng đi qua tham số (%s); phần ghép vào chuỗi SQL chỉ lấy từ danh mục viết sẵn
(catalog) hoặc hằng số (mã vùng trong REGIONS).
"""

import json
from dataclasses import dataclass

from mcp.server.mcpserver.exceptions import ToolError

from common.csv_export import MAX_EXPORT_ROWS

from .catalog import (AUTO_SPLIT, DIMENSIONS, DURATION, FORMATS, HAS_BOUNDS, MAX_LIMIT, MAX_NAME_MATCHES,
                      MAX_ROWS, MAX_TIME_ROWS, MEASURES, PAGE_WINDOW, PERIOD_END, PERIOD_START, REGION_NAMES,
                      REGIONS, SORTS, VERIFICATION, Filters)
from .params import _choice, _like, _limit, _offset, _region, _regions


@dataclass
class Where:
    clauses: list
    params: list
    regions: list | None        # None = cả 3 vùng
    per_region: bool            # có bộ lọc theo thuộc tính riêng của từng vùng (ngày, lượt hiển thị)
    notes: list


def build_where(f: Filters, advertiser_ids=None):
    """Dựng điều kiện WHERE từ bộ lọc đã kiểm tra. advertiser_ids: kết quả tra advertiser_name."""
    clauses, params, notes = [], [], []
    per_region = False

    def add(sql, *values):
        clauses.append(sql)
        params.extend(values)

    regions = _regions(f.region)
    if regions:
        add("region_code = ANY(%s)", regions)
    if f.region_count is not None:
        add("region_count = %s", f.region_count)
    if f.region_set:
        codes = [c.strip().upper() for c in f.region_set.replace(",", "+").split("+") if c.strip()]
        add("region_set = %s", "+".join(sorted({_region(c) for c in codes})))
    ids = list(f.advertiser_id or [])
    if advertiser_ids is not None:
        ids = [i for i in advertiser_ids if not ids or i in ids]
        if not ids:
            ids = ["(không có)"]  # tên không khớp nhà quảng cáo nào: kết quả rỗng
    if ids:
        if len(ids) > MAX_NAME_MATCHES:
            raise ToolError(f"Tối đa {MAX_NAME_MATCHES} advertiser_id mỗi lần.")
        add("advertiser_id = ANY(%s)", ids)
    if f.advertiser_location:
        add("advertiser_location = ANY(%s)", [c.strip().upper() for c in f.advertiser_location])
    if f.verification_status:
        add("verification_status = %s",
            _choice(f.verification_status.strip().upper(), VERIFICATION, "verification_status"))
    if f.creative_id:
        add("creative_id = %s", f.creative_id.strip())
    if f.ad_format:
        add("ad_format = ANY(%s)", [_choice(v.strip().upper(), FORMATS, "ad_format") for v in f.ad_format])
    if f.topic:
        add("lower(topic) = ANY(%s)", [t.strip().lower() for t in f.topic])
    if f.funded_by:
        add("ad_funded_by ILIKE %s", _like(f.funded_by))
    if f.is_grant is not None:
        add("COALESCE(is_grant, FALSE) = %s", f.is_grant)

    if f.has_bounds is not None:
        add(f"{HAS_BOUNDS} = %s", f.has_bounds)
        per_region = True
    if f.min_impressions is not None:
        add("lower_bound >= %s", f.min_impressions)
        per_region = True
        notes.append("Lọc theo cận dưới lượt hiển thị của cả kỳ thống kê nguồn, không riêng tháng 10.")
    for col in ("first_shown", "last_shown"):
        start, end = getattr(f, f"{col}_from"), getattr(f, f"{col}_to")
        if start and end and start > end:
            raise ToolError(f"{col}_from phải không sau {col}_to.")
        if start:
            add(f"{col} >= %s", start)
        if end:
            add(f"{col} <= %s", end)
        if start or end:
            per_region = True
            if (start and start < PERIOD_START) or (end and end > PERIOD_END) or (end and end < PERIOD_START):
                notes.append(f"Khoảng {col} có ngày ngoài tháng 10/2026: chỉ gồm creative còn chạy trong "
                             "tháng 10, không phải toàn bộ creative của khoảng đó.")
    if f.active_from or f.active_to:
        start, end = f.active_from or f.active_to, f.active_to or f.active_from
        if start > end:
            raise ToolError("active_from phải không sau active_to.")
        add("first_shown <= %s AND last_shown >= %s", end, start)
        per_region = True
        notes.append("'Đang chạy' nghĩa là khoảng ghi nhận đầu–cuối có giao với khoảng ngày đã chọn; đây là "
                     "con số tối đa, nguồn không cho biết quảng cáo có hiển thị đúng từng ngày hay không.")
    for name, op in (("min_duration_days", ">="), ("max_duration_days", "<=")):
        value = getattr(f, name)
        if value is not None:
            add(f"{DURATION} {op} %s", value)
            per_region = True
    return Where(clauses, params, regions, per_region, notes)


# --- Dựng câu thống kê -------------------------------------------------------------------

def build_stats_query(measure, group_by, where: Where, sort="desc", limit=10, offset=0, split=None, export=False):
    """Trả (sql, params, meta). Hàm thuần: không đụng database, test được đầy đủ.

    offset: bỏ qua bao nhiêu nhóm (một chiều) hoặc bao nhiêu nhóm của chiều 1 (hai chiều).
    split: None = tự chia theo vùng với các kiểu trong AUTO_SPLIT; True/False = ép chia/không chia (để đo).
    export: câu cho ads_export, lấy mọi nhóm (tới MAX_EXPORT_ROWS) thay vì một trang; bỏ qua limit/offset.
    """
    offset = _offset(offset)
    _choice(measure, tuple(MEASURES), "measure")
    _choice(sort, SORTS, "sort")
    group_by = list(group_by or [])
    if len(group_by) > 2:
        raise ToolError("group_by tối đa 2 chiều.")
    for name in group_by:
        _choice(name, tuple(DIMENSIONS), "group_by")
    if len(set(group_by)) != len(group_by):
        raise ToolError("group_by không được lặp chiều.")
    dims = [DIMENSIONS[d] for d in group_by]
    if sum(1 for d in dims if d.time_col) > 1:
        raise ToolError("group_by chỉ được có một chiều thời gian.")
    if measure == "advertisers" and "advertiser" in group_by:
        raise ToolError("Không đếm nhà quảng cáo theo từng nhà quảng cáo; dùng measure=creatives.")
    if export and not dims:
        raise ToolError("ads_export cần group_by (1–2 chiều). Một con số tổng thì dùng ads_stats, không cần xuất file.")
    is_time = any(d.time_col for d in dims)
    limit = _limit(limit, MAX_TIME_ROWS if is_time else MAX_LIMIT)

    m = MEASURES[measure]
    clauses, params = list(where.clauses), list(where.params)
    single_region = where.regions is not None and len(where.regions) == 1
    per_region_dims = any(d.per_region for d in dims)
    notes = list(where.notes)

    # Cách đếm creative khác nhau rẻ nhất mà vẫn đúng:
    # - theo từng vùng (nhóm theo region hoặc lọc 1 vùng): mỗi creative một dòng mỗi vùng → COUNT(*);
    # - cả phạm vi, chỉ lọc/nhóm theo thuộc tính creative: lấy đúng dòng is_primary của mỗi creative;
    # - còn lại (vd. 2 vùng, hoặc lọc theo ngày trên cả phạm vi): SELECT DISTINCT rồi đếm.
    strategy = "plain"
    value_sql = m.sql
    creative_level = where.regions is None and not where.per_region and not per_region_dims
    if m.distinct:
        if measure == "creatives" and ("region" in group_by or single_region):
            value_sql = "COUNT(*)"
        elif measure == "creatives" and creative_level:
            value_sql = "COUNT(*)"
            clauses.append("is_primary")
        else:
            strategy = "distinct"
            if creative_level:  # nhà quảng cáo: chỉ cần một dòng mỗi creative, bớt khoảng 18% số dòng phải đọc
                clauses.append("is_primary")

    # Chia theo vùng (chỉ khi không lọc vùng): mỗi nhánh đọc một partition, nhóm/loại trùng trên tập nhỏ
    # rồi mới gộp, kết quả vẫn đúng tuyệt đối:
    # - concat: region là một chiều nhóm → mỗi nhóm thuộc đúng một vùng, nối các nhánh (UNION ALL);
    # - union: đếm ID khác nhau trên cả phạm vi → DISTINCT từng vùng, UNION để loại trùng giữa các vùng;
    # - sum: số cộng được (bản ghi vùng, creative qua dòng is_primary) → cộng kết quả các vùng.
    mode = None
    if where.regions is None and split is not False:
        if "region" in group_by:
            mode = "concat"
        elif strategy == "distinct":
            mode = "union"
        elif measure != "avg_duration_days":
            mode = "sum"
        if split is None and mode not in AUTO_SPLIT:
            mode = None
    branches = REGIONS if mode else (None,)
    params = params * len(branches)  # mỗi nhánh lặp lại tham số bộ lọc, đúng thứ tự xuất hiện

    def where_for(region):
        parts = clauses + ([f"region_code = '{region}'"] if region else [])  # region lấy từ REGIONS
        return (" WHERE " + " AND ".join(parts)) if parts else ""

    distinct_join = " UNION ALL " if mode == "concat" else " UNION "
    keys = [f"g{i + 1}" for i in range(len(dims))]
    meta = {"dims": group_by, "notes": notes, "overlap": False, "share": False, "split": mode,
            "offset": offset, "limit": limit, "slice": None}
    if not dims:
        if strategy == "distinct":
            inner = distinct_join.join(f"SELECT DISTINCT {m.sql} FROM ad_facts{where_for(r)}" for r in branches)
            sql = f"SELECT COUNT(*) AS value FROM ({inner}) x"
        elif mode == "sum":
            inner = " UNION ALL ".join(f"SELECT {value_sql} AS value FROM ad_facts{where_for(r)}" for r in branches)
            sql = f"SELECT SUM(value)::bigint AS value FROM ({inner}) x"
        else:
            sql = f"SELECT {value_sql} AS value FROM ad_facts{where_for(None)}"
        return sql, params, meta

    select_keys = ", ".join(f"{d.sql} AS {k}" for d, k in zip(dims, keys))
    key_list = ", ".join(keys)
    if strategy == "distinct":
        inner = distinct_join.join(f"SELECT DISTINCT {select_keys}, {m.sql} AS id FROM ad_facts{where_for(r)}"
                                   for r in branches)
        grouped = f"SELECT {key_list}, COUNT(*) AS value FROM ({inner}) x GROUP BY {key_list}"
    else:
        parts = [f"SELECT {select_keys}, {value_sql} AS value FROM ad_facts{where_for(r)} GROUP BY {key_list}"
                 for r in branches]
        if mode == "sum":
            grouped = (f"SELECT {key_list}, SUM(value)::bigint AS value FROM ({' UNION ALL '.join(parts)}) x "
                       f"GROUP BY {key_list}")
        else:
            grouped = " UNION ALL ".join(parts)

    direction = "ASC" if sort == "asc" else "DESC"

    def order_for(dim, key, value_col):
        # Chiều thời gian và chiều có thứ tự cố định sắp theo khóa; còn lại theo giá trị.
        return f"{key}" if dim.time_col or dim.order else f"{value_col} {direction}, {key}"

    if export:
        pass  # câu xuất file dựng ở cuối hàm, khi đã biết có share_percent hay không
    elif len(dims) == 1:
        # Lấy cả khối PAGE_WINDOW hạng chứa trang cần xem: các trang trong cùng khối dùng chung một câu SQL
        # (cache), nơi gọi cắt đúng trang theo meta["slice"].
        low = offset // PAGE_WINDOW * PAGE_WINDOW
        high = -(-(offset + limit) // PAGE_WINDOW) * PAGE_WINDOW
        ranked = (f"SELECT g1, value, SUM(value) OVER () AS group_sum, COUNT(*) OVER () AS n_groups, "
                  f"ROW_NUMBER() OVER (ORDER BY {order_for(dims[0], 'g1', 'value')}) AS rn FROM g")
        sql = (f"WITH g AS ({grouped}), r AS ({ranked}) "
               f"SELECT g1, value, group_sum, n_groups FROM r WHERE rn > %s AND rn <= %s ORDER BY rn")
        params.extend([low, high])
        meta["slice"] = (offset - low, offset - low + limit)
    else:
        # Hai chiều: trang gồm các nhóm hạng offset+1 … offset+limit của chiều 1 (theo tổng của nhóm), trong
        # mỗi nhóm lấy `limit` dòng đầu của chiều 2. share_percent tính trong từng nhóm của chiều 1.
        totals = "SELECT g1, g2, value, SUM(value) OVER (PARTITION BY g1) AS group_sum FROM g"
        ranked = (f"SELECT t.*, DENSE_RANK() OVER (ORDER BY {order_for(dims[0], 'g1', 'group_sum')}) AS rank1, "
                  f"ROW_NUMBER() OVER (PARTITION BY g1 ORDER BY {order_for(dims[1], 'g2', 'value')}) AS rn2 "
                  "FROM t")
        sql = (f"WITH g AS ({grouped}), t AS ({totals}), r AS ({ranked}), "
               "n AS (SELECT MAX(rank1) AS n_groups FROM r) "
               "SELECT g1, g2, value, group_sum, n.n_groups FROM r, n "
               "WHERE rank1 > %s AND rank1 <= %s AND rn2 <= %s ORDER BY rank1, rn2 LIMIT %s")
        params.extend([offset, offset + limit, limit, MAX_ROWS])

    # Một ID thuộc nhiều nhóm khi đếm khác nhau theo chiều riêng của từng vùng (gồm region) hoặc,
    # với nhà quảng cáo, theo bất kỳ chiều nào ngoài thuộc tính của chính nhà quảng cáo.
    advertiser_dims = {"advertiser_location", "verification_status"}
    overlap = m.distinct and (
        (measure == "creatives" and per_region_dims and not single_region)
        or (measure == "advertisers" and not set(group_by) <= advertiser_dims))
    # share_percent = giá trị / tổng các dòng cùng mẫu số (cả bảng; hai chiều: từng nhóm của chiều 1). Chỉ đọc
    # được là "x% số ID" khi mỗi ID nằm ở đúng một dòng của mẫu số, tức chiều cuối không làm ID bị đếm nhiều
    # lần. Nếu không thì tỷ lệ (và total một chiều, cùng mẫu số) dễ đọc nhầm nên không trả; tool tính thay
    # percent_of_ids trên số ID khác nhau (xem tools.ads_stats).
    last = group_by[-1] if group_by else None
    region_fixed = single_region or (len(group_by) == 2 and group_by[0] == "region")
    share_overlap = m.distinct and last is not None and (
        (measure == "creatives" and DIMENSIONS[last].per_region and not region_fixed)
        or (measure == "advertisers" and last not in advertiser_dims))
    if overlap:
        notes.append("Một ID có thể thuộc nhiều nhóm (vd. chạy ở nhiều vùng), nên tổng các nhóm lớn hơn số ID "
                     "khác nhau; không cộng các nhóm.")
    if share_overlap:
        notes.append("Không có share_percent/total: một ID có thể nằm ở nhiều dòng nên chia cho tổng các dòng "
                     "không ra tỷ lệ ID.")
    meta.update(overlap=overlap, share=measure != "avg_duration_days" and not share_overlap,
                share_overlap=share_overlap)
    if export:
        sql, params = _export_sql(measure, group_by, grouped, params, sort, meta["share"])
    return sql, params, meta


def _export_sql(measure, group_by, grouped, params, sort, share):
    """Câu cho ads_export: mọi nhóm (tới MAX_EXPORT_ROWS), cùng thứ tự với ads_stats, cột đặt theo tên chiều và
    thước đo, kèm tên nhà quảng cáo. share_percent chỉ có khi ads_stats cũng trả (mỗi ID nằm ở đúng một dòng)."""
    params = list(params)
    direction = "ASC" if sort == "asc" else "DESC"
    cols, joins, order = [], "", []
    for i, name in enumerate(group_by):
        key, dim = f"t.g{i + 1}", DIMENSIONS[name]
        cols.append(f'{key}::text AS "{name}"')  # tên cột lấy từ danh mục, không từ người dùng
        if name == "advertiser":
            cols.append('a.advertiser_name AS "advertiser_name"')
            joins = f" LEFT JOIN advertisers a ON a.advertiser_id = {key}"
        # Chiều 1 xếp theo tổng của nhóm (hai chiều) như ads_stats; chiều thời gian theo thời gian.
        value_col = "t.group_sum" if i == 0 and len(group_by) == 2 else "t.value"
        if dim.time_col:
            order.append(key)
        elif dim.order:
            order.append(f"array_position(%s::text[], {key}::text)")
            params.append(list(dim.order))
        else:
            order.append(f"{value_col} {direction}, {key}")
    cols.append(f't.value AS "{measure}"')
    if share:
        cols.append('ROUND(100.0 * t.value / NULLIF(t.group_sum, 0), 2) AS "share_percent"')
    partition = "PARTITION BY g1" if len(group_by) == 2 else ""
    sql = (f"WITH g AS ({grouped}), t AS (SELECT g.*, SUM(value) OVER ({partition}) AS group_sum FROM g) "
           f"SELECT {', '.join(cols)} FROM t{joins} ORDER BY {', '.join(order)} LIMIT %s")
    params.append(MAX_EXPORT_ROWS)
    return sql, params


def split_plan(measure, group_by, f: Filters):
    """Kế hoạch trả lời từng phần khi một câu ads_stats quá nặng: danh sách phần (mỗi phần một lời gọi nhỏ hơn)
    và cách trình bày/so sánh các phần.

    - Nhiều vùng (hoặc không lọc vùng): mỗi vùng một phần; chiều region (nếu có) thành chính vùng đó.
    - Một vùng, hai chiều: mỗi chiều một phần (hai bảng một chiều thay cho bảng chéo).
    - Một vùng, một chiều: không chia được nữa, phải hỏi người dùng thu hẹp.
    Mô hình gọi ngay phần đầu, người dùng gõ "tiếp"/"tất cả" để xem các phần sau (xem too_slow_message).
    Hàm thuần.
    """
    group_by = list(group_by or [])
    base = f.model_dump(exclude_none=True, mode="json")
    regions = _regions(f.region) or list(REGIONS)
    parts = []
    if len(regions) > 1:
        dims = [d for d in group_by if d != "region"]
        parts = [{"part": REGION_NAMES[r], "call": {"measure": measure, "group_by": dims,
                                                    "filters": {**base, "region": [r]}}} for r in regions]
        if "region" in group_by:
            merge = "Mỗi phần là đúng một vùng: số giữ nguyên, có thể đặt cạnh nhau thành cột theo vùng."
        elif MEASURES[measure].distinct:
            merge = (f"KHÔNG cộng {measure} giữa các vùng (một ID có thể chạy ở nhiều vùng). Trình bày số từng "
                     "vùng và nói rõ không có tổng toàn phạm vi.")
        elif measure == "avg_duration_days":
            merge = "Không cộng, không lấy trung bình của các vùng; trình bày số từng vùng."
        else:
            merge = f"{measure} cộng được giữa các vùng (bản ghi vùng không trùng nhau)."
    elif len(group_by) == 2:
        parts = [{"part": f"Bảng theo {DIMENSIONS[d].description}",
                  "call": {"measure": measure, "group_by": [d], "filters": base}} for d in group_by]
        merge = ("Hai bảng một chiều riêng, không dựng lại bảng chéo và không cộng chéo giữa hai bảng. Nói rõ "
                 "bảng chéo quá nặng.")
    else:
        merge = None
    ask = ("Hỏi người dùng thu hẹp, gợi ý 2–3 cách bằng lời thường: một định dạng (văn bản/hình ảnh/video), "
           "một chủ đề, một nước đăng ký, hoặc một khoảng ngày ngắn.")
    return {"parts": parts, "merge_rule": merge, "if_still_too_slow": ask}


def too_slow_message(reason, plan):
    """Lời báo khi câu quá nặng (quá giờ, hoặc tổ hợp đã đo là chậm): không gọi lại, trả lời từng phần theo
    kế hoạch (JSON) để mô hình làm theo."""
    if plan["parts"]:
        n = len(plan["parts"])
        steps = (f"KHÔNG gọi lại cùng tham số. Trả lời từng phần: gọi NGAY parts[0].call rồi trả lời phần đó, nói rõ "
                 f"\"phần 1/{n}\" và tên các phần còn lại, mời người dùng gõ \"tiếp\" (xem phần sau) hoặc \"tất cả\" "
                 "(chạy các phần còn lại). Chỉ gọi liền nhiều phần khi người dùng nói \"tất cả\" hoặc câu hỏi đòi "
                 "so sánh giữa các phần. Trình bày/so sánh các phần theo merge_rule. Phần nào vẫn quá giờ thì dừng: "
                 "nói rõ phần còn thiếu, rồi làm theo if_still_too_slow.")
    else:
        steps = "KHÔNG gọi lại cùng tham số. Không chia nhỏ hơn được nữa: làm theo if_still_too_slow."
    return f"{reason} {steps} Kế hoạch: {json.dumps(plan, ensure_ascii=False)}"


def build_advertiser_list_query(where: Where, limit=10, offset=0):
    """Liệt kê nhà quảng cáo có creative thỏa bộ lọc (ads_lookup what=advertisers không có name).

    Trả (sql, params). Mỗi dòng: thông tin nhà quảng cáo, số creative thỏa bộ lọc ở từng vùng và tổng
    (creative khác nhau), n_matches (tổng số nhà quảng cáo khớp, trước khi cắt trang). Hàm thuần.
    """
    limit = _limit(limit)
    offset = _offset(offset)
    # Cùng cách đếm với ads_stats: chỉ lọc thuộc tính creative trên cả phạm vi thì dòng is_primary là đủ.
    if where.regions is None and not where.per_region:
        total = "COUNT(*) FILTER (WHERE is_primary)"
    else:
        total = "COUNT(DISTINCT creative_id)"
    per_region = ", ".join(f"COUNT(*) FILTER (WHERE region_code = '{r}') AS creatives_{r.lower()}"
                           for r in REGIONS)
    where_sql = (" WHERE " + " AND ".join(where.clauses)) if where.clauses else ""
    sql = (f"WITH g AS (SELECT advertiser_id, {per_region}, {total} AS creatives_total "
           f"FROM ad_facts{where_sql} GROUP BY advertiser_id), "
           "r AS (SELECT g.*, COUNT(*) OVER () AS n_matches FROM g "
           "ORDER BY creatives_total DESC, advertiser_id LIMIT %s OFFSET %s) "
           "SELECT r.advertiser_id, a.advertiser_name, a.advertiser_legal_name, a.advertiser_location, "
           "a.verification_status, r.creatives_de, r.creatives_fr, r.creatives_es, r.creatives_total, "
           "r.n_matches FROM r JOIN advertisers a ON a.advertiser_id = r.advertiser_id "
           "ORDER BY r.creatives_total DESC, r.advertiser_id")
    return sql, [*where.params, limit, offset]
