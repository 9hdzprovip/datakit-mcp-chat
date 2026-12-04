"""Nạp snapshot Parquet vào PostgreSQL, schema riêng ds_<dataset>.

Mỗi entity: COPY vào bảng tạm → kiểm tra khóa (NULL, trùng mà khác giá trị = dừng, không tự chọn) → UPSERT theo
khóa (cột lấy về ghi đè kể cả NULL). --replace xóa bảng cũ trước (khi model đổi cột hoặc muốn bỏ dòng không còn ở
nguồn). Mỗi lần nạp ghi một dòng load_log: running → success/failed. Tên bảng/cột đã được spec kiểm tra (IDENT)
nên bọc ngoặc kép là đủ an toàn; giá trị không bao giờ ghép vào SQL.
"""

import io
import json
import time
from pathlib import Path

from . import snapshot as snap
from .conditions import PG_TYPES

LOADED_AT = "_loaded_at"


class DataConflict(RuntimeError):
    """Một khóa có nhiều dòng khác nhau trong snapshot, hoặc khóa NULL."""


class SchemaDrift(RuntimeError):
    """Bảng đã có trong database nhưng cột khác model.yaml."""


def q(ident):
    return f'"{ident}"'


def schema_name(dataset):
    return f"ds_{dataset}"


def table_sql(dataset, entity):
    return f"{q(schema_name(dataset))}.{q(entity)}"


def create_table_sql(dataset, entity, ent):
    cols = [f"{q(c)} {PG_TYPES[t]}{' NOT NULL' if c in ent.key_columns else ''}" for c, t in ent.columns.items()]
    cols.append(f"{q(LOADED_AT)} timestamptz NOT NULL DEFAULT now()")
    return (f"CREATE TABLE IF NOT EXISTS {table_sql(dataset, entity)} (\n    " + ",\n    ".join(cols)
            + f",\n    PRIMARY KEY ({_key_list(ent)})\n)")


def _key_list(ent):
    return ", ".join(q(c) for c in ent.key_columns)


def staging_name(entity):
    return q(f"stg_{entity}")


def staging_sql(entity, ent):
    cols = ", ".join(f"{q(c)} {PG_TYPES[t]}" for c, t in ent.columns.items())
    return f"CREATE TEMP TABLE {staging_name(entity)} ({cols}) ON COMMIT DROP"


def check_sql(entity, ent):
    """→ (số dòng, số khóa NULL, số khóa có nhiều bộ giá trị khác nhau)."""
    row = "ROW(" + ", ".join(q(c) for c in ent.columns) + ")"
    stg, key = staging_name(entity), _key_list(ent)
    any_null = " OR ".join(f"{q(c)} IS NULL" for c in ent.key_columns)
    return (f"SELECT (SELECT COUNT(*) FROM {stg}), "
            f"(SELECT COUNT(*) FROM {stg} WHERE {any_null}), "
            f"(SELECT COUNT(*) FROM (SELECT {key} FROM {stg} WHERE NOT ({any_null}) "
            f"GROUP BY {key} HAVING COUNT(DISTINCT {row}) > 1) c)")


def _literal(text):
    return "'" + text.replace("'", "''") + "'"


def upsert_sql(dataset, entity, ent, null_strings=()):
    """null_strings: chuỗi nguồn dùng thay cho NULL (source.yaml), đổi thành NULL ở các cột chữ."""
    cols = ", ".join(q(c) for c in ent.columns)
    nulls = ", ".join(_literal(s) for s in null_strings)
    values = ", ".join(f"CASE WHEN {q(c)} IN ({nulls}) THEN NULL ELSE {q(c)} END" if nulls and t == "text" else q(c)
                       for c, t in ent.columns.items())
    updates = [f"{q(c)} = EXCLUDED.{q(c)}" for c in ent.columns if c not in ent.key_columns]
    updates.append(f"{q(LOADED_AT)} = now()")
    return (f"INSERT INTO {table_sql(dataset, entity)} ({cols}) SELECT DISTINCT {values} FROM {staging_name(entity)} "
            f"ON CONFLICT ({_key_list(ent)}) DO UPDATE SET " + ", ".join(updates))


def index_sqls(dataset, model):
    """Chỉ mục cho cột khóa ngoại (join) và cột của chiều thời gian (lọc theo ngày)."""
    wanted = [(r.from_entity, r.from_column) for r in model.relationships]
    wanted += [(d.entity, d.column) for d in model.dimensions.values() if d.type == "time"]
    out = []
    for entity, col in dict.fromkeys(wanted):
        out.append(f"CREATE INDEX IF NOT EXISTS {q(f'{entity}_{col}_idx')} ON {table_sql(dataset, entity)} ({q(col)})")
    return out


def orphan_sql(dataset, model, rel):
    """Số dòng có khóa ngoại trỏ tới dòng không tồn tại (nguồn tải lệch giờ giữa các bảng, hoặc dữ liệu thiếu)."""
    target = model.entities[rel.to]
    return (f"SELECT COUNT(*) FROM {table_sql(dataset, rel.from_entity)} a WHERE a.{q(rel.from_column)} IS NOT NULL "
            f"AND NOT EXISTS (SELECT 1 FROM {table_sql(dataset, rel.to)} b "
            f"WHERE b.{q(target.key_columns[0])} = a.{q(rel.from_column)})")


def log_ddl(dataset):
    return f"""CREATE TABLE IF NOT EXISTS {table_sql(dataset, 'load_log')} (
    load_id BIGSERIAL PRIMARY KEY,
    snapshot TEXT NOT NULL,
    mode TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running', 'success', 'failed')),
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    source_created_at TIMESTAMPTZ,
    rows JSONB,
    orphans JSONB,
    error_message TEXT
)"""


def grant_sqls(dataset, model, role):
    """Quyền chỉ đọc cho tài khoản của MCP: schema + mọi bảng của dataset (cấp lại sau mỗi lần nạp vì --replace
    tạo lại bảng)."""
    schema = q(schema_name(dataset))
    tables = ", ".join(table_sql(dataset, t) for t in [*model.entities, "load_log"])
    return [f"GRANT USAGE ON SCHEMA {schema} TO {q(role)}", f"GRANT SELECT ON {tables} TO {q(role)}"]


def reader_role():
    """Tài khoản chỉ đọc của MCP: DATAKIT_READER_ROLE, không thì MCP_PGUSER (vd. ads_reader)."""
    import os

    from .settings import load_env

    load_env()
    return os.environ.get("DATAKIT_READER_ROLE") or os.environ.get("MCP_PGUSER")


def batch_to_csv(batch):
    """pyarrow.RecordBatch → CSV cho COPY: giá trị bọc ngoặc kép, NULL để trống không ngoặc (phân biệt với '')."""
    import pyarrow.csv as pacsv

    buffer = io.BytesIO()
    pacsv.write_csv(batch, buffer, write_options=pacsv.WriteOptions(include_header=False,
                                                                     quoting_style="all_valid"))
    return buffer.getvalue()


def _existing_columns(cur, dataset, entity):
    cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = %s AND table_name = %s "
                "ORDER BY ordinal_position", (schema_name(dataset), entity))
    return [r[0] for r in cur.fetchall()]


def _load_entity(cur, dataset, entity, ent, parquet_path, null_strings=()):
    import pyarrow.parquet as pq

    existing = _existing_columns(cur, dataset, entity)
    expected = [*ent.columns, LOADED_AT]
    if existing and existing != expected:
        raise SchemaDrift(f"bảng {schema_name(dataset)}.{entity} có cột {existing}, model cần {expected}; "
                          "nạp lại với --replace")
    cur.execute(create_table_sql(dataset, entity, ent))
    cur.execute(staging_sql(entity, ent))
    cols = ", ".join(q(c) for c in ent.columns)
    with cur.copy(f"COPY {staging_name(entity)} ({cols}) FROM STDIN (FORMAT csv)") as copy:
        for batch in pq.ParquetFile(parquet_path).iter_batches(batch_size=50_000, columns=list(ent.columns)):
            copy.write(batch_to_csv(batch))
    cur.execute(check_sql(entity, ent))
    total, null_keys, conflicts = cur.fetchone()
    if null_keys or conflicts:
        raise DataConflict(f"{entity}: {null_keys} dòng khóa NULL, {conflicts} khóa có nhiều dòng khác nhau; "
                           "không tự chọn dòng nào, kiểm tra nguồn")
    cur.execute(upsert_sql(dataset, entity, ent, null_strings))
    return {"snapshot_rows": total, "upserted": cur.rowcount}


def load(dataset, model, snapshot_dir, conninfo, replace=False, progress=print, null_strings=()):
    """Nạp một snapshot. Dữ liệu nạp trong một transaction: lỗi giữa chừng thì không bảng nào bị đổi."""
    import psycopg

    snapshot_dir = Path(snapshot_dir)
    manifest = snap.read_manifest(snapshot_dir)
    errors = snap.check_manifest(manifest, model)
    if errors:
        raise SchemaDrift("; ".join(errors))
    schema = q(schema_name(dataset))
    with psycopg.connect(**conninfo, autocommit=True) as log_conn:
        log_conn.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        log_conn.execute(log_ddl(dataset))
        load_id = log_conn.execute(
            f"INSERT INTO {table_sql(dataset, 'load_log')} (snapshot, mode, status, source_created_at) "
            "VALUES (%s, %s, 'running', %s) RETURNING load_id",
            (snapshot_dir.name, "replace" if replace else "upsert", manifest["snapshot_at"])).fetchone()[0]
        started = time.perf_counter()
        try:
            rows, orphans = {}, {}
            with psycopg.connect(**conninfo) as conn, conn.cursor() as cur:
                if replace:
                    for entity in model.entities:
                        cur.execute(f"DROP TABLE IF EXISTS {table_sql(dataset, entity)} CASCADE")
                for entity, ent in model.entities.items():
                    progress(f"  nạp {entity} ...")
                    rows[entity] = _load_entity(cur, dataset, entity, ent, snapshot_dir / f"{entity}.parquet",
                                                null_strings)
                    progress(f"    {rows[entity]['snapshot_rows']:,} dòng snapshot, "
                             f"{rows[entity]['upserted']:,} dòng ghi")
                for sql in index_sqls(dataset, model):
                    cur.execute(sql)
                for rel in model.relationships:
                    cur.execute(orphan_sql(dataset, model, rel))
                    orphans[f"{rel.from_} → {rel.to}"] = cur.fetchone()[0]
                for entity in model.entities:
                    cur.execute(f"ANALYZE {table_sql(dataset, entity)}")
            log_conn.execute(
                f"UPDATE {table_sql(dataset, 'load_log')} SET status = 'success', finished_at = now(), "
                "rows = %s, orphans = %s WHERE load_id = %s", (json.dumps(rows), json.dumps(orphans), load_id))
            role = reader_role()
            granted = None
            if role and log_conn.execute("SELECT current_user <> %s AND EXISTS (SELECT 1 FROM pg_roles "
                                         "WHERE rolname = %s)", (role, role)).fetchone()[0]:
                for sql in grant_sqls(dataset, model, role):
                    log_conn.execute(sql)
                granted = role
                progress(f"  cấp quyền chỉ đọc cho {role}")
        except BaseException as exc:
            log_conn.execute(
                f"UPDATE {table_sql(dataset, 'load_log')} SET status = 'failed', finished_at = now(), "
                "error_message = %s WHERE load_id = %s", (f"{type(exc).__name__}: {exc}"[:2000], load_id))
            raise
    return {"load_id": load_id, "rows": rows, "orphans": orphans, "granted": granted,
            "seconds": round(time.perf_counter() - started, 1)}
