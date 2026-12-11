# Trạng thái dataset sf_bikeshare

Nguồn: bigquery-public-data.san_francisco_bikeshare. Bắt đầu 2026-12-09.

| Bước | Trạng thái | Ngày | Ghi chú |
|---|---|---|---|
| 1. Khảo sát nguồn | ✅ | 09/12 | `profile.md`: 4 bảng, 1 quan hệ ứng viên (stations → regions), 0 vòng; mã trạm của chuyến bị dùng lại giữa hai thời kỳ (kiểm bằng tabledata.list) |
| 2. model.yaml (duyệt) | ✅ | 09/12 | 3 entity, 8 measure, 11 dimension; model-reviewer soát, đã sửa (mô tả loại người dùng, `current_station`, synonyms) |
| 3. Ước chi phí | ✅ | 09/12 | 0 byte tính tiền (không bảng nào có `where`; trips nếu query sẽ quét 0,218 GB) |
| 4. Tải và nạp | ✅ | 09/12 | snapshot `20261209T071805Z` (0 byte); nạp 105 s; 1.947.417 + 472 + 6 dòng = manifest; mồ côi 0; quyền `ads_reader` |
| 5. Kiểm dữ liệu | ✅ | 09/12 | agent data-auditor; tự chạy lại 5 phát hiện chính; chỉ sửa mô tả model, không đổi định nghĩa |
| 6. Đối chiếu (reconcile) | ✅ | 09/12 | 12/12 khớp (agent reconcile-writer, tự chạy lại); model không có fan-out, measure có where, khóa nhiều cột nên không phủ được các kiểu đó |
| 7. LibreChat | ✅ | 09/12 | service `sf-bikeshare-mcp`, cổng máy 8003, MCP server `sf_bikeshare`; log có 4 tool; smoke query theo năm 1,0 s |
| 8. Đánh giá main/holdout | ✅ | 09/12 | lần 1 (deepseek-flash): main 16/16, holdout 6/6; 4 số "không thấy trong tool" đều là phép cộng đúng |

## Quyết định đã duyệt

Duyệt 09/12 (đều là phương án đề xuất):
- Bảng: `bikeshare_trips` (chuyến), `bikeshare_station_info` (trạm hiện nay) + `bikeshare_regions` (khu vực), quan hệ
  stations → regions. Bỏ `bikeshare_station_status` (ảnh chụp tức thời, đổi từng phút). Trạm/khu vực là mạng lưới
  ngày chụp 09/12/2026, ghi rõ trong mô tả.
- KHÔNG nối chuyến đi với trạm: mã trạm bị dùng lại giữa 2013–2016 và 2017+ (mã 55 năm 2015 = "Temporary Transbay
  Terminal", mã 25 năm 2017 = "Howard St at 2nd St"). Chuyến dùng tên trạm (`start_station`, `end_station`).
- Loại người dùng: hai chiều riêng `user_type` (2017+, `subscriber_type`) và `user_type_2013_2016`
  (`c_subscription_type`); mô tả dặn câu hỏi toàn kỳ nhóm theo cả hai. Ghép một chiều (engine coalesce) để sau nếu
  eval cho thấy mô hình hay sai.
- Thời lượng: không lọc chuyến dài, ghi chú trong mô tả; lọc được bằng bucket `trip_duration`.
- Nạp `member_gender` và `bike_share_for_all_trip`: dữ liệu công khai, không định danh một mình, cần cho câu hỏi theo
  giới tính/chương trình vé giảm giá. Không nạp năm sinh, mã bưu chính, tọa độ.
- Không nạp `end_date`, `start/end_station_id`, cột trống 100% của station_info.

## Đặc điểm dữ liệu

- Trước khi nạp (tabledata.list): `subscriber_type` = 'nan' cho chuyến 2013–2016 (→ `null_strings`), loại người dùng
  thời kỳ đó ở `c_subscription_type`. Giới tính, Bike Share for All chỉ có từ 2017. Profile lấy mẫu theo khối nên
  phân bố trong profile không đại diện (vd. `end_station_name` chỉ 95 giá trị trên mẫu).
- Sau khi nạp: hai đoạn 29/08/2013–31/08/2016 (loại người dùng ở `c_subscription_type`) và 28/06/2017–30/04/2018
  (`subscriber_type`, giới tính); KHÔNG có chuyến 01/09/2016–27/06/2017. Bike Share for All chỉ ghi từ 01/01/2018.
  9/472 trạm không có khu vực. Chuyến dài nhất 17.270.400 s (200 ngày, năm 2014); từ 2016 max < 86.400 s.
- Kiểm sau nạp (agent data-auditor, tự chạy lại các mục 1–5):
  1. Tên trạm đổi kiểu viết giữa hai đoạn: 379 tên, 80 chỉ ở 2013–2016, 295 chỉ từ 2017, 4 dùng chung. Vd.
     "Steuart at Market" 38.531 / "Steuart St at Market St" 16.241; "San Francisco Caltrain (Townsend at 4th)"
     72.683 / "... (Townsend St at 4th St)" 22.275; "San Francisco Caltrain 2 (330 Townsend)" 56.100 / "San
     Francisco Caltrain Station 2  (Townsend St at 4th St)" 20.074 (hai dấu cách). Trong đoạn 1 cũng có đổi tên
     ("Kearney" → "Kearny" từ 03/2014, "Mezes Park" → "Mezes"). Xếp hạng trạm toàn kỳ bị chia theo tên → mô tả dặn
     tra values + lọc in mọi biến thể. Bảng ánh xạ tên chuẩn: để sau nếu eval cho thấy cần.
  2. Chuyến ≥ 24 giờ chỉ ở 2013–2015 (61/137/98 chuyến; 7–12% tổng giây mỗi năm), từ 2016 nguồn không có. TB phút
     mọi chuyến / bỏ chuyến ≥ 1 ngày: 2013 22,0/19,9; 2014 18,9/16,6; 2015 15,7/14,5; 2016 13,8; 2017 18,3;
     2018 14,6. Ghi trong mô tả measure (giữ định nghĩa "không lọc" đã duyệt).
  3. Số hiệu xe: đoạn 1 có 700 số, đoạn 2 có 3.950, 698 trùng → `bikes` toàn kỳ 3.952 (cộng hai đoạn 4.650).
  4. 13/472 trạm có capacity = 0 (6 Oakland, 1 San Francisco, 6 không khu vực) → ghi trong mô tả `stations`,
     `avg_docks_per_station`. Chưa đổi định nghĩa (có thể thêm `where capacity > 0` cho trung bình nếu người dùng muốn).
  5. Khu vực "8D" (region_id 23) không có trạm nào.
  6. Giới tính trống 10,4% chuyến từ 2017 (Male 651.771, Female 199.202, Other 12.140).
  7. Tháng 08/2013 và 06/2017 chỉ có 3 ngày; trong mỗi đoạn không thiếu ngày nào.
  8. "16th St Depot" (29 chuyến 04/2018), có thể là kho.
  - Không có vấn đề: giờ là giờ địa phương gắn nhãn UTC (đỉnh 8h, 17h theo UTC; cuối tuần thấp); loại người dùng
    hai cột loại trừ nhau đúng theo đoạn; trip_id duy nhất; tập tên trạm đầu = trạm cuối; không có giá trị giữ
    chỗ; mọi câu < 3 s, không cần split_by.

## Việc còn mở

- Eval lần 1 (09/12): main 16/16, holdout 6/6, 5–11 s/câu. Câu trả lời tự nói đúng các đặc điểm đã ghi trong mô tả
  (2017 thiếu tháng 1–5; tháng 1/2017 không có dữ liệu; Caltrain 4 cách viết; chuyến ≥ 24 giờ chỉ 2013–2015).
  Bộ chấm đánh dấu nhầm số tự cộng (M06 863.113, M08 122.174/83.390, M03 100%) — đã kiểm tay, đúng.
  Không có câu trượt nên chưa dùng agent eval-analyst; holdout chưa dùng để sửa gì.
- Chờ người dùng quyết: `avg_docks_per_station` có thêm `where capacity > 0` (bỏ 13 trạm chưa hoạt động) không.
- 09/12 (skill `datakit-extend`): `trip_start` có thêm `hour_of_day`, `day_of_week` (giờ địa phương); bỏ "giờ trong
  ngày, thứ trong tuần" khỏi `not_available`; M15 "giờ cao điểm" đổi kỳ vọng sang nhóm theo giờ.
- 09/12 `/dataset-discover` (30 câu tự sinh, gọi thật): A 13, A* 6, C 8, D 3 → duyệt "xếp hạng khi nhóm 2 chiều"
  (`rank: overall`, `per_group`) → D21 "tuyến phổ biến nhất" từ trả sai ý thành đúng; sau: A 14, A* 6, C 6, D 4. Chi tiết `discovery.md`.
- Engine chưa có, để sau nếu cần: trung vị/phân vị, trung bình mỗi ngày, so hai cột; ghép hai cột thành một chiều (loại người dùng); bảng ánh xạ tên trạm chuẩn qua các năm.
- Chỗ skill/công cụ phải sửa khi chạy dataset này:
  - profile không phát hiện mã (trạm, số hiệu xe) bị dùng lại giữa hai thời kỳ → nhận ra nhờ đọc thêm mẫu rải
    bằng tabledata.list; profile lấy mẫu theo khối nên phân bố lệch.
  - snapshot bị ngắt khi phiên kết thúc → để lại thư mục `.partial` rỗng, không tự làm tiếp; phải xóa tay rồi chạy lại.
  - `scripts/mcp_smoke.py` liệt kê server cứng trong code → phải thêm `sf_bikeshare` (8003) bằng tay.
- Eval lần 2 (10/12, sau giờ/thứ và xếp hạng 2 chiều): main 16/16, holdout 5/6, TB 4,8 / 4,2 s/câu. H05 "thu được
  bao nhiêu tiền năm 2017" trượt vì bộ chấm: câu trả lời đúng ("không có doanh thu/giá vé") nhưng mô hình gọi thêm
  `query` để đưa số chuyến, trong khi kỳ vọng chỉ cho `describe`/không gọi tool. Người dùng duyệt nới bộ chấm:
  `expect: {any_call: true}` cho mọi câu "dữ liệu không có" (3 dataset), chấm bằng `answer_has`. Chấm lại file cũ: 6/6.
- 10/12 trung vị/phân vị (#31): `median_trip_minutes`, `p90_trip_minutes`; reconcile khớp; discover D18, D19 → A.
- 11/12 eval 3 lần mỗi câu (`--repeat 3`): main 48/48, holdout 17/18 (H04 lần 3: hỏi riêng từng tháng, số đúng).
- 11/12 thêm 7 câu holdout H07–H13, sinh độc lập với chatbot: đề do agent `user-questions` (chỉ đọc profile, 20 câu,
  chọn 7 theo kiểu, bỏ câu trùng ý), `answer_sql` do agent `eval-writer` (không đọc model/compiler, chạy thử trên dữ
  liệu), `expect` viết trước lần chạy đầu. Người dùng chốt: H07 (khách lẻ vs thành viên) tính toàn kỳ, gộp hai cột
  loại khách → 39,51 phút; H11 (tuyến nhiều nhất) theo tên trạm gốc, không gộp cách viết → 9.150 chuyến.
  Chạy 3 lần: **17/21**. H07 2/3 (lần 1 nhóm cùng lúc theo cả hai cột loại khách, ngoài `expect`; số gộp tự tính
  vẫn đúng 39,5). **H12 "bao nhiêu % chuyến trả xe tại trạm mượn" 0/3**: engine không có phép so trạm đi = trạm
  đến; mô hình gọi 20–30 lần dò từng trạm rồi hết lượt, không trả lời (41–75 s). Lỗ hổng engine thật (kiểu C), bộ
  câu cũ không bắt được. Chưa sửa: holdout chỉ để đo.
