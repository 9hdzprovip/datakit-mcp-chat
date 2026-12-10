"""Đọc và kiểm tra mô tả dataset: model.yaml (semantic model) và source.yaml (lấy dữ liệu ở đâu).

Hai lớp kiểm tra:
- pydantic: đúng kiểu, không có khóa lạ (gõ sai tên khóa là lỗi, không bị bỏ qua âm thầm).
- check_model/check_source: tham chiếu chéo (entity, cột, quan hệ, kiểu dữ liệu). Gom hết lỗi rồi báo một lần.

Lõi datakit không chứa tên bảng/cột của dataset nào: mọi thứ riêng nằm trong datasets/<tên>/.
"""

import re
from datetime import date, datetime
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

ROOT = Path(__file__).resolve().parents[1]
DATASETS = ROOT / "datasets"

IDENT = re.compile(r"^[a-z][a-z0-9_]*$")
SOURCE_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")       # tên bảng/cột ở nguồn
SOURCE_DATASET = re.compile(r"^[a-z][a-z0-9-]*\.[A-Za-z0-9_]+$")  # <project>.<dataset> của BigQuery
ColumnType = Literal["int", "float", "numeric", "text", "bool", "date", "timestamp"]
NUMERIC = {"int", "float", "numeric"}
TEMPORAL = {"date", "timestamp"}
GRAINS = ("day", "week", "month", "quarter", "year", "hour_of_day", "day_of_week")
# Grain dạng "phần" (lặp lại theo chu kỳ, không cắt mốc): giờ trong ngày 0–23, thứ trong tuần 1–7 (1 = thứ Hai).
PART_GRAINS = ("hour_of_day", "day_of_week")
Grain = Literal[GRAINS]
# YAML đọc 2024-01-31 (không ngoặc) thành date, nên nhận cả date/datetime.
Scalar = bool | int | float | datetime | date | str


class SpecError(ValueError):
    """Mô tả dataset sai. errors: danh sách lỗi, mỗi lỗi một dòng."""

    def __init__(self, source, errors):
        self.errors = list(errors)
        super().__init__(f"{source}: {len(self.errors)} lỗi\n" + "\n".join(f"  - {e}" for e in self.errors))


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


class Entity(_Strict):
    """Một bảng có khóa chính. Chỉ các cột liệt kê ở đây được nạp về; cột cá nhân thì không liệt kê."""

    description: str
    key: str | list[str]        # một cột, hoặc nhiều cột khi không cột nào duy nhất (vd. [<mã đối tượng>, <tuần>])
    columns: dict[str, ColumnType]
    hidden: list[str] = []      # nạp về (vd. để join) nhưng không bao giờ trả cho mô hình

    @property
    def key_columns(self):
        return [self.key] if isinstance(self.key, str) else list(self.key)


class Condition(_Strict):
    """Điều kiện trên một cột của cùng entity, vd. {column: status, op: not_in, value: [Cancelled]}."""

    column: str
    op: Literal["eq", "ne", "in", "not_in", "is_null", "not_null", "gt", "gte", "lt", "lte"]
    value: Scalar | list[Scalar] | None = None


class Measure(_Strict):
    """Con số tính ra, ở cấp dòng của entity.

    count không có column = đếm dòng của entity (cũng là đếm khóa khác nhau).
    column = '<entity cha>.<cột>': lấy cột của entity đi tới được theo quan hệ nhiều → một (mỗi dòng đúng một
      giá trị), vd. giá vốn của món hàng tính theo từng dòng bán.
    derived: tính từ các measure khác cùng entity bằng formula, vd. 'revenue - cogs' (+ - * / ngoặc, số).
    percentile: phân vị p (0 < p < 1) của cột số, vd. p: 0.5 = trung vị. Không cộng được giữa các nhóm.
    scope: {<chiều>: <giá trị>} — mọi dòng có giá trị của measure đều thỏa <chiều> = <giá trị> theo đường nối của
      compiler (vd. measure tiền tệ chỉ có ở một nước). Bộ lọc trùng phạm vi là thừa: compiler bỏ đi cho measure
      này. `reconcile` kiểm khai báo trên dữ liệu đã nạp (có lọc = không lọc).
    """

    entity: str
    agg: Literal["count", "count_distinct", "sum", "avg", "min", "max", "percentile", "derived"]
    column: str | None = None
    formula: str | None = None
    p: float | None = None
    where: list[Condition] = []
    description: str
    format: Literal["number", "money", "decimal"] = "number"
    scope: dict[str, str | int | bool] = {}


class Dimension(_Strict):
    """Thứ để nhóm/lọc.

    category: giá trị nguyên dạng. boolean: đúng/sai. time: cắt theo grains (day…year).
    bucket: chia khoảng theo bins tăng dần, vd. [18, 25] → "< 18", "18–24", "25+".
    """

    entity: str
    column: str
    type: Literal["category", "boolean", "bucket", "time"]
    description: str
    bins: list[float] | None = None
    grains: list[Grain] | None = None
    week_start: Literal["monday", "sunday"] | None = None   # time có grain week: tuần bắt đầu thứ mấy (mặc định thứ Hai)
    searchable: bool = False    # tìm gần đúng theo chữ (tool values, bộ lọc tên)


class Relationship(_Strict):
    """Quan hệ nhiều → một: from = '<entity>.<cột khóa ngoại>', to = entity được trỏ tới (theo khóa của nó)."""

    from_: str = Field(alias="from")
    to: str

    @property
    def from_entity(self):
        return self.from_.split(".", 1)[0]

    @property
    def from_column(self):
        return self.from_.split(".", 1)[1] if "." in self.from_ else ""


class DataModel(_Strict):
    name: str
    title: str
    description: str = ""
    language: str = "vi"
    entities: dict[str, Entity]
    relationships: list[Relationship] = []
    measures: dict[str, Measure]
    dimensions: dict[str, Dimension] = {}
    default_time: str | None = None     # chiều thời gian mặc định cho câu "theo tháng", "gần đây"
    split_by: str | None = None         # chiều dùng để chia câu quá nặng thành từng phần
    not_available: list[str] = []
    synonyms: dict[str, list[str]] = {}


class SourceTable(_Strict):
    table: str
    rename: dict[str, str] = {}         # tên cột local → tên cột ở nguồn (khi khác nhau)
    where: list[Condition] = []         # phạm vi lấy về; cột theo tên local


class Source(_Strict):
    connector: Literal["bigquery"]
    dataset: str                        # vd. bigquery-public-data.thelook_ecommerce
    max_bytes_billed: int = Field(gt=0)
    tables: dict[str, SourceTable]
    null_strings: list[str] = []        # chuỗi nguồn dùng thay cho NULL (vd. "null"): đổi thành NULL khi nạp


# --- Kiểm tra tham chiếu chéo -------------------------------------------------------------------------------


def _value_fits(value, col_type):
    """Giá trị trong điều kiện có hợp với kiểu cột không (vd. không so cột số với chữ)."""
    if isinstance(value, bool):
        return col_type == "bool"
    if isinstance(value, (int, float)):
        return col_type in NUMERIC
    if isinstance(value, datetime):
        return col_type == "timestamp"
    if isinstance(value, date):
        return col_type in TEMPORAL
    if col_type == "text":
        return True
    parse = {"date": date.fromisoformat, "timestamp": datetime.fromisoformat}.get(col_type)
    if parse is None:
        return False
    try:
        parse(value)
    except ValueError:
        return False
    return True


def _check_conditions(where, entity_name, entity, label, errors):
    for c in where:
        if c.column not in entity.columns:
            errors.append(f"{label}: điều kiện dùng cột '{c.column}' không có trong entity '{entity_name}'")
            continue
        col_type = entity.columns[c.column]
        values = c.value if isinstance(c.value, list) else [c.value]
        bad = [v for v in values if v is not None and not _value_fits(v, col_type)]
        if bad:
            errors.append(f"{label}: giá trị {bad!r} không hợp với cột '{c.column}' ('{col_type}')")
        if c.op in ("is_null", "not_null"):
            if c.value is not None:
                errors.append(f"{label}: '{c.op}' không nhận value")
        elif c.op in ("in", "not_in"):
            if not isinstance(c.value, list) or not c.value:
                errors.append(f"{label}: '{c.op}' cần value là danh sách không rỗng")
        elif c.value is None or isinstance(c.value, list):
            errors.append(f"{label}: '{c.op}' cần value là một giá trị")


def _column_type(m, entity_name, column):
    entity = m.entities.get(entity_name)
    return entity.columns.get(column) if entity else None


def _check_entities(m, errors):
    for name, e in m.entities.items():
        if not IDENT.match(name):
            errors.append(f"entity '{name}': tên chỉ gồm chữ thường, số, gạch dưới, bắt đầu bằng chữ")
        if not e.columns:
            errors.append(f"entity '{name}': chưa có cột nào")
        for col in e.columns:
            if not IDENT.match(col):
                errors.append(f"entity '{name}': tên cột '{col}' không hợp lệ")
        if not e.key_columns:
            errors.append(f"entity '{name}': khóa rỗng")
        if len(set(e.key_columns)) != len(e.key_columns):
            errors.append(f"entity '{name}': khóa có cột lặp")
        for col in e.key_columns:
            if col not in e.columns:
                errors.append(f"entity '{name}': khóa '{col}' không có trong columns")
        for col in e.hidden:
            if col not in e.columns:
                errors.append(f"entity '{name}': cột ẩn '{col}' không có trong columns")


def _check_relationships(m, errors):
    parent = {name: name for name in m.entities}

    def root(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for r in m.relationships:
        label = f"quan hệ '{r.from_} → {r.to}'"
        src, col = r.from_entity, r.from_column
        if src not in m.entities or not col:
            errors.append(f"{label}: 'from' phải có dạng <entity>.<cột> với entity đã khai báo")
            continue
        if r.to not in m.entities:
            errors.append(f"{label}: entity đích '{r.to}' chưa khai báo")
            continue
        if src == r.to:
            errors.append(f"{label}: chưa hỗ trợ quan hệ trỏ về chính nó")
            continue
        src_type = _column_type(m, src, col)
        if src_type is None:
            errors.append(f"{label}: cột '{col}' không có trong entity '{src}'")
            continue
        if len(m.entities[r.to].key_columns) != 1:
            errors.append(f"{label}: '{r.to}' có khóa nhiều cột; quan hệ chỉ trỏ được tới entity khóa một cột")
            continue
        key_type = _column_type(m, r.to, m.entities[r.to].key_columns[0])
        if key_type is not None and src_type != key_type:
            errors.append(f"{label}: kiểu '{src_type}' khác kiểu khóa của '{r.to}' ('{key_type}')")
        # Giữa hai entity chỉ được có một đường nối: compiler tự join, nhiều đường thì không biết chọn đường nào.
        a, b = root(src), root(r.to)
        if a == b:
            errors.append(f"{label}: tạo đường nối thứ hai giữa '{src}' và '{r.to}' (mỗi cặp entity chỉ được "
                          "một đường; bỏ bớt một quan hệ)")
        else:
            parent[a] = b


_TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|([a-z][a-z0-9_]*)|([-+*/()]))")


def formula_tokens(formula):
    """Tách formula thành token [(loại, giá trị)], loại ∈ num/name/op. Sai cú pháp → ValueError."""
    tokens, pos = [], 0
    text = formula.rstrip()
    while pos < len(text):
        match = _TOKEN.match(text, pos)
        if not match:
            raise ValueError(f"ký tự không hợp lệ ở vị trí {pos + 1}")
        num, name, op = match.groups()
        tokens.append(("num", num) if num else ("name", name) if name else ("op", op))
        pos = match.end()
    # Kiểm tra xen kẽ toán hạng/toán tử và ngoặc cân bằng.
    expect_operand, depth = True, 0
    for kind, value in tokens:
        if expect_operand:
            if kind in ("num", "name"):
                expect_operand = False
            elif value == "(":
                depth += 1
            elif value != "-":          # dấu âm một ngôi
                raise ValueError(f"thiếu toán hạng trước '{value}'")
        elif value == ")":
            depth -= 1
            if depth < 0:
                raise ValueError("thừa dấu ')'")
        elif kind == "op" and value != "(":
            expect_operand = True
        else:
            raise ValueError(f"thiếu toán tử trước '{value}'")
    if not tokens or expect_operand or depth:
        raise ValueError("biểu thức chưa hoàn chỉnh")
    return tokens


def upward_path(m, start, target):
    """Các quan hệ nhiều → một đi từ entity start lên target, hoặc None nếu không đi được theo chiều đó."""
    frontier, seen = [(start, [])], {start}
    while frontier:
        current, path = frontier.pop()
        if current == target:
            return path
        for r in m.relationships:
            if r.from_entity == current and r.to in m.entities and r.to not in seen:
                seen.add(r.to)
                frontier.append((r.to, path + [r]))
    return None


def measure_column(m, ms):
    """(entity, cột) mà measure đọc; column có dạng '<entity>.<cột>' khi lấy cột của entity cha."""
    if ms.column and "." in ms.column:
        owner, col = ms.column.split(".", 1)
        return owner, col
    return ms.entity, ms.column


def _check_derived(m, name, ms, label, errors):
    if ms.column is not None or ms.where:
        errors.append(f"{label}: derived chỉ có formula, không có column/where")
    if not ms.formula:
        errors.append(f"{label}: derived cần formula, vd. 'revenue - cogs'")
        return
    try:
        tokens = formula_tokens(ms.formula)
    except ValueError as exc:
        errors.append(f"{label}: formula sai ({exc})")
        return
    for kind, ref in tokens:
        if kind != "name":
            continue
        other = m.measures.get(ref)
        if other is None:
            errors.append(f"{label}: formula dùng '{ref}' không phải measure")
        elif other.agg == "derived":
            errors.append(f"{label}: formula dùng '{ref}' cũng là derived (chưa hỗ trợ lồng nhau)")
        elif other.entity != ms.entity:
            errors.append(f"{label}: '{ref}' thuộc entity '{other.entity}', khác '{ms.entity}'")


def _check_measures(m, errors):
    for name, ms in m.measures.items():
        label = f"measure '{name}'"
        entity = m.entities.get(ms.entity)
        if entity is None:
            errors.append(f"{label}: entity '{ms.entity}' chưa khai báo")
            continue
        if ms.agg == "percentile" and ms.p is None:
            errors.append(f"{label}: percentile cần p, vd. 0.5 (trung vị)")
        elif ms.agg == "percentile" and not 0 < ms.p < 1:
            errors.append(f"{label}: p trong khoảng (0, 1), vd. 0.5 hoặc 0.9")
        elif ms.agg != "percentile" and ms.p is not None:
            errors.append(f"{label}: chỉ percentile mới có p")
        if ms.agg == "derived":
            _check_derived(m, name, ms, label, errors)
            if ms.scope:
                errors.append(f"{label}: derived không khai báo scope (khai báo ở các measure thành phần)")
            continue
        _check_scope(m, ms, label, errors)
        if ms.formula is not None:
            errors.append(f"{label}: chỉ derived mới có formula")
        owner, column = measure_column(m, ms)
        if owner != ms.entity:
            if owner not in m.entities:
                errors.append(f"{label}: entity '{owner}' trong column chưa khai báo")
                continue
            if upward_path(m, ms.entity, owner) is None:
                errors.append(f"{label}: không đi được từ '{ms.entity}' lên '{owner}' theo quan hệ nhiều → một")
                continue
        source = m.entities[owner]
        if column is None:
            if ms.agg != "count":
                errors.append(f"{label}: agg '{ms.agg}' cần column")
        elif column not in source.columns:
            errors.append(f"{label}: cột '{column}' không có trong entity '{owner}'")
        else:
            col_type = source.columns[column]
            if ms.agg in ("sum", "avg", "percentile") and col_type not in NUMERIC:
                errors.append(f"{label}: '{ms.agg}' cần cột số, '{ms.column}' là '{col_type}'")
            if ms.agg in ("min", "max") and col_type not in NUMERIC | TEMPORAL:
                errors.append(f"{label}: '{ms.agg}' cần cột số hoặc ngày, '{ms.column}' là '{col_type}'")
        if ms.format != "number" and ms.agg in ("count", "count_distinct"):
            errors.append(f"{label}: phép đếm chỉ dùng format 'number'")
        _check_conditions(ms.where, ms.entity, entity, label, errors)


def _check_scope(m, ms, label, errors):
    for dim, value in ms.scope.items():
        d = m.dimensions.get(dim)
        if d is None:
            errors.append(f"{label}: scope: không có chiều '{dim}'")
            continue
        if d.type not in ("category", "boolean"):
            errors.append(f"{label}: scope: chiều '{dim}' là {d.type}, chỉ dùng chiều category/boolean")
            continue
        entity = m.entities.get(d.entity)
        col_type = entity.columns.get(d.column) if entity else None
        if col_type == "bool" and not isinstance(value, bool):
            errors.append(f"{label}: scope: giá trị của '{dim}' phải là true/false")
        elif col_type == "text" and not isinstance(value, str):
            errors.append(f"{label}: scope: giá trị của '{dim}' phải là chữ")
        elif col_type == "int" and (isinstance(value, bool) or not isinstance(value, int)):
            errors.append(f"{label}: scope: giá trị của '{dim}' phải là số nguyên")


def _check_dimensions(m, errors):
    for name, d in m.dimensions.items():
        label = f"dimension '{name}'"
        entity = m.entities.get(d.entity)
        if entity is None:
            errors.append(f"{label}: entity '{d.entity}' chưa khai báo")
            continue
        col_type = entity.columns.get(d.column)
        if col_type is None:
            errors.append(f"{label}: cột '{d.column}' không có trong entity '{d.entity}'")
            continue
        if d.column in entity.hidden:
            errors.append(f"{label}: cột '{d.column}' đang bị ẩn (hidden), không dùng làm dimension")
        expected = {"category": {"text", "int", "bool"}, "boolean": {"bool"}, "bucket": NUMERIC, "time": TEMPORAL}
        if col_type not in expected[d.type]:
            errors.append(f"{label}: kiểu '{d.type}' không dùng được với cột '{d.column}' ('{col_type}')")
        if d.type == "bucket":
            if not d.bins:
                errors.append(f"{label}: bucket cần bins")
            elif any(a >= b for a, b in zip(d.bins, d.bins[1:])):
                errors.append(f"{label}: bins phải tăng dần, không trùng")
        elif d.bins is not None:
            errors.append(f"{label}: chỉ bucket mới có bins")
        if d.type == "time":
            if not d.grains:
                errors.append(f"{label}: time cần grains (một hoặc nhiều trong {', '.join(GRAINS)})")
            elif len(set(d.grains)) != len(d.grains):
                errors.append(f"{label}: grains bị trùng")
            if "hour_of_day" in (d.grains or []) and col_type != "timestamp":
                errors.append(f"{label}: hour_of_day chỉ dùng cho cột timestamp (cột '{d.column}' là '{col_type}')")
        elif d.grains is not None:
            errors.append(f"{label}: chỉ time mới có grains")
        if d.week_start is not None and "week" not in (d.grains or []):
            errors.append(f"{label}: week_start chỉ dùng cho chiều time có grain week")
        if d.searchable and not (d.type == "category" and col_type == "text"):
            errors.append(f"{label}: searchable chỉ dùng cho category kiểu text")


def check_model(m: DataModel) -> list[str]:
    """Trả danh sách lỗi tham chiếu chéo (rỗng = hợp lệ)."""
    errors = []
    if not IDENT.match(m.name):
        errors.append(f"name '{m.name}': chỉ gồm chữ thường, số, gạch dưới")
    if not m.measures:
        errors.append("cần ít nhất một measure")
    for name in [*m.measures, *m.dimensions]:
        if not IDENT.match(name):
            errors.append(f"tên '{name}': chỉ gồm chữ thường, số, gạch dưới, bắt đầu bằng chữ")
    for name in sorted(set(m.measures) & set(m.dimensions)):
        errors.append(f"tên '{name}' vừa là measure vừa là dimension")
    _check_entities(m, errors)
    _check_relationships(m, errors)
    _check_measures(m, errors)
    _check_dimensions(m, errors)
    for field, allowed in (("default_time", {"time"}), ("split_by", {"category", "boolean"})):
        value = getattr(m, field)
        if value is not None:
            d = m.dimensions.get(value)
            if d is None or d.type not in allowed:
                errors.append(f"{field} '{value}': phải là dimension kiểu {' hoặc '.join(sorted(allowed))}")
    for name, words in m.synonyms.items():
        if name not in m.measures and name not in m.dimensions:
            errors.append(f"synonyms '{name}': không phải measure hay dimension")
        if not words or any(not str(w).strip() for w in words):
            errors.append(f"synonyms '{name}': danh sách rỗng hoặc có từ rỗng")
    return errors


def check_source(s: Source, m: DataModel) -> list[str]:
    errors = []
    if not SOURCE_DATASET.match(s.dataset):
        errors.append(f"dataset '{s.dataset}': cần dạng <project>.<dataset>")
    for name in sorted(set(m.entities) - set(s.tables)):
        errors.append(f"entity '{name}' chưa có bảng nguồn trong tables")
    for name in sorted(set(s.tables) - set(m.entities)):
        errors.append(f"tables '{name}': không phải entity trong model.yaml")
    for name, t in s.tables.items():
        entity = m.entities.get(name)
        if entity is None:
            continue
        if not SOURCE_IDENT.match(t.table):
            errors.append(f"tables '{name}': tên bảng nguồn '{t.table}' không hợp lệ")
        for col, src in t.rename.items():
            if col not in entity.columns:
                errors.append(f"tables '{name}': rename cột '{col}' không có trong entity")
            if not SOURCE_IDENT.match(src):
                errors.append(f"tables '{name}': tên cột nguồn '{src}' không hợp lệ")
        _check_conditions(t.where, name, entity, f"tables '{name}'", errors)
    return errors


# --- Đọc file ------------------------------------------------------------------------------------------------


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader nhưng báo lỗi khi một khóa xuất hiện hai lần (mặc định PyYAML lặng lẽ giữ khóa sau)."""


def _mapping_no_duplicates(loader, node, deep=False):
    seen = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in seen:
            raise yaml.constructor.ConstructorError(
                None, None, f"khóa '{key}' bị lặp (dòng {key_node.start_mark.line + 1})", key_node.start_mark)
        seen.add(key)
    return loader.construct_mapping(node, deep)


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping_no_duplicates)


def read_yaml(path):
    path = Path(path)
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)
    except yaml.YAMLError as exc:
        raise SpecError(path, [f"YAML sai cú pháp: {exc}"]) from None
    if not isinstance(data, dict):
        raise SpecError(path, ["nội dung file phải là một mapping (khóa: giá trị)"])
    return data


def _pydantic_errors(exc: ValidationError):
    return [f"{'.'.join(str(p) for p in e['loc']) or '(gốc)'}: {e['msg']}" for e in exc.errors()]


def parse_model(data: dict, source="model.yaml") -> DataModel:
    try:
        m = DataModel.model_validate(data)
    except ValidationError as exc:
        raise SpecError(source, _pydantic_errors(exc)) from None
    errors = check_model(m)
    if errors:
        raise SpecError(source, errors)
    return m


def parse_source(data: dict, model: DataModel, source="source.yaml") -> Source:
    try:
        s = Source.model_validate(data)
    except ValidationError as exc:
        raise SpecError(source, _pydantic_errors(exc)) from None
    errors = check_source(s, model)
    if errors:
        raise SpecError(source, errors)
    return s


def dataset_dir(name):
    return DATASETS / name


def load_model(name) -> DataModel:
    path = dataset_dir(name) / "model.yaml"
    m = parse_model(read_yaml(path), path)
    if m.name != name:
        raise SpecError(path, [f"name '{m.name}' phải trùng tên thư mục '{name}'"])
    return m


def load_source(name, model: DataModel | None = None) -> Source:
    model = model or load_model(name)
    path = dataset_dir(name) / "source.yaml"
    return parse_source(read_yaml(path), model, path)
