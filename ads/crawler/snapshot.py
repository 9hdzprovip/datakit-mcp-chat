"""Snapshot of the crawl scope: scan the BigQuery source exactly once and keep the result as local Parquet.

Why not store a table on BigQuery: the project is a BigQuery Sandbox limited to 10 GB of storage. BigQuery keeps query
results for free for 24 hours (outside those 10 GB); we download them with the Storage Read API and write Parquet
(compressed by column, about 3-5 GB). Every later PostgreSQL load only reads the Parquet file.
"""

import hashlib
import json
import os
from datetime import datetime, timezone

from common.settings import BQ_PROJECT, ROOT

LOCATION = "US"  # must match the location of the public dataset
MAX_BYTES = 80_000_000_000
SNAPSHOT_SQL = ROOT / "sql" / "snapshot_scope.sql"
SNAPSHOT_DIR = ROOT / "data" / "snapshots"
SNAPSHOT_COLUMNS = (
    "advertiser_id", "advertiser_disclosed_name", "advertiser_legal_name", "advertiser_location",
    "advertiser_verification_status", "creative_id", "creative_page_url_override", "ad_format_type",
    "topic", "is_funded_by_google_ad_grants", "ad_funded_by", "region_code", "first_shown",
    "last_shown", "times_shown_start_date", "times_shown_end_date", "times_shown_availability_date",
    "times_shown_lower_bound", "times_shown_upper_bound", "dates_valid", "invalid_raw_dates",
)


class SnapshotExists(RuntimeError):
    """A snapshot of this scope already exists; reuse it instead of scanning the source again."""


def scope_name(regions, start, end):
    return f"scope_{'_'.join(r.lower() for r in regions)}_{start:%Y%m%d}_{end:%Y%m%d}"


def snapshot_dir(regions, start, end):
    return SNAPSHOT_DIR / scope_name(regions, start, end)


def read_manifest(directory):
    path = directory / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _job_config(regions, start, end, dry_run):
    from google.cloud import bigquery

    return bigquery.QueryJobConfig(
        dry_run=dry_run,
        use_query_cache=False,
        maximum_bytes_billed=MAX_BYTES,
        query_parameters=[
            bigquery.ArrayQueryParameter("regions", "STRING", list(regions)),
            bigquery.ScalarQueryParameter("start_date", "DATE", start),
            bigquery.ScalarQueryParameter("end_date", "DATE", end),
        ],
    )


def export_snapshot(regions, start, end, execute, resume_job=None, progress=None):
    """Dry run; with execute=True, run the query (or reuse a job from the last 24 hours) and write Parquet.

    Returns the manifest. Refuses if the snapshot folder of this scope already has one.
    """
    from google.api_core.retry import Retry
    from google.cloud import bigquery

    directory = snapshot_dir(regions, start, end)
    if read_manifest(directory):
        raise SnapshotExists(f"Đã có snapshot {directory}; dùng lại, không quét nguồn lần nữa")

    sql = SNAPSHOT_SQL.read_text(encoding="utf-8")
    retry = Retry(deadline=60)
    with bigquery.Client(project=BQ_PROJECT) as client:
        if resume_job:
            job = client.get_job(resume_job, location=LOCATION, timeout=30, retry=retry)
            info = {"resumed_job": True}
        else:
            dry = client.query(sql, job_config=_job_config(regions, start, end, True),
                               location=LOCATION, timeout=60, retry=retry)
            info = {"estimated_bytes": dry.total_bytes_processed}
            if dry.total_bytes_processed > MAX_BYTES:
                raise RuntimeError(f"Dự kiến quét {dry.total_bytes_processed} bytes, vượt giới hạn {MAX_BYTES}")
            if not execute:
                return {"directory": str(directory), **info, "executed": False}
            job = client.query(sql, job_config=_job_config(regions, start, end, False),
                               location=LOCATION, timeout=60)
        rows = job.result(timeout=3600)
        manifest = {
            "regions": list(regions), "start": str(start), "end": str(end),
            "sql_sha256": hashlib.sha256(sql.encode()).hexdigest(),
            "job_id": job.job_id, "result_table": str(job.destination),
            "job_ended_utc": job.ended.isoformat() if job.ended else None,
            "bytes_processed": job.total_bytes_processed, "bytes_billed": job.total_bytes_billed,
            "job_rows": rows.total_rows, **info,
        }
        directory.mkdir(parents=True, exist_ok=True)
        written = _write_parquet(rows, directory / "snapshot.parquet", progress)

    if written != manifest["job_rows"]:
        raise RuntimeError(f"Số dòng Parquet {written} khác số dòng job {manifest['job_rows']}")
    manifest.update(parquet_rows=written, parquet_bytes=(directory / "snapshot.parquet").stat().st_size,
                    created_utc=datetime.now(timezone.utc).isoformat())
    (directory / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8")
    return {"directory": str(directory), "executed": True, **manifest}


def _write_parquet(rows, path, progress=None):
    """Write to a temporary file and rename it when done, so a partial file is never taken for a snapshot."""
    import pyarrow.parquet as pq
    from google.cloud import bigquery_storage

    tmp = path.with_suffix(".parquet.part")
    writer, written = None, 0
    try:
        for batch in rows.to_arrow_iterable(bqstorage_client=bigquery_storage.BigQueryReadClient()):
            batch = batch.select(list(SNAPSHOT_COLUMNS))
            if writer is None:
                writer = pq.ParquetWriter(tmp, batch.schema, compression="zstd")
            writer.write_batch(batch)
            written += batch.num_rows
            if progress:
                progress(written)
    finally:
        if writer is not None:
            writer.close()
    os.replace(tmp, path)
    return written


def iter_snapshot_batches(directory, limit=None, batch_size=50_000):
    """Read the snapshot Parquet as pyarrow.RecordBatch objects; `limit` is for trial runs."""
    import pyarrow.parquet as pq

    remaining = limit
    for batch in pq.ParquetFile(directory / "snapshot.parquet").iter_batches(
            batch_size=batch_size, columns=list(SNAPSHOT_COLUMNS)):
        if remaining is not None:
            if remaining <= 0:
                return
            batch = batch.slice(0, remaining)
            remaining -= batch.num_rows
        yield batch
