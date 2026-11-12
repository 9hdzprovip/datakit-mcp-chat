# Tiến độ tuần 2

Cập nhật ngày 12/11/2026. Ticket [#2](https://github.com/dtvn-training/2026-HN-LeDucChinh/issues/2)
(nhánh `feat/week02-crawler-mcp`) và [#4](https://github.com/dtvn-training/2026-HN-LeDucChinh/issues/4)
(đối chiếu, thử 15 câu trên LibreChat).

## Việc cần làm

- [x] Chuẩn bị môi trường máy công ty: Python 3.15, gcloud + ADC, PostgreSQL 18 cài trực tiếp, Docker Desktop.
- [x] MCP Hello có 3 tool (`echo`, `add`, `current_time`), chạy stdio; đã gọi thử bằng MCP client Python.
- [x] Crawler pilot: đọc bằng API xem trước, lọc vùng/kỳ, UPSERT trong transaction, ghi `crawl_log`.
- [x] Chạy lại cùng mẫu không tạo dòng trùng.
- [x] Quét BigQuery 1 lần, lưu Parquet (crawl 6, 73,83 GB, 45.509.962 dòng).
- [x] Nạp đủ vào PostgreSQL (crawl 11, 11/11/2026).
- [x] MCP DAC Ads: 7 tool chỉ đọc cho Q01–Q15, chạy stdio và HTTP; bảng tổng hợp sẵn để tool trả lời nhanh.
- [x] LibreChat + DeepSeek gọi được MCP qua Docker Compose (profile `chat`).
- [x] Đối chiếu 5 câu SQL giữa kết quả BigQuery (file Parquet của snapshot) và local: khớp 20/20 chỉ số.
- [x] Thử 15 câu hỏi nghiệp vụ trong LibreChat, ghi lại tool mô hình chọn: đúng tool 15/15,
      xem [librechat-test.md](librechat-test.md).

## Đối chiếu snapshot với PostgreSQL (12/11/2026)

Bảng kết quả tạm của job snapshot trên BigQuery đã hết hạn ngày 10/11, nên đối chiếu với file Parquet:
`python scripts/reconcile.py --parquet`. File này là bản tải nguyên vẹn kết quả job BigQuery
(job `ff7fea88-…`, `job_rows` = `parquet_rows` = 45.509.962). DuckDB đếm phía Parquet, cùng điều kiện lọc
với lúc nạp (ngày chính hợp lệ, đủ 3 khóa); PostgreSQL đếm trực tiếp trên bảng thật, không qua bảng tổng hợp.

Không quét lại nguồn vì hai lý do: tốn khoảng 73 GB, và nguồn vẫn được cập nhật (43,5 triệu dòng ở lần
kiểm chứng tuần 1, 45,5 triệu dòng ngày 09/11) nên số quét hôm nay không còn so được với dữ liệu đã nạp
từ snapshot 09/11.

| Chỉ số | DE | ES | FR | TỔNG | Kết quả |
|---|---|---|---|---|---|
| Nhà quảng cáo (Q01) | 818.952 | 690.874 | 706.882 | 1.166.484 | khớp |
| Creative (Q05, Q10) | 21.565.327 | 10.868.530 | 13.076.105 | 37.363.647 | khớp |
| Creative Google Ad Grants (Q08) | 89.465 | 30.229 | 69.096 | 137.476 | khớp |
| Bản ghi vùng (Q14) | 21.565.327 | 10.868.530 | 13.076.105 | 45.509.962 | khớp |
| Bản ghi đủ hai cận (Q14) | 18.829.160 | 9.390.470 | 11.135.686 | 39.355.316 | khớp |

Hai phía cho cùng một số ở cả 20 ô. Phép so này kiểm tra bước nạp Parquet vào PostgreSQL; bước tải
BigQuery về Parquet đã được kiểm bằng số dòng trong `manifest.json`. Câu SQL phía PostgreSQL chạy hơn 10 phút.

## Nạp đủ tháng 10 (crawl 11, 11/11/2026)

`python scripts/crawl.py --load-snapshot --truncate-first` trên PostgreSQL 18 máy công ty, đọc file Parquet,
không đụng BigQuery. Crawl 8, 9 trước đó dừng giữa chừng vì tắt máy cuối ngày (ghi `failed`).

| Bước | Thời gian |
|---|---|
| COPY 45.509.962 dòng vào bảng tạm qua `psql` | 12:48–12:53 (khoảng 158.000 dòng/giây) |
| Đếm dòng lỗi, kiểm tra xung đột 3 khóa | 12:53–13:12 (0 xung đột) |
| UPSERT advertisers / creatives / creative_regions | 13:12–13:14 / 13:14–13:43 / 13:43–14:12 |
| Tạo lại index, ANALYZE | 14:12–14:15 |

| Bảng | Số dòng | Dung lượng (gồm index) |
|---|---|---|
| advertisers | 1.166.484 | 203 MB |
| creatives | 37.363.647 | 9,8 GB |
| creative_regions | 45.509.962 (DE 21.565.327, FR 13.076.105, ES 10.868.530) | 7,0 GB |
| Toàn database | | 17 GB (ước tính trước: 15–22 GB) |

Số dòng khớp `manifest.json`; 0 dòng ngày lỗi, 0 dòng thiếu khóa.

Bước chậm nhất là `SELECT DISTINCT` trên mọi cột trước khi UPSERT: `INSERT ... SELECT` không chạy song song
và database dùng collation Windows (`English_United States.1252`) nên so sánh chuỗi chậm. Có thể rút ngắn
bằng lọc trùng theo khóa (`DISTINCT ON`, vì kiểm tra xung đột đã chứng minh mỗi khóa chỉ có một bộ giá trị)
và `COLLATE "C"`; chưa làm vì lần nạp hiện tại đã đúng.

Không mở bảng lớn bằng "View All Rows" trong pgAdmin: pgAdmin tải hết vào RAM (đo được 25 GB), làm
máy hết bộ nhớ. Dùng "First 100 Rows" hoặc câu SQL có `LIMIT`.

## Bảng tổng hợp cho MCP tool

Đo trên dữ liệu đủ, tool đếm trực tiếp mất 20 giây đến hơn 50 giây (5/9 lần gọi bị ngắt ở giới hạn 50 giây).
Dữ liệu chỉ đổi khi crawler nạp lại, nên [crawler/aggregates.py](../../crawler/aggregates.py) đếm sẵn
một lần vào các bảng `agg_*` ([04_aggregates.sql](../../db/migrations/04_aggregates.sql)) ngay sau
`--load-snapshot`; tool chỉ đọc các bảng này.

```text
python scripts/crawl.py --refresh-aggregates   # tính lại trên dữ liệu đang có
python scripts/check_aggregates.py             # đối chiếu với SQL đếm trực tiếp
```

Kết quả ngày 11/11/2026 (crawl 11): tính bảng tổng hợp mất 778 giây. 7 tool trả lời trong 0,02–0,14 giây.
Đối chiếu với SQL đếm trực tiếp (vùng ES và toàn phạm vi) khớp 6/6:

| Phép so | Bảng tổng hợp | Đếm trực tiếp |
|---|---|---|
| Tổng quan ES + ALL (Q01, Q05, Q08, Q10, Q14) | 0,00 s | 329,8 s |
| Top 20 nhà quảng cáo ES (Q11) | 0,02 s | 17,1 s |
| Định dạng creative, ALL (Q06) | 0,00 s | 34,2 s |
| Trạng thái xác minh nhà quảng cáo, ALL (Q04) | 0,00 s | 131,1 s |
| Creative theo ngày ghi nhận đầu, ES (Q12) | 0,01 s | 9,3 s |
| Nhóm cận dưới lượt hiển thị, ES (Q15) | 0,00 s | 76,7 s |

Chọn bảng tổng hợp thay vì phân vùng: các câu hỏi đều đếm trên cả bảng, phân vùng theo `region_code` chỉ
giảm phần dữ liệu phải quét khoảng 2–4 lần. Phân vùng theo tháng để dành khi nạp thêm tháng mới.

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
python scripts/reconcile.py --parquet                   # đối chiếu với file Parquet, không cần BigQuery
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
