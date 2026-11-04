# Thiết kế PostgreSQL local

Đã dựng database và kiểm chứng khóa trên phạm vi DE/FR/ES giao tháng 10/2026; sẵn sàng review.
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
- Trong snapshot kiểm chứng: 43.509.957 dòng vùng, không trùng khóa creative–region và không có creative thuộc nhiều advertiser. Kiểm tra lại sau mỗi crawl, không coi là bảo đảm vĩnh viễn của nguồn.
- `first_shown/last_shown` ở `creatives` là cột cũ giữ tương thích; crawler không nạp hai cột này. Ngày nguồn lưu và truy vấn tại `creative_regions`.

## 3. Quy tắc nạp dự kiến

1. Kiểm tra ID và ngày; tách dòng lỗi, giữ NULL ở trường tùy chọn.
2. Nạp `advertisers` → `creatives` → `creative_regions` trong transaction.
3. UPSERT theo khóa: có thì cập nhật, chưa có thì thêm; cập nhật `updated_at` rõ trong câu lệnh.
4. Với vùng, cập nhật ngày và hai cận khi nạp lại; không dùng `DO NOTHING` nếu cần refresh thống kê.
5. Trường được lấy từ snapshot nguồn thay thế giá trị cũ, kể cả NULL; không cập nhật trường không được lấy. Không xóa vùng cũ khi chỉ lấy một phần nguồn. Nếu một khóa có nhiều bản ghi khác nhau thì dừng/ghi lỗi, không chọn tùy ý.
6. Mỗi lượt crawl tạo log riêng, sau đó cập nhật kết quả thành công/thất bại.

Đây là thiết kế cho crawler tuần 2, chưa phải chức năng đã triển khai.

## 4. Index và kiểm tra

Hiện có index cho `creatives.advertiser_id`, `creatives.first_shown`,
`creative_regions.region_code`, `crawl_log.started_at` và index từ khóa chính.
Index ngày hiện nằm ở bảng creative cũ; cần xem lại sau khi chốt truy vấn theo ngày vùng.

Kiểm tra ngày 04/11/2026: container healthy, pgAdmin kết nối đúng `ads_local`,
32 cột cùng các khóa/index chính khớp file SQL. Có 1 advertiser, 1 creative, 2 dòng vùng và 0 log crawl.
Đã có [kết quả kiểm chứng nguồn](verification-results.md). Chưa có kiểm thử crawler/UPSERT hoặc đối chiếu trên PostgreSQL; thực hiện ở tuần 2.
