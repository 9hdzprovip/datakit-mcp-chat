# Trạng thái dataset thelook

Nguồn: `bigquery-public-data.thelook_ecommerce`. Bắt đầu 04/12/2026 (dataset đầu tiên, làm tay cùng lúc với lõi
datakit; các bước sau này được viết thành skill `/dataset-onboard`).

| Bước | Trạng thái | Ngày | Ghi chú |
|---|---|---|---|
| 1. Khảo sát nguồn | ✅ | 04/12 | `profile.md`: 7 bảng, 9 quan hệ ứng viên, 3 vòng, 27 cảnh báo cột |
| 2. model.yaml (duyệt) | ✅ | 04/12 | 7 entity, 15 measure, 21 dimension |
| 3. Ước chi phí | ✅ | 04/12 | 0 byte tính tiền (không bảng nào có `where`) |
| 4. Tải và nạp | ✅ | 04/12 | snapshot `20261204T035910Z`; 3,35 triệu dòng; khóa ngoại mồ côi 0 |
| 5. Kiểm dữ liệu | ✅ | 04/12 | xem "Đặc điểm dữ liệu" |
| 6. Đối chiếu (reconcile) | ✅ | 04/12 | 12/12 khớp |
| 7. LibreChat | ✅ | 04/12 | service `thelook-mcp`, cổng máy 8001, MCP server `thelook` |
| 8. Đánh giá main/holdout | ✅ | 04/12 | main 15/15; holdout 5/6 theo bộ chấm cũ, 6/6 sau khi sửa bộ chấm (H05 trả lời đúng) |

## Quyết định đã duyệt

- Lấy cả 7 bảng (ban đầu 4; thêm `inventory_items`, `distribution_centers`, `events` để có giá vốn/lợi nhuận, tồn
  kho, hành vi web, và để thiết kế compiler trên đủ quan hệ).
- Doanh thu = tổng `sale_price`, bỏ dòng hàng `Cancelled` và `Returned` (đề xuất, người dùng không phản đối).
- Mốc thời gian = ngày đặt đơn (`orders.created_at`).
- Ba vòng: bỏ `order_items.product_id → products` (đi qua `inventory_items`, kiểm 0 dòng lệch), bỏ
  `order_items.user_id → users` (đi qua `orders`), không nạp `inventory_items.product_distribution_center_id`.
- Không nạp: tên, email, địa chỉ, mã bưu chính, tọa độ, `user_geom` của users; `ip_address`, `postal_code` của events.
- `null_strings: ["null"]`.

## Đặc điểm dữ liệu

- Dữ liệu giả lập, Google sinh lại hằng ngày → đối chiếu luôn dùng snapshot.
- `order_items.created_at` lệch -3,8 đến +95,8 giờ so với `orders.created_at`; 6.445 dòng hàng (3,6%) khác tháng.
- Có ngày ở tương lai (ngày giao hàng tới 11/12/2026).
- 46% sự kiện web không có `user_id` (khách chưa đăng nhập) → nhóm null khi nhóm theo thuộc tính khách.
- Chuỗi "null" thay cho trống: `users.city` 927 dòng, `events.city` 22.563 dòng (đã đổi thành NULL khi nạp).

## Việc còn mở

- Số phiên theo loại sự kiện (count_distinct trên 2,4 triệu dòng) ~8 giây; chưa cần tối ưu thêm.
- Eval lần 2 (10/12, sau giờ/thứ và xếp hạng 2 chiều): main 15/15, holdout 6/6, TB 5,4 / 6,7 s/câu. 2 câu có số
  không thấy trong kết quả tool (M05 chênh lợi nhuận 285 nghìn, M12 "chênh ~190 đơn"): mô hình tự trừ, có ghi "tự
  tính", đã kiểm tay đúng.
- 10/12 `/dataset-discover` (30 câu tự sinh, gọi thật): A 12, A* 9, B 2, C 5, D 2. Chi tiết `discovery.md`.
- 10/12 trung vị/phân vị (#31): `median_item_price`; reconcile khớp. Giá trị đơn trung vị vẫn chưa có (hai tầng).


- 11/12 measure tỷ lệ (đã duyệt ở discover): `gross_margin_percent`, `return_rate_percent`, `purchases_per_100_sessions`;
  reconcile 20/20. Discover D10, D11, D23: A* → A. Tổng: A 16, A* 7, B 0, C 5, D 2.
- 11/12 eval lần 3 (sau measure tỷ lệ, deepseek-flash): main 14/15, holdout 6/6. M06 gọi `return_rate_percent` (đạt);
  H03 tự dùng `gross_margin_percent` cho "lãi ít nhất". M10 trượt: mô hình chọn `records order_items` (5 dòng hàng)
  thay vì `orders` (5 đơn); chạy lại riêng M10 hai lần đều đạt → dao động của mô hình (2/3), không sửa prompt, để mở.
  Ghi nhận dữ liệu: 48 dòng hàng có `returned_at` sau hôm nay (dữ liệu giả lập sinh ngày tương lai).
