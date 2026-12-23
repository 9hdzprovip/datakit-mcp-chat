"""describe tool: what the dataset contains, when it was loaded, what it does not have."""

from mcp.server.mcpserver.exceptions import ToolError

from .. import db
from ..compiler import FILTER_OPS, PART_OPS, bucket_labels
from ..naming import q, schema_name
from .shared import measure_text


def describe_dataset(dataset, m):
    try:
        log = db.run(dataset, f"SELECT load_id, snapshot, source_created_at, finished_at, rows "
                              f"FROM {q(schema_name(dataset))}.load_log WHERE status = 'success' "
                              f"ORDER BY load_id DESC LIMIT 1")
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
        "measures": {k: measure_text(v) for k, v in m.measures.items()},
        "dimensions": dims,
        "filter_ops": {**{k: sorted(v) for k, v in FILTER_OPS.items()},
                       "time_part": sorted(PART_OPS)},
        "records_entities": {k: e.description for k, e in m.entities.items()},
        "not_available": m.not_available,
        "synonyms": m.synonyms,
    }
