# Trạng thái dataset political_ads

Nguồn: `bigquery-public-data.google_political_ads`. Bắt đầu 04/12/2026 (dataset thứ hai; chạy bằng skill
`/dataset-onboard` để thử workflow; người dùng chọn thay cho `chicago_crime` vì gần chủ đề quảng cáo).

| Bước | Trạng thái | Ngày | Ghi chú |
|---|---|---|---|
| 1. Khảo sát nguồn | ✅ | 04/12 | `profile.md`: 6 bảng có dữ liệu (+3 bảng rỗng/1 dòng), 6 quan hệ ứng viên, 2 vòng |
| 2. model.yaml (duyệt) | ✅ | 04/12 | 4 entity, 29 measure (12 tiền tệ × 2 bảng), 16 dimension; lõi thêm khóa nhiều cột |
| 3. Ước chi phí | ✅ | 04/12 | 0 byte tính tiền (không bảng nào có `where`) |
| 4. Tải và nạp | ✅ | 04/12 | snapshot `20261204T063019Z` (tải 30 phút, 0 byte); nạp 305 s; 2 triệu dòng; mồ côi 0 |
| 5. Kiểm dữ liệu | ✅ | 04/12 | xem "Đặc điểm dữ liệu"; sửa measure khoảng chi USD (chỉ quảng cáo ở Mỹ) |
| 6. Đối chiếu (reconcile) | ✅ | 04/12 | 10/10 khớp; chi USD theo định dạng 37 s (gần timeout 45 s) |
| 7. LibreChat | ✅ | 04/12 | service `political-ads-mcp`, cổng máy 8002, MCP server `political_ads` |
| 8. Đánh giá main/holdout | … | 04/12 | lần 1: main 13/15, holdout 5/6; chờ người dùng quyết cách sửa (xem Việc còn mở) |

## Quyết định đã duyệt

- Bảng: `creative_stats` (quảng cáo), `advertiser_stats` (nhà quảng cáo), `advertiser_weekly_spend` (chi tiêu theo
  tuần), `geo_spend` (tổng chi theo nước/vùng). Bỏ `advertiser_declared_stats` (541 dòng, cột bị lệch: cột `region`
  chứa tên, `advertiser_declared_name` chứa "US-CA"/"NZ") → hết hai vòng. Bỏ `advertiser_geo_spend` (1,8% dòng
  không có bang, khóa (nhà quảng cáo, bang) không dùng được). Bảng rỗng `campaign_targeting`,
  `top_keywords_history` và `last_updated` không lấy.
- `geo_spend` dùng khóa (country, country_subdivision_secondary) (bang có thể trống, vùng chi tiết thì không).
- Khóa nhiều cột: thêm vào lõi datakit một cách tổng quát (`advertiser_weekly_spend` có khóa
  (advertiser_id, week_start_date)).
- Tiền: `spend_usd` chỉ cho Mỹ; mỗi tiền tệ có dữ liệu là một measure riêng, mô tả nước tương ứng; không cộng các
  tiền tệ với nhau.
- Chi tiêu và lượt hiển thị của từng quảng cáo chỉ là khoảng: measure tổng cận dưới / cận trên
  (`spend_range_min_usd`, `spend_range_max_usd`), lượt hiển thị là dimension dạng khoảng. Chi tiêu chính xác lấy từ
  bảng theo tuần.

## Đặc điểm dữ liệu

- Dữ liệu cập nhật hằng ngày (số dòng đổi giữa hai lần profile cùng ngày) → đối chiếu luôn dùng snapshot.
- Mỗi nước một tiền tệ: nhà quảng cáo Mỹ chỉ có `spend_usd`, Ấn Độ chỉ INR, Brazil chỉ BRL, Úc chỉ AUD (kiểm theo
  `advertisers.regions`).
- Khoảng chi USD của quảng cáo ngoài Mỹ luôn là 0–100 (vd. 404.643/404.643 quảng cáo Ấn Độ) → giá trị giữ chỗ; measure
  `ad_spend_min_usd`/`ad_spend_max_usd` chỉ tính quảng cáo `regions` ∈ {US, "GB, US"}.
- Tuần chi tiêu bắt đầu Chủ nhật, 27/05/2018 – 29/11/2026. Không có ngày ở tương lai.
- `geo_spend`: ở Mỹ vùng chi tiết là khu bầu cử quốc hội; dòng "United States" (bang trống) là chi tiêu nhắm cả nước.
  Tổng USD theo vùng = 99,9% tổng theo tuần (3,467 / 3,471 tỷ USD).
- 22.686 tên cho 23.349 nhà quảng cáo (trùng tên); mọi nhà quảng cáo đều có quảng cáo.
- 64% quảng cáo không nhắm giới tính, 56% không nhắm tuổi (trống = không nhắm).

## Việc còn mở

- Chỗ skill/công cụ phải sửa khi chạy trên dataset này:
  - profile không tìm thấy quan hệ khi bảng cha không đặt tên theo cột (`advertiser_id` → `advertiser_stats`) →
    thêm luật "cột trùng tên khóa của bảng khác".
  - bảng không có cột nào duy nhất (`advertiser_weekly_spend`) → profile gợi ý khóa hai cột; lõi chưa hỗ trợ khóa
    nhiều cột → thêm.
  - profile không phát hiện được cột bị lệch nhãn (`advertiser_declared_stats`) → nhận ra bằng mắt.
  - giá trị giữ chỗ (khoảng 0–100 USD cho quảng cáo ngoài Mỹ) chỉ lộ ra khi kiểm sau nạp → bước 5 cần thêm mục
    "measure có ý nghĩa với mọi nhóm không".
  - snapshot không in tiến độ khi tải bảng lớn (1,64 triệu dòng, 30 phút chạy mù).
  - hướng dẫn chung cho mô hình còn ví dụ của thelook (`order_date:month`) → đã sửa; test chặn tên riêng giờ quét mọi
    dataset và cả tên measure/dimension.
- Câu nặng: chi USD theo định dạng quảng cáo (bảng tuần → nhà quảng cáo → mọi quảng cáo) 37 s. Cách tối ưu chung:
  DISTINCT phía "nhiều" theo (khóa ngoại, cột nhóm) trước khi join. Chưa làm (chưa vượt timeout).
- Eval lần 1 (04/12, deepseek-flash): main 13/15, holdout 5/6. Ba câu trượt (M01, M11, H02) cùng một kiểu: mô hình
  thêm bộ lọc nước quảng cáo chạy (`ad_region`) vào measure chi tiêu theo tiền tệ, vốn đã chỉ gồm một nước. Số trả
  lời vẫn đúng (M01 = tổng thật 3.471.094.000 USD) nhưng câu đi qua fan-out bảng tuần → mọi quảng cáo (H02 36 s), và
  nghĩa thật là "chi tiêu của nhà quảng cáo có ít nhất một quảng cáo ở nước đó". Lọc chi tiêu theo chiều của quảng cáo
  (vd. định dạng VIDEO) cũng cho nghĩa đó, mô hình có thể đọc nhầm thành "chi cho quảng cáo video".
- Bộ chấm báo nhầm "số không có trong kết quả tool": nhãn khoảng ("0-1000") và số viết tắt "3,471 tỷ".
