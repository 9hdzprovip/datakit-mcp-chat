"""Đếm loại A/A*/B/C/D trong datasets/<tên>/discovery.md (skill dataset-discover, issue #34 lỗi 8).

Đếm từ bảng "## Từng câu" (cột "Loại") và so với bảng tổng hợp ở đầu file ("| Loại | Nghĩa | Số câu |").
Lệch thì in ra và trả mã lỗi 1. Không đọc database, không tốn gì.

    python scripts/discovery_count.py              # mọi dataset có discovery.md
    python scripts/discovery_count.py thelook      # một dataset
"""
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("A", "A*", "B", "C", "D")


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _kind(cell):
    """'**C**' → 'C'; 'A*' → 'A*'; '**C** + D' → 'C' (câu hai loại tính vào loại ghi trước)."""
    value = cell.replace("**", "").replace("`", "").strip()
    m = re.match(r"(A\*|[A-D])(?=$|\s*\+)", value)
    return m.group(1) if m else None


def parse(text):
    """→ (số trong bảng tổng hợp, số đếm từ bảng từng câu)."""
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
    """→ danh sách lời báo lệch (rỗng nếu khớp)."""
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
