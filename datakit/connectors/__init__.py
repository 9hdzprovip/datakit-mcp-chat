"""Connectors read data from a source. BigQuery for now; others (CSV, Parquet...) should offer the same interface."""


def make_connector(source, model):
    if source.connector == "bigquery":
        from .bigquery import BigQuerySource
        return BigQuerySource(source, model)
    raise ValueError(f"connector '{source.connector}' chưa hỗ trợ")
