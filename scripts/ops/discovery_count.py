"""Count the kinds A/A*/B/C/D in datasets/<name>/discovery.md (skill dataset-discover, issue #34 error 8).

Counts the "## Từng câu" table (column "Loại") and compares it with the summary table at the top ("| Loại | Nghĩa |
Số câu |"). Prints differences and exits with code 1. Reads no database and costs nothing.

    python -m scripts.ops.discovery_count              # every dataset with a discovery.md
    python -m scripts.ops.discovery_count thelook      # one dataset
"""
import re
import sys
from collections import Counter

from common.settings import ROOT
KINDS = ("A", "A*", "B", "C", "D")


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _kind(cell):
    """'**C**' -> 'C'; 'A*' -> 'A*'; '**C** + D' -> 'C' (a question with two kinds counts as the first one)."""
    value = cell.replace("**", "").replace("`", "").strip()
    m = re.match(r"(A\*|[A-D])(?=$|\s*\+)", value)
    return m.group(1) if m else None


def parse(text):
    """-> (numbers in the summary table, numbers counted from the question table)."""
    lines = text.splitlines()
    summary = {}
    for line in lines:
        if line.startswith("## "):
            break
        cells = _cells(line) if line.startswith("|") else []
        if len(cells) >= 3 and _kind(cells[0]) and re.fullmatch(r"\d+", cells[-1]):
            summary[_kind(cells[0])] = int(cells[-1])

    counted = Counter()
    in_detail = False
    kind_col = None
    for line in lines:
        if line.startswith("## "):
            in_detail = line.strip() == "## Từng câu"
            kind_col = None
            continue
        if not in_detail or not line.startswith("|"):
            continue
        cells = _cells(line)
        if kind_col is None:
            if "Loại" in cells:
                kind_col = cells.index("Loại")
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        kind = _kind(cells[kind_col])
        if kind is None:
            raise ValueError(f"loại không hợp lệ ở dòng: {line}")
        counted[kind] += 1
    return summary, dict(counted)


def check(path):
    """-> list of differences (empty when they match)."""
    summary, counted = parse(path.read_text(encoding="utf-8"))
    if not counted:
        return [f"{path}: không thấy bảng '## Từng câu'"]
    problems = []
    for kind in KINDS:
        if summary.get(kind, 0) != counted.get(kind, 0):
            problems.append(f"{path.parent.name}: loại {kind} bảng tổng hợp ghi {summary.get(kind, 0)}, "
                            f"đếm từng câu được {counted.get(kind, 0)}")
    return problems


def main(argv):
    names = argv or sorted(p.parent.name for p in (ROOT / "datasets").glob("*/discovery.md"))
    bad = []
    for name in names:
        path = ROOT / "datasets" / name / "discovery.md"
        _, counted = parse(path.read_text(encoding="utf-8"))
        total = sum(counted.values())
        print(f"{name}: " + ", ".join(f"{k} {counted.get(k, 0)}" for k in KINDS) + f" (tổng {total})")
        bad += check(path)
    for line in bad:
        print("LỆCH:", line)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
