"""Connector: lấy dữ liệu từ nguồn. Hiện có BigQuery; nguồn khác (CSV/Parquet...) thêm cùng giao diện."""


def make_connector(source, model):
    if source.connector == "bigquery":
        from .bigquery import BigQuerySource
        return BigQuerySource(source, model)
    raise ValueError(f"connector '{source.connector}' chưa hỗ trợ")
