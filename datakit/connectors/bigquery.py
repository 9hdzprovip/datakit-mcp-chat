"""BigQuery connector: compare schemas, estimate cost (dry run), download tables as pyarrow.

Two ways to download:
- Tables without `where` in source.yaml: read directly with tabledata.list (list_rows, NOT the Storage Read API). No
  query job, so no scanned bytes are billed.
- Tables with `where`: need a query (billed by scanned bytes). Runs only with execute=True and always sets
  maximum_bytes_billed = source.max_bytes_billed.
"""

from ..conditions import bq_condition
from ..settings import bq_project

# BigQuery type -> column type in model.yaml. DATETIME (no time zone) is unsupported to avoid misreading times.
BQ_TO_MODEL = {"INTEGER": "int", "INT64": "int", "FLOAT": "float", "FLOAT64": "float", "NUMERIC": "numeric",
               "BIGNUMERIC": "numeric", "STRING": "text", "BOOLEAN": "bool", "BOOL": "bool", "DATE": "date",
               "TIMESTAMP": "timestamp"}


class CostGuard(RuntimeError):
    """A billed query is needed but --execute was not given."""


class SourceChanged(RuntimeError):
    """The source table changed during the download: the copy may mix old and new data."""


def source_column(table, column):
    return table.rename.get(column, column)


def select_sql(source, model, entity):
    """SELECT with the columns of an entity (renamed to local names) -> (sql, params as in bq_condition)."""
    table, ent = source.tables[entity], model.entities[entity]
    cols = []
    for col in ent.columns:
        src = source_column(table, col)
        cols.append(f"`{src}`" if src == col else f"`{src}` AS `{col}`")
    sql = f"SELECT {', '.join(cols)} FROM `{source.dataset}.{table.table}`"
    clauses, params = [], []
    for i, cond in enumerate(table.where):
        part, p = bq_condition(f"`{source_column(table, cond.column)}`", ent.columns[cond.column], cond, f"p{i}")
        clauses.append(part)
        params += p
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    return sql, params


def needs_query(source, entity):
    return bool(source.tables[entity].where)


def compare_schema(source, model, actual):
    """Compare model.yaml columns with the source; actual: {entity: {column: (BigQuery type, mode)}} -> errors."""
    errors = []
    for entity, ent in model.entities.items():
        table = source.tables[entity]
        fields = actual.get(entity, {})
        for col, col_type in ent.columns.items():
            src = source_column(table, col)
            if src not in fields:
                errors.append(f"{entity}.{col}: bảng nguồn '{table.table}' không có cột '{src}'")
                continue
            bq_type, mode = fields[src]
            if mode == "REPEATED":
                errors.append(f"{entity}.{col}: cột nguồn là mảng (REPEATED), chưa hỗ trợ")
            elif BQ_TO_MODEL.get(bq_type) != col_type:
                hint = BQ_TO_MODEL.get(bq_type, "chưa hỗ trợ")
                errors.append(f"{entity}.{col}: model ghi '{col_type}', nguồn là {bq_type} (→ '{hint}')")
    return errors


class BigQuerySource:
    def __init__(self, source, model, client=None):
        self.source, self.model = source, model
        self._client = client

    @property
    def client(self):
        if self._client is None:
            from google.cloud import bigquery
            self._client = bigquery.Client(project=bq_project())
        return self._client

    def _table_id(self, entity):
        return f"{self.source.dataset}.{self.source.tables[entity].table}"

    def schema(self):
        """Read metadata (free) -> {entity: {column: (type, mode)}}."""
        return {entity: {f.name: (f.field_type, f.mode) for f in self.client.get_table(self._table_id(entity)).schema}
                for entity in self.model.entities}

    def check_columns(self):
        """Compare model.yaml columns with the source schema -> list of errors."""
        return compare_schema(self.source, self.model, self.schema())

    def table_info(self):
        """Rows, size and last change of every source table (metadata, free)."""
        info = {}
        for entity in self.model.entities:
            t = self.client.get_table(self._table_id(entity))
            info[entity] = {"rows": t.num_rows, "bytes": t.num_bytes, "modified": t.modified.isoformat()}
        return info

    def _job_config(self, params, **kwargs):
        from google.cloud import bigquery
        qp = [bigquery.ArrayQueryParameter(n, t, v) if is_array else bigquery.ScalarQueryParameter(n, t, v)
              for n, t, v, is_array in params]
        return bigquery.QueryJobConfig(query_parameters=qp, **kwargs)

    def estimate(self, entity):
        """Dry run (free): bytes the SELECT would scan if it had to run as a query."""
        sql, params = select_sql(self.source, self.model, entity)
        job = self.client.query(sql, job_config=self._job_config(params, dry_run=True, use_query_cache=False))
        return job.total_bytes_processed

    def download(self, entity, execute=False):
        """Download one table -> (pyarrow.Table with local column names, details for the manifest)."""
        table_id = self._table_id(entity)
        before = self.client.get_table(table_id)
        columns = list(self.model.entities[entity].columns)
        if needs_query(self.source, entity):
            if not execute:
                raise CostGuard(f"{entity}: bảng có điều kiện where nên phải chạy query tính tiền; "
                                "xem `estimate` rồi chạy lại với --execute")
            sql, params = select_sql(self.source, self.model, entity)
            job = self.client.query(sql, job_config=self._job_config(
                params, maximum_bytes_billed=self.source.max_bytes_billed))
            arrow = job.to_arrow(create_bqstorage_client=False)
            method, billed = "query", job.total_bytes_billed or 0
        else:
            table = self.source.tables[entity]
            wanted = {source_column(table, c) for c in columns}
            fields = [f for f in before.schema if f.name in wanted]
            rows = self.client.list_rows(before, selected_fields=fields)
            arrow = rows.to_arrow(create_bqstorage_client=False)
            arrow = arrow.select([source_column(table, c) for c in columns]).rename_columns(columns)
            method, billed = "tabledata.list", 0
        after = self.client.get_table(table_id)
        if after.modified != before.modified:
            raise SourceChanged(f"{entity}: bảng nguồn bị sửa trong lúc tải ({before.modified} → {after.modified}); "
                                "chạy lại snapshot")
        return arrow, {"source_table": table_id, "rows": arrow.num_rows, "method": method, "bytes_billed": billed,
                       "source_modified": before.modified.isoformat(), "source_rows": before.num_rows}
