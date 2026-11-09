# Tiến độ tuần 2

Cập nhật ngày 09/11/2026. Nhánh làm việc: `feat/week02-crawler-mcp`, ticket [#2](https://github.com/dtvn-training/2026-HN-LeDucChinh/issues/2).

## Việc cần làm

- [x] Chuẩn bị môi trường máy công ty: Python 3.15, gcloud + ADC, PostgreSQL 18 cài trực tiếp (không Docker).
- [x] MCP Hello có 3 tool (`echo`, `add`, `current_time`), chạy stdio; đã gọi thử bằng MCP client Python.
- [ ] Thử MCP Hello bằng MCP Inspector và một client (Claude Desktop hoặc Copilot Chat).
- [x] Crawler pilot: đọc bằng API xem trước, lọc vùng/kỳ, UPSERT trong transaction, ghi `crawl_log`.
- [x] Chạy lại cùng mẫu không tạo dòng trùng.
- [ ] Snapshot BigQuery (trả phí, cần duyệt) và nạp đủ phạm vi; đối chiếu 3–5 SQL giữa BigQuery và local.
- [ ] Hoàn thiện thiết kế tool, hướng dẫn chạy và kết quả thử.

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
