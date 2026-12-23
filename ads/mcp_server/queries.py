"""Build the SQL of the tools. Pure functions: no database access, fully testable.

User values always go through parameters (%s); text placed inside the SQL only comes from the catalog or from constants
(region codes in REGIONS).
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
    regions: list | None        # None = all 3 regions
    per_region: bool            # some filter depends on the region record (dates, impressions)
    notes: list


def build_where(f: Filters, advertiser_ids=None):
    """Build the WHERE clause from validated filters. advertiser_ids: result of the advertiser_name lookup."""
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
            ids = ["(không có)"]  # the name matches no advertiser: empty result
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


# --- Statistics query --------------------------------------------------------------------
# build_stats_query runs these steps in order: _check_group_by, _count_plan, _split_mode, then _total_sql (no group) or
# _grouped_sql + _page_sql/_export_sql, and _overlap to decide whether percentages make sense.

ADVERTISER_DIMS = {"advertiser_location", "verification_status"}    # attributes of the advertiser itself


@dataclass
class CountPlan:
    """How to compute the measure: value_sql per group, or (distinct=True) SELECT DISTINCT ids first, then COUNT(*)."""

    value_sql: str
    distinct: bool
    clauses: list       # WHERE clauses of the filters plus those the plan needs


def build_stats_query(measure, group_by, where: Where, sort="desc", limit=10, offset=0, split=None, export=False):
    """Return (sql, params, meta).

    offset: groups to skip (one dimension) or groups of dimension 1 to skip (two dimensions).
    split: None = split by region for the modes in AUTO_SPLIT; True/False = force it on/off (benchmarks).
    export: query for ads_export: every group (up to MAX_EXPORT_ROWS) instead of a page; ignores limit/offset.
    """
    offset = _offset(offset)
    _choice(measure, tuple(MEASURES), "measure")
    _choice(sort, SORTS, "sort")
    group_by = list(group_by or [])
    dims = _check_group_by(measure, group_by, export)
    limit = _limit(limit, MAX_TIME_ROWS if any(d.time_col for d in dims) else MAX_LIMIT)

    plan = _count_plan(measure, group_by, dims, where)
    mode = _split_mode(measure, group_by, where, plan, split)
    branches = REGIONS if mode else (None,)
    params = list(where.params) * len(branches)  # every branch repeats the filter parameters, in order of appearance
    notes = list(where.notes)
    meta = {"dims": group_by, "notes": notes, "overlap": False, "share": False, "split": mode,
            "offset": offset, "limit": limit, "slice": None}
    if not dims:
        return _total_sql(measure, plan, mode, branches), params, meta

    overlap, share_overlap = _overlap(measure, group_by, dims, where)
    if overlap:
        notes.append("Một ID có thể thuộc nhiều nhóm (vd. chạy ở nhiều vùng), nên tổng các nhóm lớn hơn số ID "
                     "khác nhau; không cộng các nhóm.")
    if share_overlap:
        notes.append("Không có share_percent/total: một ID có thể nằm ở nhiều dòng nên chia cho tổng các dòng "
                     "không ra tỷ lệ ID.")
    meta.update(overlap=overlap, share=measure != "avg_duration_days" and not share_overlap,
                share_overlap=share_overlap)

    grouped = _grouped_sql(measure, dims, plan, mode, branches)
    if export:
        sql, params = _export_sql(measure, group_by, grouped, params, sort, meta["share"])
    else:
        sql, page_params, meta["slice"] = _page_sql(dims, grouped, sort, limit, offset)
        params += page_params
    return sql, params, meta


def _check_group_by(measure, group_by, export):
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
    return dims


def _single_region(where):
    return where.regions is not None and len(where.regions) == 1


def _count_plan(measure, group_by, dims, where):
    """Cheapest correct way to count distinct creatives:

    - per region (grouped by region or one region filtered): one row per creative and region -> COUNT(*);
    - full scope, filtered/grouped only by creative attributes: use the is_primary row of each creative;
    - otherwise (e.g. 2 regions, or date filters on the full scope): SELECT DISTINCT, then count.
    """
    m = MEASURES[measure]
    if not m.distinct:
        return CountPlan(m.sql, False, where.clauses)
    if measure == "creatives" and ("region" in group_by or _single_region(where)):
        return CountPlan("COUNT(*)", False, where.clauses)
    creative_level = where.regions is None and not where.per_region and not any(d.per_region for d in dims)
    if creative_level:  # advertisers: one row per creative is enough, about 18% fewer rows to read
        return CountPlan("COUNT(*)", measure != "creatives", [*where.clauses, "is_primary"])
    return CountPlan("COUNT(*)", True, where.clauses)


def _split_mode(measure, group_by, where, plan, split):
    """Split by region (only without a region filter): each branch reads one partition, groups/deduplicates a smaller
    set, then the branches are merged. The result is exact:

    - concat: region is a group dimension -> every group belongs to one region, so append the branches (UNION ALL);
    - union: distinct IDs over the full scope -> DISTINCT per region, UNION removes duplicates between regions;
    - sum: additive values (region records, creatives through is_primary) -> add the regions up.
    """
    if where.regions is not None or split is False:
        return None
    if "region" in group_by:
        mode = "concat"
    elif plan.distinct:
        mode = "union"
    elif measure != "avg_duration_days":
        mode = "sum"
    else:
        mode = None
    return mode if split or mode in AUTO_SPLIT else None


def _where_sql(plan, region):
    parts = plan.clauses + ([f"region_code = '{region}'"] if region else [])  # region comes from REGIONS
    return (" WHERE " + " AND ".join(parts)) if parts else ""


def _total_sql(measure, plan, mode, branches):
    """One number, no group."""
    if plan.distinct:
        inner = (" UNION ALL " if mode == "concat" else " UNION ").join(
            f"SELECT DISTINCT {MEASURES[measure].sql} FROM ad_facts{_where_sql(plan, r)}" for r in branches)
        return f"SELECT COUNT(*) AS value FROM ({inner}) x"
    if mode == "sum":
        inner = " UNION ALL ".join(f"SELECT {plan.value_sql} AS value FROM ad_facts{_where_sql(plan, r)}"
                                   for r in branches)
        return f"SELECT SUM(value)::bigint AS value FROM ({inner}) x"
    return f"SELECT {plan.value_sql} AS value FROM ad_facts{_where_sql(plan, None)}"


def _grouped_sql(measure, dims, plan, mode, branches):
    """One row per group: g1[, g2], value."""
    keys = [f"g{i + 1}" for i in range(len(dims))]
    select_keys = ", ".join(f"{d.sql} AS {k}" for d, k in zip(dims, keys))
    key_list = ", ".join(keys)
    if plan.distinct:
        inner = (" UNION ALL " if mode == "concat" else " UNION ").join(
            f"SELECT DISTINCT {select_keys}, {MEASURES[measure].sql} AS id FROM ad_facts{_where_sql(plan, r)}"
            for r in branches)
        return f"SELECT {key_list}, COUNT(*) AS value FROM ({inner}) x GROUP BY {key_list}"
    parts = " UNION ALL ".join(
        f"SELECT {select_keys}, {plan.value_sql} AS value FROM ad_facts{_where_sql(plan, r)} GROUP BY {key_list}"
        for r in branches)
    if mode == "sum":
        return f"SELECT {key_list}, SUM(value)::bigint AS value FROM ({parts}) x GROUP BY {key_list}"
    return parts


def _page_sql(dims, grouped, sort, limit, offset):
    """One page of the groups -> (sql, extra params, slice of the returned rows that is the page or None)."""
    direction = "ASC" if sort == "asc" else "DESC"

    def order_for(dim, key, value_col):
        # Time dimensions and fixed-order dimensions sort by key; the others by value.
        return f"{key}" if dim.time_col or dim.order else f"{value_col} {direction}, {key}"

    if len(dims) == 1:
        # Fetch the whole PAGE_WINDOW block containing the page: pages of the same block share one (cached) query and
        # the caller cuts out the page with meta["slice"].
        low = offset // PAGE_WINDOW * PAGE_WINDOW
        high = -(-(offset + limit) // PAGE_WINDOW) * PAGE_WINDOW
        ranked = (f"SELECT g1, value, SUM(value) OVER () AS group_sum, COUNT(*) OVER () AS n_groups, "
                  f"ROW_NUMBER() OVER (ORDER BY {order_for(dims[0], 'g1', 'value')}) AS rn FROM g")
        sql = (f"WITH g AS ({grouped}), r AS ({ranked}) "
               f"SELECT g1, value, group_sum, n_groups FROM r WHERE rn > %s AND rn <= %s ORDER BY rn")
        return sql, [low, high], (offset - low, offset - low + limit)
    # Two dimensions: a page holds groups offset+1 ... offset+limit of dimension 1 (by group total), each with its
    # first `limit` rows of dimension 2. share_percent is computed inside each group of dimension 1.
    totals = "SELECT g1, g2, value, SUM(value) OVER (PARTITION BY g1) AS group_sum FROM g"
    ranked = (f"SELECT t.*, DENSE_RANK() OVER (ORDER BY {order_for(dims[0], 'g1', 'group_sum')}) AS rank1, "
              f"ROW_NUMBER() OVER (PARTITION BY g1 ORDER BY {order_for(dims[1], 'g2', 'value')}) AS rn2 "
              "FROM t")
    sql = (f"WITH g AS ({grouped}), t AS ({totals}), r AS ({ranked}), "
           "n AS (SELECT MAX(rank1) AS n_groups FROM r) "
           "SELECT g1, g2, value, group_sum, n.n_groups FROM r, n "
           "WHERE rank1 > %s AND rank1 <= %s AND rn2 <= %s ORDER BY rank1, rn2 LIMIT %s")
    return sql, [offset, offset + limit, limit, MAX_ROWS], None


def _overlap(measure, group_by, dims, where):
    """Can one ID sit in several groups? -> (overlap, share_overlap).

    overlap: distinct IDs grouped by a per-region dimension (region included) or, for advertisers, by anything that is
    not an attribute of the advertiser.

    share_overlap: share_percent = value / sum of the rows with the same denominator (the table; with two dimensions,
    the group of dimension 1). It reads as "x% of the IDs" only when each ID sits in exactly one row of the denominator,
    i.e. the last dimension does not repeat IDs. Otherwise the share (and the one-dimension total) would be misread, so
    they are left out and the tool returns percent_of_ids over distinct IDs instead (see tools.ads_stats).
    """
    if not MEASURES[measure].distinct:
        return False, False
    if measure == "advertisers":
        return not set(group_by) <= ADVERTISER_DIMS, group_by[-1] not in ADVERTISER_DIMS
    region_fixed = _single_region(where) or (len(group_by) == 2 and group_by[0] == "region")
    return (any(d.per_region for d in dims) and not _single_region(where),
            dims[-1].per_region and not region_fixed)


def _export_sql(measure, group_by, grouped, params, sort, share):
    """Query for ads_export: every group (up to MAX_EXPORT_ROWS) in the same order as ads_stats, columns named after the
    dimensions and the measure, plus the advertiser name. share_percent only when ads_stats returns it too.
    """
    params = list(params)
    direction = "ASC" if sort == "asc" else "DESC"
    cols, joins, order = [], "", []
    for i, name in enumerate(group_by):
        key, dim = f"t.g{i + 1}", DIMENSIONS[name]
        cols.append(f'{key}::text AS "{name}"')  # column names come from the catalog, never from the user
        if name == "advertiser":
            cols.append('a.advertiser_name AS "advertiser_name"')
            joins = f" LEFT JOIN advertisers a ON a.advertiser_id = {key}"
        # Dimension 1 sorts by group total (two dimensions) like ads_stats; time dimensions sort by time.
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
    """Plan to answer an ads_stats call that is too heavy part by part: the parts (one smaller call each) and how to
    present/compare them.

    - Several regions (or no region filter): one part per region; a region dimension becomes that region.
    - One region, two dimensions: one part per dimension (two one-dimension tables instead of a cross table).
    - One region, one dimension: cannot be split further, ask the user to narrow the question.
    The model calls the first part at once; the user types "tiếp"/"tất cả" for the rest (see too_slow_message).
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
    """Message for a query that is too heavy (timed out, or a pair known to be slow): do not call it again, answer part
    by part following the JSON plan.
    """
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
    """List advertisers having creatives that match the filters (ads_lookup what=advertisers without a name).

    Return (sql, params). Each row: advertiser details, matching creatives per region and in total (distinct
    creatives), n_matches (all matching advertisers, before paging).
    """
    limit = _limit(limit)
    offset = _offset(offset)
    # Counted like ads_stats: with only creative attributes filtered on the full scope, is_primary rows are enough.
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
