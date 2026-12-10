# Lỗ hổng của chatbot political_ads (skill `dataset-discover`)

10/12/2026. Nguồn câu hỏi: **tự sinh**: agent `user-questions` viết 30 câu, chỉ đọc `profile.md` (không đọc model).
Dịch sang 20 lời gọi tool rồi gọi thật qua MCP (`data/datakit/discover/political_ads_calls.json`, không tốn token
mô hình). 10 câu không cần gọi vì đã rõ loại.

| Loại | Nghĩa | Số câu |
|---|---|---|
| A | Trả lời được, số trả lời thẳng câu hỏi | 10 |
| A* | Được, nhưng mô hình phải tự chia/trừ/gộp | 7 |
| B | Thiếu khai báo model | 2 |
| C | Thiếu khả năng engine | 5 |
| D | Dữ liệu không có | 6 |

## Từng câu

| ID | Câu hỏi | Loại | Lời gọi / lý do |
|---|---|---|---|
| D01 | Tổng chi tiêu ở Mỹ (USD) | A | `spend_usd` |
| D02 | Số nhà quảng cáo Ấn Độ | A | `advertisers`, lọc `advertiser_region = IN` |
| D03 | Brazil chi bao nhiêu BRL | A | `spend_brl` |
| D04 | Top 10 nhà quảng cáo chi nhiều nhất ở Mỹ 2026 | A | `spend_usd` × `advertiser`, lọc `spend_week` |
| D05 | 5 bang Mỹ chi nhiều nhất | A | `geo_spend_usd` × `geo_state` (giá trị dạng `US-CA`) |
| D06 | Khu vực chi nhiều nhất trong California | A | `geo_spend_usd` × `geo_area`, lọc `geo_state = US-CA` |
| D07 | Chi tiêu theo tuần ở Mỹ năm 2026 | A | `spend_usd` × `spend_week:week` |
| D08 | Số quảng cáo mới mỗi tháng từ 2018 | A | `ads` × `first_served_date:month`, 103 tháng → 2 trang (limit tối đa 100 khi nhóm thời gian; tool báo rõ cách lật trang) |
| D09 | Video/hình/chữ: loại nào nhiều hơn, lượt hiển thị khác nhau ra sao | A* | `ads` × `ad_type` trả lời vế 1; vế 2 cần gộp ~60 khoảng lượt hiển thị (chuỗi "1000-2000") theo từng loại |
| D10 | Có nhắm giới tính chạy lâu hơn không nhắm? | A* | `avg_days_running` × `gender_targeting`; trống = không nhắm (64%), còn lại nhiều tổ hợp, mô hình tự gộp |
| D11 | % quảng cáo có giới hạn độ tuổi | A* | `ads` × `age_targeting`, nhiều tổ hợp, mô hình tự gộp |
| D12 | Mỹ chiếm bao nhiêu % chi tiêu toàn cầu | D | mỗi nước một tiền tệ, không quy đổi (đã có trong `not_available`) |
| D13 | Tháng 11/2026 so tháng 10/2026 (%) | A* | hai dòng theo tháng, mô hình tự tính % |
| D14 | 2026 so 2022 ở Mỹ | A* | `spend_usd` × `spend_week:year`, mô hình tự tính |
| D15 | Quảng cáo thường bắt đầu chạy mấy giờ | **B** | `first_served_date` là timestamp nhưng chưa khai `hour_of_day` → lỗi |
| D16 | Thứ mấy nhiều quảng cáo mới nhất | **B** | thiếu `day_of_week` → lỗi |
| D17 | Số ngày chạy trung vị theo loại | **C** | không có trung vị (`avg_days_running` thì có) |
| D18 | Chi tiêu trung vị và p90 của nhà quảng cáo | **C** | phân vị trên tổng theo từng nhà quảng cáo |
| D19 | Top 3 nhà quảng cáo mỗi bang AZ/GA/PA | D | chi tiêu theo bang không có theo nhà quảng cáo (đã có trong `not_available`) |
| D20 | Mỗi nước: 3 nhà quảng cáo nhiều quảng cáo nhất | A | `ads` × `ad_region` × `advertiser`, `per_group: 3` |
| D21 | Cặp bang đăng ký → bang chi tiêu | D | không có bang đăng ký của nhà quảng cáo |
| D22 | % quảng cáo vượt 10 nghìn / 100 nghìn / 1 triệu lượt hiển thị | A* | `impressions` là chuỗi khoảng (~60 giá trị, 2 trang), mô hình tự cộng |
| D23 | Nhà quảng cáo bắt đầu 2020 còn chạy 2024 | **C** | cohort |
| D24 | Chi năm 2022 và quay lại chi 2026 | **C** | giao hai tập nhà quảng cáo theo kỳ |
| D25 | Tuần nào 2026 tăng đột biến so tuần trước | A* | 48 tuần, mô hình tự tính chênh |
| D26 | Nhà quảng cáo gần như không chi rồi chi mạnh tháng 11 | **C** | so một nhà quảng cáo giữa hai kỳ |
| D27 | 10 quảng cáo video mới nhất nhắm Georgia, kèm link | A | `records ads`, lọc `geo_targeting contains Georgia`. Link không nạp (trùng `ad_id`, đã quyết). Kết quả **36.000 ký tự** cho 10 dòng: danh sách vùng nhắm rất dài; "contains Georgia" cũng khớp quảng cáo nhắm cả 50 bang |
| D28 | Đảng Dân chủ hay Cộng hòa chi nhiều hơn | D | đã có trong `not_available` |
| D29 | Chi tiêu EUR ở châu Âu | D | đã có trong `not_available` |
| D30 | Chi tiêu theo kỳ bầu cử | D | đã có trong `not_available` |

## Đề xuất

**Loại B (sửa `model.yaml`):** `first_served_date` thêm `hour_of_day`, `day_of_week` (timestamp có giờ thật,
phân bố đều nhiều giờ; ghi "theo UTC" trong mô tả).

**Loại C:** xem bảng tổng hợp ba dataset ở `docs/week06/progress.md` (mục dataset-discover trên ba dataset).

**Khác:** `records` trả nguyên chuỗi dài (danh sách vùng nhắm hàng nghìn ký tự) → tốn token mô hình. Hướng chung:
cắt chuỗi dài trong `records` (vd. 200 ký tự + "…(N ký tự)").

## Sau khi lấp (10/12)

Người dùng duyệt loại B "giờ/thứ": `first_served_date` thêm `hour_of_day`, `day_of_week` (theo UTC). Gọi lại:

| ID | Trước | Sau | Lời gọi |
|---|---|---|---|
| D15 | B (lỗi) | A | `ads` × `first_served_date:hour_of_day` |
| D16 | B (lỗi) | A | `ads` × `first_served_date:day_of_week` |

Tổng sau: A 12, A* 7, B 0, C 5, D 6.

## Trung vị / phân vị (10/12, issue #31)

Engine có `agg: percentile`; model khai `median_days_running`. Reconcile SQL tay: khớp.

| ID | Trước | Sau | Kết quả |
|---|---|---|---|
| D17 | C | A | trung vị số ngày chạy: TEXT 14, IMAGE 9, VIDEO 7 (trung bình 40 / 14,5 / 11,8) |

D18 (chi tiêu trung vị *của nhà quảng cáo*) vẫn C: cần gộp theo nhà quảng cáo trước (hai tầng). Tổng sau: A 13, A* 7,
C 4, D 6.
