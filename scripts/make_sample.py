"""Tạo bộ dữ liệu mẫu nhỏ từ snapshot Parquet đầy đủ, để người khác clone repo là chạy thử được ngay.

Chọn creative theo crc32(creative_id) % N == 0: cố định giữa các lần chạy và giữ trọn mọi bản ghi
vùng của creative được chọn, nên số liệu theo creative và theo vùng vẫn nhất quán. Một nhà quảng cáo
chỉ còn một phần creative, nên số đếm nhỏ hơn dữ liệu thật khoảng N lần.

Chạy: python scripts/make_sample.py [--rate 1000] [--out samples/oct2026_de_fr_es]
Nạp:  python scripts/crawl.py --load-snapshot samples/oct2026_de_fr_es --truncate-first
"""

import argparse
import json
import sys
import zlib
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crawler.settings import ROOT  # noqa: E402
from crawler.snapshot import SNAPSHOT_DIR, read_manifest  # noqa: E402

DEFAULT_SOURCE = SNAPSHOT_DIR / "scope_de_fr_es_20261001_20261031"
DEFAULT_OUT = ROOT / "samples" / "oct2026_de_fr_es"


def keep(creative_id, rate):
    """Chọn creative cố định theo mã: crc32 không đổi giữa các máy và phiên bản Python."""
    return creative_id is not None and zlib.crc32(creative_id.encode("utf-8")) % rate == 0


def main():
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE, help="thư mục snapshot đầy đủ")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="thư mục mẫu (đưa vào git)")
    parser.add_argument("--rate", type=int, default=1000, help="lấy 1/N creative (mặc định 1000)")
    args = parser.parse_args()

    source = read_manifest(args.source)
    if not source:
        sys.exit(f"Không thấy snapshot đầy đủ ở {args.source}")
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / "snapshot.parquet"

    reader = pq.ParquetFile(args.source / "snapshot.parquet")
    writer, kept, read = None, 0, 0
    for batch in reader.iter_batches(batch_size=500_000):
        ids = batch.column("creative_id").to_pylist()
        mask = pa.array([keep(i, args.rate) for i in ids])
        part = pa.Table.from_batches([batch]).filter(mask)
        if writer is None:
            writer = pq.ParquetWriter(target, part.schema, compression="zstd")
        if part.num_rows:
            writer.write_table(part)
        kept += part.num_rows
        read += batch.num_rows
        print(f"  đã đọc {read:,} dòng, giữ {kept:,}", file=sys.stderr, flush=True)
    writer.close()

    creatives = pc.count_distinct(pq.read_table(target, columns=["creative_id"])["creative_id"]).as_py()
    manifest = {
        "regions": source["regions"], "start": source["start"], "end": source["end"],
        "job_id": source["job_id"], "sql_sha256": source.get("sql_sha256"),
        "sample": {"method": f"crc32(creative_id) % {args.rate} == 0", "rate": args.rate,
                   "source_rows": source["parquet_rows"], "creatives": creatives},
        "parquet_rows": kept, "parquet_bytes": target.stat().st_size,
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }
    (args.out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                            encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
