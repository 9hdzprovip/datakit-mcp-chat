"""Đọc dữ liệu nguồn từ BigQuery."""

from ads.settings import BQ_TABLE
from common.settings import BQ_PROJECT
from ads.crawler.transform import SOURCE_FIELDS


def preview_rows(limit):
    """Đọc `limit` dòng đầu bằng API xem trước (tabledata.list): không tạo query job, không tính bytes.

    Mẫu không lọc và không ngẫu nhiên; chỉ dùng cho pilot.
    """
    from google.api_core.retry import Retry
    from google.cloud import bigquery

    retry = Retry(deadline=120)
    with bigquery.Client(project=BQ_PROJECT) as client:
        table = client.get_table(BQ_TABLE, timeout=30, retry=retry)
        fields = [f for f in table.schema if f.name in SOURCE_FIELDS]
        missing = set(SOURCE_FIELDS) - {f.name for f in fields}
        if missing:
            raise ValueError("Schema nguồn thiếu trường: " + ", ".join(sorted(missing)))
        return list(client.list_rows(table, selected_fields=fields, max_results=limit,
                                     page_size=min(limit, 1000), timeout=60, retry=retry))
