# Lỗ hổng của chatbot thelook (skill `dataset-discover`)

10/12/2026. Nguồn câu hỏi: **tự sinh**: agent `user-questions` viết 30 câu, chỉ đọc `profile.md` (không đọc model).
Dịch sang 23 lời gọi tool rồi gọi thật qua MCP (`data/datakit/discover/thelook_calls.json`, không tốn token mô
hình). 7 câu không cần gọi vì đã rõ loại (thiếu dimension, trung vị, cohort, dữ liệu không có).

| Loại | Nghĩa | Số câu |
|---|---|---|
| A | Trả lời được, số trả lời thẳng câu hỏi | 12 |
| A* | Được, nhưng mô hình phải tự chia/trừ/gộp | 9 |
| B | Thiếu khai báo model | 2 |
| C | Thiếu khả năng engine | 5 |
| D | Dữ liệu không có | 2 |

## Từng câu

| ID | Câu hỏi | Loại | Lời gọi / lý do |
|---|---|---|---|
| D01 | Doanh thu tháng 11/2026 | A | `revenue`, lọc `order_date` |
| D02 | Số đơn bị hủy từ đầu năm | A | `orders`, lọc `order_status = Cancelled` |
| D03 | Hàng tồn chưa bán, tổng giá vốn | A | `units_in_stock`, `stock_value` |
| D04 | Top 10 brand doanh thu 2026 | A | `revenue` × `brand`, limit 10 |
| D05 | Sản phẩm 6 tháng không bán được cái nào | **C** | tool chỉ trả nhóm CÓ dòng; sản phẩm 0 lượt bán không bao giờ hiện ra (sort asc cho các sản phẩm bán 1 cái) |
| D06 | Doanh thu theo tháng 12 tháng gần nhất | A | `revenue` × `order_date:month` |
| D07 | Khách đăng ký mới theo tuần quý 4 | **B** | `signup_date` chỉ có grain month/quarter/year → lỗi; thêm `week` |
| D08 | Nam/nữ: giá trị đơn trung bình | A* | `revenue`, `orders` × `gender`, mô hình chia; lưu ý `orders` gồm cả đơn hủy/hoàn còn `revenue` thì không |
| D09 | Nhóm tuổi nào mua nhiều nhất (mốc 25/40/55) | A* | `orders` × `age_group` có sẵn mốc 18/25/35/45/55/65, khác mốc người hỏi |
| D10 | Tỷ lệ hoàn hàng theo danh mục | A* | `returned_items`, `items` × `category`, mô hình chia |
| D11 | Biên lợi nhuận gộp % theo danh mục | A* | `revenue`, `profit` × `category`, mô hình chia |
| D12 | % đơn có từ 2 món trở lên | **B** | `orders.num_of_item` đã nạp nhưng không là dimension |
| D13 | Doanh thu tháng 11 so tháng 10 (%) | A* | hai dòng theo tháng, mô hình tự tính % |
| D14 | Số đơn 2025 so 2024 theo quốc gia (%) | A* | `orders` × `country` × `order_date:year`, mô hình tự tính % từng nước |
| D15 | Đặt hàng giờ nào nhiều nhất | A | `order_date:hour_of_day` |
| D16 | Thứ mấy nhiều lượt truy cập nhất | A | `sessions` × `event_date:day_of_week` (8 s) |
| D17 | Giá trị đơn trung vị, p90 | **C** | không có trung vị/phân vị (và chưa có giá trị theo từng đơn) |
| D18 | Thời gian đặt → nhận trung vị, p95 | **C** | không có phân vị; `delivered_at` chưa khai báo |
| D19 | Top 3 danh mục mỗi quốc gia | A | `per_group: 3` (thêm 09/12) |
| D20 | 5 sản phẩm tồn nhiều nhất mỗi kho | A | `per_group: 5` |
| D21 | Cặp kho → quốc gia khách nhiều nhất | A | `rank: overall` (Memphis TN → China 8.300 món) |
| D22 | Phễu xem → giỏ → mua, rớt bao nhiêu % | A* | `sessions` × `event_type`, mô hình tự tính %; phiên có bước sau mà không có bước trước vẫn được đếm |
| D23 | Nguồn traffic nào có tỷ lệ session ra đơn cao nhất | A* | `sessions`, `purchase_events` × `visit_traffic_source`, mô hình chia; **29,5 s** (đếm phiên khác nhau trên bảng sự kiện) |
| D24 | % khách mua lần đầu quay lại trong 90 ngày | **C** | cohort / khách quay lại |
| D25 | Cohort đăng ký theo tháng, còn mua sau 1/3/6 tháng | **C** | cohort |
| D26 | Tháng 11 có ngày nào đơn tăng đột biến | A* | 30 dòng theo ngày, mô hình tự nhìn |
| D27 | 10 dòng hàng bị trả gần nhất, kèm sản phẩm, giá | A | `records order_items`, lọc Returned, sắp `returned_at` |
| D28 | Đơn Processing quá 3 ngày | A | `orders`, lọc Processing + `order_date` < 01/12 |
| D29 | Chi phí quảng cáo, ROAS theo kênh | D | đã có trong `not_available` |
| D30 | Sản phẩm bị đánh giá sao thấp nhất | D | không có đánh giá → thêm vào `not_available` |

## Đề xuất

**Loại B (sửa `model.yaml`, không đụng engine):**
- `signup_date`: thêm grain `week`.
- Dimension mới `items_per_order` (bucket trên `orders.num_of_item`, mốc 1/2/3/4).
- Tỷ lệ hay hỏi đang là A*, viết thành measure derived cùng entity: `return_rate = returned_items / items`,
  `gross_margin_percent = (revenue - cogs) / revenue * 100`, `purchases_per_session = purchase_events / sessions`.

**Loại C:** xem bảng tổng hợp ba dataset ở `docs/week06/progress.md` (mục dataset-discover trên ba dataset). **Loại D:** thêm "đánh giá, số
sao của sản phẩm" vào `not_available`.

## Sau khi lấp (10/12)

Người dùng duyệt loại B "tuần + số món/đơn"; 3 measure tỷ lệ chưa làm (mô hình vẫn tự chia, có ghi "tự tính").
`signup_date` thêm grain `week`; dimension mới `items_per_order` (category trên `orders.num_of_item`). Gọi lại:

| ID | Trước | Sau | Lời gọi |
|---|---|---|---|
| D07 | B (lỗi: không có `signup_date:week`) | A | `customers` × `signup_date:week` |
| D12 | B | A* | `orders` × `items_per_order`, mô hình cộng 3 nhóm 2/3/4 món (hoặc lọc `ne 1`) |

Tổng sau: A 13, A* 10, B 0, C 5, D 2. Loại D: thêm "đánh giá, số sao của sản phẩm" vào `not_available`.

## Trung vị / phân vị (10/12, issue #31)

Engine có `agg: percentile`; model khai `median_item_price` (giá bán trung vị một dòng hàng: 39,99 so với trung bình
59,74). D17 (giá trị **đơn** trung vị) và D18 (thời gian giao trung vị) vẫn C: cần gộp theo đơn trước rồi mới lấy
phân vị (hai tầng), hoặc cột tính từ hai cột ngày; để sau (#32).

## Measure tỷ lệ (11/12)

Người dùng duyệt 3 measure tỷ lệ đề xuất ở trên (derived cùng entity, không đụng engine). Reconcile thêm 3 câu SQL
tay: 20/20 khớp.

| ID | Trước | Sau | Lời gọi / kết quả |
|---|---|---|---|
| D10 | A* | A | `return_rate_percent` × `category` (mẫu số gồm mọi dòng hàng); toàn bộ 9,98 % |
| D11 | A* | A | `gross_margin_percent` × `category`; toàn bộ 51,95 % |
| D23 | A* | A | `purchases_per_100_sessions` × `visit_traffic_source`: Adwords, YouTube 26,8 … Facebook 26,3; ~20 s lần đầu |

`purchases_per_session` đổi thành trên 100 phiên vì làm tròn 2 chữ số thì 5 kênh chỉ còn 0,26/0,27, không so được.
Tổng sau: A 16, A* 7, B 0, C 5, D 2.
