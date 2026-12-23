"""Study a source dataset BEFORE writing model.yaml: python -m datakit profile <name> --source <project.dataset>.

Only uses metadata and tabledata.list (free, no query). Samples are spread over the table, because its first rows are
often skewed (e.g. all with one status). Writes datasets/<name>/profile.json and profile.md, including the points a
person has to decide.

The analysis (analyze_*) is made of pure functions on list[dict], testable without BigQuery.
"""

import json
import re
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

from .connectors.bigquery import BQ_TO_MODEL

NULL_LIKE = {"null", "none", "n/a", "na", "nan", "-", "undefined", "nil"}
PII_NAME = re.compile(r"(^|_)(first_?name|last_?name|full_?name|email|e_?mail|phone|mobile|address|street|"
                      r"postal|zip|ip|ip_address|lat|latitude|lon|lng|longitude|geom|birth|dob|ssn|passport|"
                      r"password|token|x_coordinate|y_coordinate|coordinates?)(_|$)", re.I)
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I)
IPV4 = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")
LATLON = re.compile(r"^\(?\s*-?\d{1,3}\.\d+\s*,\s*-?\d{1,3}\.\d+\s*\)?$")
TOP = 8


def _singular(name):
    if name.endswith("ies"):
        return name[:-3] + "y"
    if name.endswith("s"):
        return name[:-1]
    return name


def analyze_column(name, bq_type, mode, values, now=None):
    """Statistics of one sampled column -> dict (with a list of warnings in 'flags')."""
    now = now or datetime.now(timezone.utc)
    n = len(values)
    present = [v for v in values if v is not None]
    flags = []
    info = {"type": bq_type, "model_type": BQ_TO_MODEL.get(bq_type), "mode": mode,
            "null_pct": round(100 * (n - len(present)) / n, 1) if n else None}
    if mode == "REPEATED" or bq_type in ("RECORD", "STRUCT"):
        flags.append("mảng/cấu trúc lồng nhau: chưa hỗ trợ trực tiếp, cần làm phẳng (vd. UNNEST trong source)")
        return {**info, "flags": flags}
    if info["model_type"] is None:
        flags.append(f"kiểu {bq_type} chưa hỗ trợ")
    hashable = [v if not isinstance(v, (list, dict)) else json.dumps(v, default=str) for v in present]
    counts = Counter(hashable)
    info["distinct_in_sample"] = len(counts)
    info["unique_in_sample"] = bool(present) and len(counts) == len(present) and len(present) == n
    if bq_type == "STRING":
        info["top"] = counts.most_common(TOP)
        null_like = {v: c for v, c in counts.items() if str(v).strip().casefold() in NULL_LIKE}
        if null_like:
            flags.append(f"chuỗi thay cho trống {null_like} → cân nhắc null_strings trong source.yaml")
        empty = sum(c for v, c in counts.items() if str(v).strip() == "")
        if empty:
            flags.append(f"{empty} chuỗi rỗng")
        if present and sum(bool(EMAIL.match(str(v))) for v in present) > 0.5 * len(present):
            flags.append("giá trị giống email → thông tin cá nhân")
        if present and sum(bool(IPV4.match(str(v))) for v in present) > 0.5 * len(present):
            flags.append("giá trị giống địa chỉ IP → thông tin cá nhân")
        if present and sum(bool(LATLON.match(str(v))) for v in present) > 0.5 * len(present):
            flags.append("giá trị giống tọa độ (vĩ độ, kinh độ) → vị trí chính xác")
    elif present and bq_type in ("INTEGER", "INT64", "FLOAT", "FLOAT64", "NUMERIC", "BIGNUMERIC", "DATE",
                                 "TIMESTAMP", "DATETIME"):
        info["min"], info["max"] = str(min(present)), str(max(present))
        if bq_type in ("INTEGER", "INT64", "BOOLEAN", "BOOL") or len(counts) <= TOP:
            info["top"] = counts.most_common(TOP) if len(counts) <= 50 else None
        if bq_type == "TIMESTAMP":
            future = sum(v > now for v in present if isinstance(v, datetime))
        elif bq_type == "DATE":
            future = sum(v > now.date() for v in present if isinstance(v, date))
        else:
            future = 0
        if future:
            flags.append(f"{future} giá trị ở tương lai (sau {now.date()})")
        if bq_type == "DATETIME":
            flags.append("DATETIME không có múi giờ: cần quyết định múi giờ trước khi dùng")
    elif present and bq_type in ("BOOLEAN", "BOOL"):
        info["top"] = counts.most_common(2)
    if PII_NAME.search(name):
        flags.append("tên cột giống thông tin cá nhân → mặc định KHÔNG nạp")
    return mask_personal({**info, "flags": flags})


PERSONAL_MARKERS = ("cá nhân", "tọa độ")


def mask_personal(info):
    """Column suspected to be personal data: drop its sample values (profile.json/md are committed to the repo)."""
    if any(m in f for f in info.get("flags", []) for m in PERSONAL_MARKERS):
        info = {k: v for k, v in info.items() if k not in ("top", "min", "max")}
        info["masked"] = True
    return info


def composite_keys(rows, columns, limit=3):
    """No unique single column: find column pairs that are non-null and unique in the sample, e.g. (object, week)."""
    found = []
    for i, a in enumerate(columns):
        for b in columns[i + 1:]:
            pairs = [(r.get(a), r.get(b)) for r in rows]
            if pairs and all(x is not None and y is not None for x, y in pairs) and len(set(pairs)) == len(pairs):
                found.append([a, b])
                if len(found) >= limit:
                    return found
    return found


def analyze_tables(tables):
    """tables: {table: {"columns": {column: info}, "rows": n}} -> keys, candidate foreign keys, ambiguous paths.

    Foreign keys are guessed in two ways: a name like `<parent>_id` (child.parent_id -> parents), or a column named like
    the only unique key of another table (child.<key> -> the table with that key, whatever its name).
    """
    keys = {}
    for t, info in tables.items():
        cols = info["columns"]
        cands = [c for c, ci in cols.items() if ci.get("unique_in_sample") and (c == "id" or c.endswith("id"))]
        cands += [c for c, ci in cols.items() if ci.get("unique_in_sample") and c not in cands]
        keys[t] = cands
    fks = []
    for t, info in tables.items():
        for c in info["columns"]:
            if not c.endswith("_id") or c in keys[t][:1]:
                continue
            stem = c[:-3]
            for other in tables:
                if other == t:
                    continue
                if stem in (other, _singular(other)) or stem.endswith("_" + _singular(other)) and \
                        _singular(other) in stem:
                    target_key = "id" if "id" in tables[other]["columns"] else (keys[other][:1] or [None])[0]
                elif keys[other][:1] == [c]:
                    target_key = c
                else:
                    continue
                if target_key:
                    fks.append({"from": f"{t}.{c}", "to": other, "to_key": target_key})
    # Several paths between two tables (a cycle in the undirected graph) -> a person drops one relationship per cycle.
    adjacent = {t: [] for t in tables}
    cycles = []
    for fk in fks:
        a, b = fk["from"].split(".")[0], fk["to"]
        path = _path(adjacent, a, b)
        if path is not None:
            cycles.append([*path, fk])
        adjacent[a].append((b, fk))
        adjacent[b].append((a, fk))
    return {"keys": keys, "foreign_keys": fks, "cycles": cycles}


def _path(adjacent, start, target):
    """Relationships on the path from start to target (undirected graph), None if not connected yet."""
    prev, queue = {start: None}, [start]
    while queue:
        node = queue.pop(0)
        if node == target:
            out = []
            while prev[node] is not None:
                node, fk = prev[node]
                out.append(fk)
            return out[::-1]
        for nxt, fk in adjacent[node]:
            if nxt not in prev:
                prev[nxt] = (node, fk)
                queue.append(nxt)
    return None


def to_markdown(source, result):
    lines = [f"# Profile {source}", "", f"Lập lúc {result['profiled_at']}, mẫu {result['sample_per_table']:,} dòng/bảng "
             "lấy rải trong bảng (tabledata.list, miễn phí). Số liệu trên mẫu, không phải toàn bảng.", ""]
    lines += ["| Bảng | Số dòng | GB | Sửa lần cuối | Khóa ứng viên |", "|---|---|---|---|---|"]
    for t, info in result["tables"].items():
        single = ", ".join(result["relations"]["keys"].get(t, [])[:3])
        pairs = ", ".join("(" + " + ".join(p) + ")" for p in info.get("composite_keys", []))
        lines.append(f"| {t} | {info['rows']:,} | {info['bytes'] / 1e9:.3f} | {info['modified'][:10]} | "
                     f"{single or (pairs + ' — khóa nhiều cột' if pairs else '—')} |")
    lines += ["", "## Quan hệ ứng viên (đoán theo tên cột `<bảng>_id` hoặc trùng tên khóa của bảng khác)", ""]
    for fk in result["relations"]["foreign_keys"]:
        lines.append(f"- {fk['from']} → {fk['to']}.{fk['to_key']}")
    if result["relations"]["cycles"]:
        lines += ["", "**Nhiều đường nối**: model chỉ cho một đường giữa hai bảng; mỗi vòng dưới đây phải bỏ một "
                  "quan hệ (thường bỏ lối tắt, giữ đường đi qua bảng có thêm thông tin):"]
        for i, cycle in enumerate(result["relations"]["cycles"], 1):
            lines.append(f"- Vòng {i}: " + "; ".join(f"{fk['from']} → {fk['to']}" for fk in cycle))
    lines += ["", "## Cột cần chú ý", ""]
    for t, info in result["tables"].items():
        for c, ci in info["columns"].items():
            for flag in ci.get("flags", []):
                lines.append(f"- `{t}.{c}`: {flag}")
    lines += ["", "## Chi tiết cột", ""]
    for t, info in result["tables"].items():
        lines += [f"### {t}", "", "| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |",
                  "|---|---|---|---|---|"]
        for c, ci in info["columns"].items():
            if ci.get("masked"):
                sample = "(ẩn: thông tin cá nhân)"
            elif ci.get("top"):
                sample = ", ".join(f"{v} ({n})" for v, n in ci["top"][:5])
            elif "min" in ci:
                sample = f"{ci['min']} – {ci['max']}"
            else:
                sample = ""
            lines.append(f"| {c} | {ci['type']}{'[]' if ci['mode'] == 'REPEATED' else ''} | {ci['null_pct']} | "
                         f"{ci.get('distinct_in_sample', '')} | {sample[:120]} |")
        lines.append("")
    return "\n".join(lines)


def profile_bigquery(source_dataset, tables=None, sample=20_000, chunks=40, client=None, progress=print):
    """chunks: number of sample chunks spread over the table. Tables are often stored by group (e.g. by area), so few
    chunks only see a few groups (5 chunks on the Chicago crime data saw 9 of 22 districts).
    """
    from google.cloud import bigquery

    from .settings import bq_project

    client = client or bigquery.Client(project=bq_project())
    names = tables or [t.table_id for t in client.list_tables(source_dataset)]
    out = {}
    for name in names:
        t = client.get_table(f"{source_dataset}.{name}")
        progress(f"  {name}: {t.num_rows:,} dòng, lấy mẫu ...")
        per_chunk = max(1, min(sample, t.num_rows or 0) // chunks)
        starts = sorted({int(i * max(0, (t.num_rows or 0) - per_chunk) / max(1, chunks - 1)) for i in range(chunks)})
        rows = []
        for start in starts:
            it = client.list_rows(t, start_index=start, max_results=per_chunk)
            rows += [dict(r.items()) for r in it]
        cols = {f.name: analyze_column(f.name, f.field_type, f.mode, [r.get(f.name) for r in rows])
                for f in t.schema}
        out[name] = {"rows": t.num_rows, "bytes": t.num_bytes, "modified": t.modified.isoformat(),
                     "partitioning": str(t.time_partitioning) if t.time_partitioning else None,
                     "sampled": len(rows), "columns": cols}
        if not any(ci.get("unique_in_sample") for ci in cols.values()):
            plain = [f.name for f in t.schema if f.mode != "REPEATED" and f.field_type not in ("RECORD", "STRUCT")]
            out[name]["composite_keys"] = composite_keys(rows, plain)
    return {"source": source_dataset, "profiled_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "sample_per_table": sample, "tables": out, "relations": analyze_tables(out)}


def write(name, result, root):
    folder = Path(root) / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "profile.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str),
                                         encoding="utf-8")
    (folder / "profile.md").write_text(to_markdown(result["source"], result), encoding="utf-8")
    return folder
