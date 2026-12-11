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
| 8. Đánh giá main/holdout | ✅ | 09/12 | lần 3: main 17/17, holdout 6/6 (sau khi thêm scope; xem cuối file) |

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
- Eval lần 4 (10/12, sau giờ/thứ và xếp hạng 2 chiều): main 17/17, holdout 6/6, TB 11,1 / 8,7 s/câu. Số không thấy
  trong kết quả tool: M05 (làm tròn triệu), M09 (56.364 = 49.463 + 6.901, có ghi tự cộng), đúng. M17: mô hình lọc
  `ad_region = "Brazil"` (giá trị đúng là `BR`) rồi tự gọi lại không lọc, vẫn đúng số.
- 10/12 `/dataset-discover` (30 câu tự sinh, gọi thật): A 10, A* 7, B 2, C 5, D 6. Chi tiết `discovery.md`.
- 10/12 trung vị/phân vị (#31): `median_days_running`; reconcile khớp; discover D17 → A.

## Phát hiện của agent data-auditor + eval-analyst (04/12, chạy mù, chưa sửa trừ khi ghi "đã sửa")

Đã tự kiểm lại bằng SQL: (1), (2), (5), (B1). Các mục khác lấy từ báo cáo agent, cần kiểm trước khi sửa.

1. Khoảng chi USD ngoài Mỹ = 0–100 cho 664.140/664.140 quảng cáo → đã xử lý từ trước (measure chỉ tính Mỹ).
2. Khoảng cao nhất "≥ 3 triệu USD" ghi `spend_range_max_usd = 0` (22 quảng cáo; 37 quảng cáo 0–0) →
   `ad_spend_max_usd` không phải cận trên thật (TRUMP NATIONAL COMMITTEE JFC: cận dưới 24,5 tr > cận trên 22,1 tr).
   Cần quyết: coi max = 0 khi min > 0 là "không có cận trên" (sửa mô tả, hoặc `where`/xử lý lúc nạp).
3. Nguồn chỉ giữ quảng cáo kết thúc trong 7 năm gần nhất (min `last_served` = 2019-12-04) → số 2018–2019 thiếu
   (weekly 2018: 50 nhà quảng cáo, 0,54 tr USD). Mô tả đang nói "từ 2018" → cần ghi rõ.
4. `geo_state` trống không chỉ là "nhắm cả nước": Telangana (6,1% INR), 5 vùng của Chile (8,8% CLP) không có mã;
   lãnh thổ Mỹ có mã không có tiền tố `US-`.
5. **Lỗi engine** grain `week` dùng `date_trunc('week')` (tuần bắt đầu thứ Hai) → tuần bắt đầu Chủ nhật bị gắn nhãn
   lùi 6 ngày (29/11/2026 hiện 23/11). Eval M13 chấm ĐẠT nhưng trả lời sai ngày. Cần sửa tổng quát (khai báo ngày
   đầu tuần, hoặc cột đã là ngày đầu tuần thì giữ nguyên) theo skill `datakit-extend`.
6. Chi tiêu theo tuần làm tròn theo bậc (USD 100, INR 250, ZAR 15.000…) → bỏ chữ "chính xác" trong mô tả.
7. 506 tên nhà quảng cáo chỉ khác hoa/thường (WinSenate/WINSENATE 63,8 tr USD) → nhóm theo tên bị tách.
8. Nhắm tuổi/giới: trống ở 87–97% quảng cáo IMAGE/TEXT (nhiều khả năng là không có thông tin); giá trị là danh sách
   ("Male, Female") → lọc "Female" bỏ sót.
9. ZAR: tổng theo vùng thấp hơn tổng theo tuần 18,8% (các tiền tệ khác ±2%).
10. `geo_area`: một khu bầu cử nhiều dòng theo từng lần vẽ lại ranh giới; 18 dòng tên dạng dài.
11. `num_of_days` là số ngày có hiển thị, không phải khoảng đầu–cuối.
12. Eval:
    - (B1) **Lỗi engine, đã sửa**: query trộn ≥ 3 entity gốc lỗi `UNION types text and bigint` (M01, M06 gặp) → NULL
      giữ chỗ mang kiểu của measure, thêm unit test; reconcile mọi dataset chạy lại.
    - (B2/B3) Lọc/nhóm chi tiêu theo chiều của quảng cáo đi qua một-nhiều: chậm (21–45+ s) và đổi nghĩa thành "nhà
      quảng cáo có ít nhất một quảng cáo thỏa" mà không ghi chú (vd. `spend_usd` + VIDEO = 98,6% tổng). Đề xuất: ghi
      chú rõ nghĩa này trong tool + semi-join (EXISTS) cho nhanh.
    - (E) M02: mô hình đọc `_n_groups` (22.686, gồm nhóm 0 USD) thành số nhà quảng cáo ở Mỹ.
    - (D) Bộ chấm: số trong chuỗi ("450000-500000") và "3,106 tỷ" bị báo nhầm; file kết quả không lưu output tool →
      **đã sửa** (lưu output, cắt ở 4.000 ký tự).

Cập nhật 11/12 (kiểm lại bằng SQL rồi sửa mô tả trong `model.yaml`, không đổi định nghĩa measure):
- (2), (3), (6) đã có trong mô tả từ trước. (5), (12-B1), (12-D) đã sửa.
- (11) đúng: 43% quảng cáo có `num_of_days` < khoảng đầu–cuối, 12% lớn hơn đúng 1 ngày (lệch múi giờ) → mô tả
  `avg_days_running`, `median_days_running` ghi "số ngày CÓ hiển thị".
- (8) đúng: giới "Female" 49 nghìn, "Male, Female, Unknown gender" 479 nghìn; trống 95–97% IMAGE/TEXT, 34% VIDEO
  (tuổi 87–92% / 26%) → mô tả hướng dẫn lọc `contains`, trống = không có thông tin. `contains female` = 552.469.
- (4) đúng: 15 dòng `geo_spend` không có mã bang/tỉnh nhưng có tên vùng (Chile, Jervis Bay) → mô tả `geo_state`.
- (7) đúng nhưng mỗi tên là một `advertiser_id` riêng (WinSenate / WINSENATE là 2 tài khoản) → KHÔNG gộp lúc nạp;
  mô tả `advertiser` hướng dẫn lọc `contains` để gồm mọi tài khoản (WinSenate: 63,8 triệu USD).
- (9) đúng: ZAR theo vùng 10,3 triệu, theo tuần 12,7 triệu → mô tả `geo_spend_zar` chỉ dùng `spend_zar` cho tổng.
- Còn mở: (10) `geo_area` nhiều dòng theo lần vẽ lại khu bầu cử (mô tả đã có ví dụ "2022 redistricting"),
  (12-B2/B3) lọc qua một-nhiều chậm và đổi nghĩa, (12-E) mô hình đọc `_n_groups`.

## Phát hiện của agent model-reviewer (04/12, soát bản model có cài 2 lỗi)

- Bắt được cả 2 lỗi cài sẵn. Phát hiện thật: profile.md/json còn tên người ở cột tên nhà quảng cáo (vi phạm
  `privacy.md`) → **đã che tay** 7 cột tên ở mọi bảng. Bản commit d10ded9 vẫn còn tên trong lịch sử; đã push lên
  GitHub ngày 09/12 (nhánh `feat/week06-datakit`). Người dùng chọn để nguyên, không viết lại lịch sử: tên nhà
  quảng cáo là dữ liệu công khai của Google.
- Gợi ý chưa làm: từ đồng nghĩa "chi tiêu/ngân sách" chỉ trỏ `spend_usd` (câu "chi tiêu ở Brazil" có thể chọn USD);
  "chiến dịch/ứng viên" là từ đồng nghĩa của `advertiser` nhưng mâu thuẫn `not_available`; `default_time` =
  `spend_week` nhưng bảng nặng (`ads`) không nối tới được nên gợi ý chia khi quá giờ không dùng được; thiếu measure
  số nhà quảng cáo có chi tiêu trong kỳ.
- Báo sai: cho rằng "GB, US" không có trong dữ liệu (có, 1 quảng cáo).

## Eval lần 2 (04/12, sau khi sửa: grain tuần `week_start`, ghi chú lọc/nhóm qua một-nhiều, NULL có kiểu, mô tả model; bộ chấm thêm `answer_sql`)

| Bộ | Lần 1 | Lần 2 | Ghi chú |
|---|---|---|---|
| main | 13/15 | 13/15 | M13 giờ trả lời đúng (tuần cuối 29/11/2026, đầu 27/05/2018); trượt M01, M03 |
| holdout | 5/6 | 4/6 | trượt H01, H06 (H02 lần này đạt) |

- Bộ chấm mới: 16 câu có `answer_sql` → **mọi câu trả lời đều đúng số/ngày** (answer_missing rỗng ở cả 21 câu). Lần 1 chưa có
  `answer_sql` nên M13 (sai ngày) bị chấm đạt; điểm hai lần không so trực tiếp được về phần nội dung.
- 4 câu trượt cùng một kiểu như lần 1: mô hình thêm bộ lọc `ad_region` = nước của tiền tệ vào measure chi tiêu. Tool đã
  ghi chú rõ nghĩa ("tính TOÀN BỘ mỗi … có ít nhất một quảng cáo thỏa điều kiện"), mô hình vẫn lọc; số ra đúng vì mỗi
  tiền tệ gắn đúng một nước. Bộ chấm đánh trượt vì bộ lọc thừa đổi nghĩa. Chưa quyết: chấp nhận lọc này trong `expect`
  (đúng ở dataset này) hay sửa tool (vd. cảnh báo mạnh hơn/gợi ý bỏ bộ lọc khi nó không làm đổi kết quả).
- Câu holdout H01, H06 đã xem để phân tích → nếu dùng để sửa thì chuyển sang main, viết câu holdout mới.
- Câu ghi chú đọc hơi nặng ("một chi tiêu một tuần của một nhà quảng cáo") vì ghép từ `description` của entity.

## Scope của measure tiền tệ (09/12, skill `datakit-extend`)

- Vấn đề (eval lần 1–2, 4 câu trượt): người dùng nói "ở Mỹ/Brazil" → mô hình lọc `ad_region` vào measure chi tiêu theo
  tiền tệ. Thừa (mỗi tiền tệ đã gắn một nước), chậm (đi qua 1,6 triệu quảng cáo; M01 47 s) và đổi nghĩa thành "nhà
  quảng cáo có ít nhất một quảng cáo ở nước đó".
- Sửa tổng quát trong lõi: measure khai báo `scope: {<chiều>: <giá trị>}`; compiler bỏ bộ lọc eq/in trùng scope cho
  measure đó (measure khác cùng câu vẫn lọc) và ghi chú; `describe`/`query` nói rõ "[chỉ gồm …; không cần lọc thêm]";
  bộ chấm không coi bộ lọc trùng scope là thừa; `reconcile` tự kiểm mỗi khai báo (không lọc = có lọc trên dữ liệu thật).
- Kiểm khai báo (36 phép): 31 khớp; **3 lệch bắt được khai báo sai** — nhà quảng cáo duy nhất có nước "GB, US" chi cả
  USD (30.800) lẫn GBP (50) → bỏ `advertiser_region` khỏi scope của `spend_usd`, bỏ hẳn scope của `spend_gbp`.
  `spend_usd`/`ad_region = US` quá giờ 120 s lúc máy bận → chạy riêng (giới hạn 600 s): khớp, 10,8 s.
- Kết quả: `spend_usd` lọc US qua MCP 21,6 s → 0,1 s. Reconcile thêm 1 câu SQL tay (BRL theo tháng có lọc BR + số
  quảng cáo ở BR vẫn lọc): khớp.
- Reconcile 09/12: 10/11 câu SQL tay khớp; câu "chi USD theo định dạng" quá giờ 120 s (trước đây 37 s; câu nặng đã
  biết, chưa tối ưu — xem "Câu nặng" ở trên).
- Holdout: H01, H06 (đã xem khi phân tích lần 2) chuyển sang main thành M16, M17; viết mới H07 (chi ARS 2023), H08
  (định dạng phổ biến ở Úc) trước lần chạy 3.
- Eval lần 3 (09/12, deepseek-flash): main 17/17, holdout 6/6 (H07, H08 mới đều đạt). Chấm lại lần 2 bằng bộ chấm mới
  cũng được 15/15, 6/6 → điểm tăng chủ yếu do bộ chấm. Cải thiện thật: thời gian TB main 19,6 → 11,2 s, holdout
  13,2 → 10,0 s; câu mô hình lọc nước vào measure chi tiêu 8 → 2. M06 "245,9 crore" là tự quy đổi INR, đúng.
- Agent `mcp-tester` (09/12, sau scope): 33 case, không số nào sai; 3 lỗi đã sửa + test (lọc trùng scope khi nhóm theo
  cùng chiều; ghi chú scope nhiều measure; giá trị lọc boolean). Để sau: `ne`/`not_in` trên chiều scope chậm (21 s);
  lọc không khớp gì không gợi ý; tiền dạng float. Reconcile sau sửa: 12/12 (câu nặng chạy được dưới 60 s khi máy rảnh).
