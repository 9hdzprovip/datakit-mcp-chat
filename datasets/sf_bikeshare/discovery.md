# Lỗ hổng của chatbot sf_bikeshare (skill `dataset-discover`)

09/12/2026. Nguồn câu hỏi: **tự sinh** — agent `user-questions` viết 30 câu chỉ từ `profile.md` (không đọc model).
Dịch sang lời gọi tool rồi gọi thật qua MCP (`data/datakit/discover/sf_bikeshare_calls.json`, 22 lời gọi, mỗi lời
gọi ≤ 0,8 s, không tốn token mô hình).

| Loại | Nghĩa | Số câu |
|---|---|---|
| A | Trả lời được, số trả lời thẳng câu hỏi | 13 |
| A* | Được, nhưng mô hình phải tự cộng/chia hoặc gọi 2 lần | 6 |
| B | Thiếu khai báo model | 0 |
| C | Thiếu khả năng engine (D20 thiếu cả dữ liệu) | 8 |
| D | Dữ liệu không có / ngoài phạm vi đã duyệt | 3 |

## Từng câu

| ID | Câu hỏi | Loại | Lời gọi / lý do |
|---|---|---|---|
| D01 | Tổng số chuyến năm 2017 | A | `trips`, lọc 2017 |
| D02 | Bao nhiêu trạm, tổng sức chứa | A | `stations`, `docks` |
| D03 | Số trạm mỗi khu vực | A | `stations` × `region` |
| D04 | Top 10 trạm xuất phát | A | `trips` × `start_station`; một trạm có thể tách 2 tên (đã ghi trong mô tả) |
| D05 | 10 trạm ít người trả xe nhất | A | `trips` × `end_station`, sort asc |
| D06 | Số chuyến theo tháng 2013–2018 | A | `trip_start:month`, 50 dòng |
| D07 | Thời gian trung bình qua các năm | A | `avg_trip_minutes` × `trip_start:year` |
| D08 | Subscriber vs Customer ai đi lâu hơn | A* | nhóm theo cả `user_type` và `user_type_2013_2016` rồi ghép (hai thời kỳ hai cột) |
| D09 | Nam và nữ: số chuyến, thời gian | A | `trips`, `avg_trip_minutes` × `gender` |
| D10 | % chuyến của khách vãng lai | A* | cộng Customer ở hai chiều loại người dùng |
| D11 | % chuyến quá 30 phút | A* | `trip_duration`: cộng 3 nhóm ≥ 1800 s |
| D12 | Tỷ lệ Bike Share for All | A | `bike_share_for_all` (chỉ từ 2018) |
| D13 | Tháng 3/2018 so với tháng 2/2018 tăng bao nhiêu % | A* | hai dòng theo tháng, mô hình tự tính % |
| D14 | Quý 1/2018 so với quý 1/2017 | A | tool cho thấy quý 1/2017 không có dữ liệu → trả lời "không so được" |
| D15 | Giờ cao điểm | A | `trip_start:hour_of_day` (thêm 09/12) |
| D16 | Cuối tuần vs ngày thường, mỗi ngày chênh bao nhiêu | A* | có tổng theo thứ; "mỗi ngày" phải chia cho số ngày — mô hình không biết có bao nhiêu thứ Bảy |
| D17 | Khách vãng lai hay đi thứ mấy, giờ nào | A* | 2 lời gọi; nhóm cùng lúc thứ × giờ báo lỗi "một chiều chỉ nhóm một lần" |
| D18 | Trung vị thời gian một chuyến | **C** | không có measure trung vị |
| D19 | 90% chuyến kết thúc trong bao nhiêu phút | **C** | không có phân vị (bucket chỉ cho khoảng thô) |
| D20 | Top 3 trạm đông nhất mỗi khu vực | **C** + D | chuyến không nối với khu vực (D); "top N trong mỗi nhóm" không có (C) |
| D21 | Tuyến (trạm đầu → trạm cuối) phổ biến nhất | **C** | gọi được nhưng **sai ý**: nhóm 2 chiều thì sắp theo chiều đầu trước → ra tuyến của "10th Ave…" (83 chuyến), không phải tuyến đông nhất |
| D22 | Từ Caltrain người ta hay đi đâu | A | lọc `start_station`, nhóm `end_station` |
| D23 | % chuyến trả xe tại chính trạm mượn | **C** | cần điều kiện so hai cột (trạm đầu = trạm cuối) |
| D24 | Trạm "bị hút cạn xe" (ra nhiều hơn vào) | **C** | hiệu giữa hai chiều theo cùng trạm; 2 lời gọi × 379 trạm, phân trang |
| D25 | Khách vãng lai chuyển sang thành viên | D | không có mã khách hàng |
| D26 | Xe đưa vào năm 2017 chạy bao nhiêu chuyến mỗi tháng sau đó | **C** | cohort; số hiệu xe lại bị cấp lại giữa hai thời kỳ |
| D27 | Ngày nào tăng/giảm đột biến | **C** | có số theo ngày (~1.400 ngày, phân trang) nhưng không có "so với bình thường" |
| D28 | Trạm nào đang hết xe / đầy chỗ | D | bảng trạng thái tức thời đã quyết định không nạp |
| D29 | 10 chuyến lâu nhất, từ đâu tới đâu | A | `records`, `sort_by: duration_sec` |
| D30 | Doanh thu, ảnh hưởng thời tiết | D | không có trong dữ liệu |

## Khả năng engine còn thiếu (loại C) — chờ người dùng duyệt

| # | Khả năng (chung) | Câu cần | Dataset khác dùng được | Cú pháp đề xuất | Công |
|---|---|---|---|---|---|
| 1 | **Xếp hạng khi nhóm 2 chiều**: top N theo cặp (toàn bộ) và top N trong mỗi nhóm của chiều đầu | D21, D20 | thelook: top 3 sản phẩm mỗi danh mục; political_ads: nhà quảng cáo chi nhiều nhất mỗi nước | `query(..., rank: "overall" \| "within_first", limit)`; `within_first` + `per_group: 3` | ~2 giờ |
| 2 | **Trung vị / phân vị** | D18, D19 | thelook: giá trị đơn trung vị; political_ads: số ngày chạy trung vị | measure `agg: percentile, p: 0.5` (khai trong model) | ~2 giờ |
| 3 | So sánh hai cột cùng bảng (chuyến khứ hồi) | D23 | ít | chiều boolean tính từ điều kiện hai cột | ~2 giờ |
| 4 | Trung bình mỗi ngày / mỗi kỳ | D16 | mọi dataset có thời gian | measure "số ngày có dữ liệu" (count_distinct theo ngày) để chia | ~1 giờ |
| 5 | Hiệu giữa hai chiều, cohort, bất thường | D24, D26, D27 | ít, mỗi cái một kiểu | để sau | — |

Đề xuất làm 1 và 2: nhiều câu cần nhất, cả 3 dataset đều dùng được, và #1 sửa một câu đang trả lời **sai ý**
(nguy hiểm hơn câu trả lời "không có"). 3–5 ghi "hướng phát triển".

Loại B: không có. Loại D: đã có trong `not_available` (doanh thu, khu vực của chuyến, xe/chỗ trống lúc này) trừ "mã
khách hàng / khách chuyển gói" → thêm.

## Sau khi lấp (09/12)

Người dùng duyệt khả năng #1 (xếp hạng khi nhóm 2 chiều); #2–#5 để sau. Làm bằng skill `datakit-extend`:
`query(..., rank: "auto" | "overall", per_group: N)`. Mặc định `auto` giữ cách sắp cũ (câu trả lời cũ không đổi); khi
nhóm 2 chiều ở `auto` mà còn trang sau, tool ghi chú "trang này KHÔNG phải top các cặp; dùng rank='overall' hoặc
per_group=N". Loại D: thêm "mã khách hàng/người đi" vào `not_available`.

| ID | Trước | Sau | Kết quả |
|---|---|---|---|
| D21 | C (trả sai ý: "10th Ave at E 15th St → Frank H Ogawa Plaza", 83 chuyến) | A | `rank: overall`: "Harry Bridges Plaza (Ferry Building) → Embarcadero at Sansome", 9.150 chuyến; gọi `auto` thì có ghi chú chỉ cách |
| D20 | C + D | D | "top N mỗi nhóm" đã có (`per_group`), nhưng chuyến vẫn không nối với khu vực |
| D25 | D | D | đã ghi vào `not_available` |

Tổng sau: A 14, A* 6, C 6 (D18, D19 trung vị/phân vị; D23 hai cột; D24, D26, D27 để sau), D 4 (thêm D20).

## Trung vị / phân vị (10/12, issue #31)

Người dùng duyệt khả năng #2. Engine có `agg: percentile` (`percentile_cont`); model khai `median_trip_minutes`,
`p90_trip_minutes` (derived từ phân vị theo giây / 60). Reconcile SQL tay: khớp.

| ID | Trước | Sau | Kết quả |
|---|---|---|---|
| D18 | C | A | trung vị 9,05 phút (trung bình 16,8 phút, bị chuyến dài kéo lên) |
| D19 | C | A | p90 = 21,43 phút |

Tổng sau: A 16, A* 6, C 4, D 4.
