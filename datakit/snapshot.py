"""Snapshot: tải các bảng nguồn về data/datakit/<dataset>/<thời điểm UTC>/<entity>.parquet + manifest.json.

Ghi vào thư mục tạm `.partial` rồi đổi tên khi xong hết: thư mục có manifest.json luôn là bản đầy đủ.
Mọi đối chiếu số về sau làm với snapshot (nguồn có thể đổi hằng ngày).
"""

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from . import spec
from .settings import DATA

MANIFEST = "manifest.json"


def model_hash(name):
    return hashlib.sha256((spec.dataset_dir(name) / "model.yaml").read_bytes()).hexdigest()[:16]


def take_snapshot(name, model, source, connector, execute=False, root=DATA, progress=print):
    import pyarrow.parquet as pq

    created = datetime.now(timezone.utc)
    final = Path(root) / name / created.strftime("%Y%m%dT%H%M%SZ")
    partial = final.with_name(final.name + ".partial")
    partial.mkdir(parents=True, exist_ok=False)
    tables = {}
    try:
        for entity in model.entities:
            progress(f"  tải {entity} ...")
            arrow, info = connector.download(entity, execute=execute)
            pq.write_table(arrow, partial / f"{entity}.parquet")
            tables[entity] = {**info, "columns": arrow.column_names}
            progress(f"    {info['rows']:,} dòng ({info['method']}, {info['bytes_billed']:,} byte tính tiền)")
        manifest = {"dataset": name, "snapshot_at": created.isoformat(), "source": source.dataset,
                    "model_sha256": model_hash(name), "tables": tables}
        (partial / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        partial.rename(final)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    return final


def latest_snapshot(name, root=DATA):
    """Snapshot đầy đủ mới nhất (thư mục có manifest.json), hoặc None."""
    base = Path(root) / name
    done = sorted(p for p in base.glob("*") if p.is_dir() and (p / MANIFEST).exists()) if base.exists() else []
    return done[-1] if done else None


def read_manifest(path):
    return json.loads((Path(path) / MANIFEST).read_text(encoding="utf-8"))


def check_manifest(manifest, model):
    """Snapshot có đúng các entity và cột mà model hiện tại cần không → danh sách lỗi."""
    errors = []
    for entity, ent in model.entities.items():
        info = manifest["tables"].get(entity)
        if info is None:
            errors.append(f"snapshot thiếu bảng '{entity}'")
        elif info["columns"] != list(ent.columns):
            errors.append(f"'{entity}': cột trong snapshot khác model.yaml (model đã sửa sau khi tải?): "
                          f"{info['columns']} ≠ {list(ent.columns)}")
    return errors
