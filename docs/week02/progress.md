# Tiến độ tuần 2

Cập nhật ngày 09/11/2026. Nhánh làm việc: `feat/week02-crawler-mcp`, ticket [#2](https://github.com/dtvn-training/2026-HN-LeDucChinh/issues/2).

## Việc cần làm

- [x] Chuẩn bị môi trường máy công ty: Python 3.15, gcloud + ADC, PostgreSQL 18 cài trực tiếp (không Docker).
- [x] MCP Hello có 3 tool (`echo`, `add`, `current_time`), chạy stdio; đã gọi thử bằng MCP client Python.
- [ ] Thử MCP Hello bằng MCP Inspector và một client (Claude Desktop hoặc Copilot Chat).
- [x] Crawler pilot: đọc bằng API xem trước, lọc vùng/kỳ, UPSERT trong transaction, ghi `crawl_log`.
- [x] Chạy lại cùng mẫu không tạo dòng trùng.
- [x] Quét BigQuery 1 lần, lưu Parquet (crawl 6, 73,83 GB, 45.509.962 dòng).
- [ ] Nạp đủ vào PostgreSQL. Máy công ty chưa xong (crawl 8, 9 bị dừng vì tắt máy cuối ngày).
- [ ] Đối chiếu 5 câu SQL giữa BigQuery và local.
- [ ] Hoàn thiện thiết kế tool, hướng dẫn chạy và kết quả thử.

## Đang dở: nạp đủ ở máy cá nhân (tối 09/11/2026)

Việc tiếp theo là nạp đủ tháng 10 vào PostgreSQL của máy cá nhân (Docker, cổng 5433).
**Không chạy `--snapshot --execute`**: nguồn đã được quét, quét lại tốn thêm 73 GB.

1. Chuẩn bị: `docker compose up -d`; `.env` có `PGPORT=5433` (xem `.env.example`);
   `pip install -r requirements.txt`; chạy `db/migrations/02_crawl_log_scope.sql` và
   `03_indexes_source_ref.sql` trên `ads_local` nếu database Docker đã tạo trước ngày 09/11.
2. Tải lại kết quả quét (không quét lại, 0 byte; chỉ được **trước khoảng 15h ngày 10/11/2026**):
   `python scripts/crawl.py --snapshot --resume-job ff7fea88-012b-4c25-97e5-cc5c356aa965`.
   Quá hạn thì chép thư mục `data/snapshots/scope_de_fr_es_20261001_20261031/` từ máy công ty.
3. Nạp: `python scripts/crawl.py --load-snapshot --truncate-first`. COPY đi qua `psql`, tự dùng `psql`
   trong container `dac-postgres` nếu máy không cài. Muốn có dữ liệu nhanh để code thì thêm `--limit 2000000`.
4. Nếu nạp xong trước khoảng 15h ngày 10/11: `python scripts/reconcile.py --execute`
   (dry run trước, quét vài GB trên bảng kết quả tạm).

## Crawler pilot

```text
python scripts/crawl.py --pilot 1000 --dry-run    # đọc và lọc, không ghi database
python scripts/crawl.py --pilot 1000              # mặc định DE,FR,ES và 01–31/10/2026
python -m unittest discover -s tests              # kiểm thử phần lọc/biến đổi
```

Chế độ pilot dùng `tabledata.list` nên không tạo query job và không tốn bytes. Mẫu là 1.000 dòng đầu,
không lọc và không ngẫu nhiên, nên chỉ dùng để thử pipeline, không suy ra số liệu của phạm vi.
Chế độ nạp đủ phạm vi chưa có; cần một query trả phí khoảng 73 GB và sẽ làm sau khi được duyệt.

Kết quả ngày 09/11/2026 trên PostgreSQL 18 máy công ty:

| Chỉ số | Lần 1 | Lần 2 |
|---|---|---|
| Dòng nguồn đọc | 1.000 | 1.000 |
| Bản ghi vùng DE/FR/ES | 766 | 766 |
| Ngoài kỳ tháng 10 | 509 | 509 |
| Ngày chính lỗi | 0 | 0 |
| Dòng mới: advertisers / creatives / creative_regions | 159 / 185 / 257 | 0 / 0 / 0 |

- Theo vùng: DE 153, ES 54, FR 50. Không có creative mồ côi, không có dòng nằm ngoài kỳ.
- 81/257 dòng vùng thiếu hai cận lượt hiển thị; giữ NULL như nguồn.
- `crawl_log` có 2 lượt `success`, ghi phạm vi, số dòng và `bytes_billed = 0`.

Quy tắc nạp theo [thiết kế database](../week01/database-design.md): UPSERT theo khóa, cập nhật `updated_at`,
không xóa vùng cũ, dừng và ghi `failed` nếu một khóa có nhiều bản ghi khác nhau.
Ngày `first_shown/last_shown` lỗi bị đếm và bỏ qua (giống `SAFE.PARSE_DATE` trong SQL nguồn);
ngày kỳ thống kê lỗi được lưu NULL và đếm riêng.

## Nạp đủ phạm vi: quét nguồn đúng một lần

Bảng nguồn 163,8 triệu dòng, 140,8 GB, không phân vùng: query nào cũng quét khoảng 73 GB dù lọc ít.
Vì vậy chỉ quét **một lần**, rồi lưu kết quả thành **file Parquet trên máy**. Mọi lần nạp lại
PostgreSQL chỉ đọc file này, không đụng BigQuery.

Không lưu bảng trên BigQuery vì project đang ở **BigQuery Sandbox**: chỉ cho lưu 10 GB. Lần chạy đầu
ghi vào bảng riêng đã bị chặn với lỗi `quotaExceeded` (crawl 4, không tính byte nào). Kết quả query thì
được BigQuery giữ tạm 24 giờ miễn phí, không tính vào 10 GB, nên ta tải nó về bằng Storage Read API.

```text
python scripts/crawl.py --snapshot                      # dry run: 73.825.330.318 bytes
python scripts/crawl.py --snapshot --execute            # quét thật 1 lần, tải Parquet
python scripts/crawl.py --snapshot --resume-job JOB_ID  # tải lại trong 24 giờ, không quét lại
python scripts/crawl.py --load-snapshot --limit 5000    # chạy thử nạp 5.000 dòng đầu
python scripts/crawl.py --load-snapshot --truncate-first
python scripts/reconcile.py [--execute]                 # đối chiếu Q01, Q05, Q08, Q10, Q14 (trong 24 giờ)
```

- **Snapshot** ([snapshot_scope.sql](../../sql/snapshot_scope.sql)): cùng điều kiện với
  `source_scope.sql`, ngày đã đổi sang `DATE`. Giữ cả dòng có ngày chính lỗi (`dates_valid = FALSE`)
  để đếm mà không phải quét lại nguồn. URL creative luôn có dạng
  `.../advertiser/<advertiser_id>/creative/<creative_id>` nên chỉ giữ URL khác mẫu; crawler tạo lại
  URL đầy đủ khi nạp, không mất dữ liệu.
- **File**: `data/snapshots/scope_de_fr_es_20261001_20261031/snapshot.parquet` cùng `manifest.json`
  (job ID, bytes, số dòng). Thư mục `data/` không đưa lên git; mang sang máy khác bằng cách chép tay.
  Tool từ chối quét lại nếu thư mục đã có `manifest.json`.

Kết quả lần quét ngày 09/11/2026 (crawl 6): **73.826.041.856 bytes billed**, 45.509.962 dòng (job và
Parquet khớp nhau), file 2,28 GB, tải về mất khoảng 8 phút. Số dòng lớn hơn 43,5 triệu của tuần 1 vì
snapshot giữ cả dòng ngày lỗi và nguồn đã cập nhật sau ngày 04/11.
- **Nạp**: `COPY` vào bảng tạm, kiểm tra xung đột bằng SQL (khóa vùng, creative, advertiser có
  nhiều bộ giá trị khác nhau thì dừng và ghi `failed`), rồi UPSERT hàng loạt trong một transaction.
  Index phụ được xóa trước khi nạp, tạo lại sau đó, rồi chạy `ANALYZE`.
- **Đối chiếu**: gộp 5 câu vào một query `GROUP BY ROLLUP(region_code)`, nên snapshot chỉ bị quét một lần.

Đã thử miễn phí: luồng COPY, kiểm tra và UPSERT trên 257 dòng mẫu cho kết quả giống pilot; dữ liệu
mâu thuẫn bị dừng mà không đụng bảng thật.

**Index** ([03_indexes_source_ref.sql](../../db/migrations/03_indexes_source_ref.sql)): bỏ index trên
cột cũ luôn NULL; thay index `region_code` bằng `(region_code, first_shown)` và
`(region_code, last_shown)` cho Q11–Q13, Q15. Chưa phân vùng PostgreSQL; sẽ đo thời gian 15 câu ở
tuần 3 và chỉ phân vùng theo `region_code` nếu có câu chạy quá 10 giây.

## Ước lượng dung lượng nạp đủ

Kích thước dòng trung bình đo trên mẫu: advertisers 129 B, creatives 216 B, creative_regions 88 B.
Nhân với số dòng đã kiểm chứng ở tuần 1 (1.151.187 / 35.698.569 / 43.509.957) và cộng index,
ước lượng khoảng **15–22 GB**. Bảng `creatives` chiếm nhiều nhất vì có URL trang creative.
Đây là ước lượng thô từ mẫu nhỏ, không ngẫu nhiên; cần đo lại sau khi nạp đủ.

- Máy công ty còn trống khoảng 146 GB, đủ chỗ. Kế hoạch ghi 10–20 GB, nên cần báo mentor nếu vượt.
- Nạp đủ phải đổi sang `COPY` vào bảng tạm rồi UPSERT theo lô; cách `executemany` hiện tại chỉ hợp với pilot.
- Index `idx_creatives_first_shown` nằm trên cột cũ luôn NULL; có thể bỏ để tiết kiệm chỗ.

## Môi trường

Máy công ty dùng PostgreSQL cài trực tiếp ở cổng 5432; máy cá nhân dùng Docker ở cổng 5433.
Crawler đọc kết nối từ `.env` (xem `.env.example`), nên code không đổi giữa hai máy.

Database đã tồn tại từ trước cần chạy migration một lần:
[02_crawl_log_scope.sql](../../db/migrations/02_crawl_log_scope.sql). Database mới tạo từ
`01_schema.sql` đã có sẵn các cột này. Nếu tạo bảng bằng pgAdmin với user `postgres`, cần chuyển
chủ sở hữu bảng sang `ads_user` (`ALTER TABLE ... OWNER TO ads_user`).
