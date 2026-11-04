# Thiết kế PostgreSQL local

Đã dựng database; thiết kế còn chờ kiểm chứng khóa nguồn và mentor review.
Định nghĩa đầy đủ: [01_schema.sql](../../db/init/01_schema.sql).

## 1. Môi trường

| Thành phần | Cấu hình |
|---|---|
| PostgreSQL | 17, chạy bằng Docker Compose |
| Container / database / user | `dac-postgres` / `ads_local` / `ads_user` |
| Kết nối từ Windows | `127.0.0.1:5433` → cổng container `5432` |
| Lưu trữ | Volume `postgres_data` |
| Quản lý | pgAdmin kết nối vào cùng database trong Docker |

File SQL chỉ khởi tạo khi thư mục dữ liệu còn trống. Sửa bảng qua pgAdmin không tự sửa file SQL;
sửa file SQL cũng không tự cập nhật database cũ. Database đã tồn tại cần lệnh `ALTER TABLE` phù hợp.

## 2. Bốn bảng

| Bảng | Khóa chính | Nội dung |
|---|---|---|
| `advertisers` | `advertiser_id` | Tên công khai/pháp lý, vị trí, trạng thái xác minh, thời điểm tạo/cập nhật local |
| `creatives` | `creative_id` | Advertiser, URL, định dạng, chủ đề, tài trợ, thời điểm cập nhật local |
| `creative_regions` | `(creative_id, region_code)` | Ngày đầu/cuối tại vùng, kỳ thống kê, ngày sẵn có và hai cận lượt hiển thị |
| `crawl_log` | `crawl_id` tự sinh | Bắt đầu/kết thúc, trạng thái `running/success/failed`, số dòng tải về và lỗi |

```text
advertisers (1) → (N) creatives (1) → (N) creative_regions
crawl_log: lịch sử chạy crawler riêng biệt
```

- `creatives.advertiser_id` là khóa ngoại bắt buộc.
- `creative_regions.creative_id` là khóa ngoại; xóa creative sẽ xóa các vùng liên quan.
- Khóa creative–region còn là giả định: cần kiểm tra nguồn có nhiều kỳ/bản ghi cho cùng cặp hay không.
- Schema hiện giữ `first_shown/last_shown` ở `creatives` để tương thích bản cũ. Chưa định nghĩa cách tính hai cột này; truy vấn ngày nguồn dùng `creative_regions`.

## 3. Quy tắc nạp dự kiến

1. Kiểm tra ID và ngày; tách dòng lỗi, giữ NULL ở trường tùy chọn.
2. Nạp `advertisers` → `creatives` → `creative_regions` trong transaction.
3. UPSERT theo khóa: có thì cập nhật, chưa có thì thêm; cập nhật `updated_at` rõ trong câu lệnh.
4. Với vùng, cập nhật ngày và hai cận khi nạp lại; không dùng `DO NOTHING` nếu cần refresh thống kê.
5. Không xóa vùng cũ khi chỉ lấy một phần nguồn. Cách xử lý NULL và chọn bản ghi khi nguồn trùng còn cần chốt.
6. Mỗi lượt crawl tạo log riêng, sau đó cập nhật kết quả thành công/thất bại.

Đây là thiết kế cho crawler tuần 2, chưa phải chức năng đã triển khai.

## 4. Index và kiểm tra

Hiện có index cho `creatives.advertiser_id`, `creatives.first_shown`,
`creative_regions.region_code`, `crawl_log.started_at` và index từ khóa chính.
Index ngày hiện nằm ở bảng creative cũ; cần xem lại sau khi chốt truy vấn theo ngày vùng.

Kiểm tra ngày 04/11/2026: container healthy, pgAdmin kết nối đúng `ads_local`,
32 cột cùng các khóa/index chính khớp file SQL. Có 1 advertiser, 1 creative, 2 dòng vùng và 0 log crawl.
Chưa có kết quả kiểm thử crawler/UPSERT trên dữ liệu BigQuery thực.
