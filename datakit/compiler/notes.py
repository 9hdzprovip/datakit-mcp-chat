"""Notes that tell the model how to read a result (overlapping groups, dropped filters, parent totals)."""

from .joins import tree_path
from .measures import expand_measures


def _downward_child(m, base, entity):
    """Last entity reached by a downward step (one -> many) from base to entity; None if the path only goes up."""
    child = None
    for nxt, direction, _ in tree_path(m, base, entity) or []:
        if direction == "down":
            child = nxt
    return child


def overlap_notes(m, overlap):
    return [f"{name}: một {m.entities[m.measures[name].entity].description} (hoặc một giá trị được đếm) có thể thuộc "
            "nhiều nhóm, nên không cộng các nhóm với nhau; tổng thật xem totals."
            for name, is_overlap in overlap.items() if is_overlap]


def _show(f):
    name = f"{f.dimension}:{f.part}" if f.part else f.dimension
    return f"'{name}' {f.op} {f.value}" if f.value is not None else f"'{name}' {f.op}"


def scope_notes(m, req, dropped):
    notes = []
    for i, names in dropped.items():
        f = req.filters[i]
        each = ", ".join(f"{n} (chỉ gồm '{f.dimension}' = {m.measures[n].scope[f.dimension]})"
                         for n in dict.fromkeys(names))
        notes.append(f"{each}: bộ lọc {_show(f)} trùng phạm vi sẵn có nên không áp dụng; kết quả như không lọc "
                     "theo chiều này.")
    return notes


def downward_notes(m, req, skip=frozenset()):
    """Filtering/grouping by a "child" dimension changes what a "parent" measure means: it covers every parent with at
    least one matching child (the whole parent, not only the part tied to that child). Say so to avoid misreading.
    skip: {(measure, dimension)} filters dropped because of the measure's scope, which need no note.
    """
    by_base = {}
    for name in req.measures:
        by_base.setdefault(m.measures[name].entity, []).append(name)
    notes = []
    for base, names in by_base.items():
        parent = m.entities[base].description
        for kind, dims in (("lọc", dict.fromkeys(f.dimension for f in req.filters)),
                           ("nhóm", dict.fromkeys(g.dimension for g in req.group_by))):
            for dim in dims:
                child = _downward_child(m, base, m.dimensions[dim].entity)
                shown = [n for n in names if kind == "nhóm" or not _skipped(m, n, dim, skip)]
                if child is None or not shown:
                    continue
                c = m.entities[child].description
                what = (f"tính TOÀN BỘ mỗi {parent} có ít nhất một {c} thỏa điều kiện" if kind == "lọc" else
                        f"mỗi {parent} được tính trọn vào mọi nhóm mà nó có ít nhất một {c}")
                notes.append(f"{', '.join(shown)}: {kind} theo '{dim}' (thuộc {c}; một {parent} có nhiều {c}) nên "
                             f"{what}, không phải chỉ phần gắn với {c} đó.")
    return notes


def _skipped(m, name, dim, skip):
    """The measure (for derived: every part) ignores the filter on dim because its scope already implies it."""
    parts = expand_measures(m, [name])
    return all((p, dim) in skip for p in parts)
