# Từ điển dữ liệu BigQuery

Đã khảo sát schema, mẫu và kiểm chứng khóa/NULL trong phạm vi DE/FR/ES giao tháng 10/2026.
Xem [kết quả đầy đủ](verification-results.md); không suy rộng sang toàn bộ bảng ngoài phạm vi.

- Nguồn: `bigquery-public-data.google_ads_transparency_center`, vị trí US.
- Project chạy truy vấn: `bigquery-learning-513215`; xác thực bằng ADC.
- Script: [explore_schema.py](../../scripts/explore_schema.py).

## 1. Bảng `creative_stats`

Nguồn chính cho nhà quảng cáo, mẫu quảng cáo (creative) và thống kê theo vùng.

| Trường | Kiểu nguồn | Ý nghĩa / ánh xạ local |
|---|---|---|
| `advertiser_id` | STRING | Mã nhà quảng cáo → `advertisers.advertiser_id` |
| `advertiser_disclosed_name` | STRING | Tên công khai → `advertiser_name` |
| `advertiser_legal_name` | STRING | Tên pháp lý |
| `advertiser_location` | STRING | Vị trí nhà quảng cáo, khác vùng hiển thị |
| `advertiser_verification_status` | STRING | Trạng thái xác minh → `verification_status` |
| `creative_id` | STRING | Mã creative → `creatives.creative_id` |
| `creative_page_url` | STRING | URL trang creative |
| `ad_format_type` | STRING | Định dạng → `ad_format` |
| `topic` | STRING | Chủ đề |
| `is_funded_by_google_ad_grants` | BOOLEAN | Cờ tài trợ Google Ad Grants |
| `ad_funded_by` | STRING | Thông tin bên tài trợ |
| `region_stats` | RECORD, REPEATED | Mảng thống kê vùng → `creative_regions` |
| `audience_selection_approach_info` | RECORD | Thông tin chọn đối tượng, chưa lấy ở v1 |

Trường đơn có thể NULL theo schema; cần đo trên dữ liệu thực trước khi chốt khóa.

## 2. Mảng `region_stats`

Dùng `UNNEST` để tách phần tử mảng thành dòng. Các trường sau thuộc từng vùng:

| Trường | Kiểu nguồn → local | Ý nghĩa |
|---|---|---|
| `region_code` | STRING → TEXT | Mã vùng hiển thị |
| `first_shown`, `last_shown` | STRING → DATE | Ngày đầu/cuối được ghi nhận |
| `times_shown_start_date`, `times_shown_end_date` | STRING → DATE | Khoảng thống kê |
| `times_shown_availability_date` | STRING → DATE | Ngày sẵn có của thống kê |
| `times_shown_lower_bound`, `times_shown_upper_bound` | INTEGER → BIGINT | Cận dưới/trên lượt hiển thị |
| `surface_serving_stats` | RECORD | Thống kê surface, chưa lấy ở v1 |

Ý nghĩa chi tiết và định dạng các ngày còn cần đối chiếu mẫu thực tế.
`first_shown/last_shown` không nằm ở cấp creative trong nguồn.

Các cấu trúc hoãn ở v1:

- `region_stats.surface_serving_stats.surface_serving_stats`: mảng gồm `surface`, hai cận lượt hiển thị và ngày sẵn có.
- `audience_selection_approach_info`: gồm `demographic_info`, `geo_location`, `contextual_signals`, `customer_lists`, `topics_of_interest`.

## 3. Bảng `removed_creative_stats`

Gồm `creative_page_url`, `region_stats`, `audience_selection_approach_info` và mảng `disapproval`.
Mỗi phần tử `disapproval` có lý do gỡ, nhóm vi phạm, cờ tự động, mảng vị trí gỡ và loại quyết định.

Schema đã xem không có `creative_id/advertiser_id`, nên chưa nối trực tiếp vào mô hình local.
V1 tạm hoãn bảng này; dùng URL làm khóa cần kiểm tra tính duy nhất và ổn định trước.

## 4. Giới hạn và kiểm tra còn thiếu

- Không có chi tiêu, click, chuyển đổi, doanh thu hoặc lượt hiển thị chính xác theo ngày để tính CTR/CPC/CPM/ROAS.
- Hai cận là khoảng, không phải số chính xác; tránh cộng trùng EEA với từng nước.
- Sau `UNNEST`, dùng `COUNT(DISTINCT creative_id)` khi đếm creative.
- Kiểm tra ID thiếu/trùng, creative có nhiều advertiser, region lặp hoặc nhiều kỳ thống kê.
- Kiểm tra ngày lỗi, cận thiếu hoặc cận dưới lớn hơn cận trên.
- Khóa `(creative_id, region_code)` đã phù hợp trong snapshot kiểm chứng 43.509.957 dòng vùng; tiếp tục kiểm tra lại sau mỗi crawl.

## 5. Kết quả mẫu ngày 04/11/2026

Đọc 100 dòng bằng API xem trước, có 440 bản ghi vùng. Trong mẫu:

- Không thiếu ID, không trùng creative hoặc khóa creative–region.
- 440/440 ngày đầu/cuối đúng dạng `YYYY-MM-DD`, không có ngày đầu lớn hơn ngày cuối.
- 66/440 bản ghi thiếu cận dưới, 66/440 thiếu cận trên; không thấy cận dưới lớn hơn cận trên khi đủ hai cận.
- Có DE (29), FR (30), ES (41); đây là số bản ghi vùng trong mẫu.

Mẫu không ngẫu nhiên, chưa lọc vùng/thời gian; chưa đủ để xác nhận khóa toàn nguồn.
Chi tiết: [source-sample.json](source-sample.json). Chạy lại bằng hướng dẫn trong [README](../../README.md).
