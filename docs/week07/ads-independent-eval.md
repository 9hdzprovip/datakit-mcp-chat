# Chatbot ads: bộ câu độc lập do agent viết (16/12/2026)

Điểm yếu đã ghi ở [scenarios.md](scenarios.md) mục 3: bộ 40 câu + holdout của server `dac-ads` do người viết prompt
tự viết, nên có thể "vừa vặn" với tool. Làm lại theo cách của datakit (tách ba vai):

| Vai | Ai | Được đọc | Không được đọc |
|---|---|---|---|
| Đề (25 câu) | agent `user-questions` | `docs/week01/bigquery-data-dictionary.md`, `crawl-scope.md` (mô tả nguồn) | code tool, catalog, bộ câu cũ, tài liệu tuần 2–7 |
| Đáp án (`answer_sql`) | agent `eval-writer` | đề, tài liệu nguồn tuần 1, schema 3 bảng gốc | `mcp_server/`, `crawler/`, bảng `ad_facts`/`agg_*` (dữ liệu dẫn xuất do code chatbot dựng) |
| Kỳ vọng tool + quy tắc chấm | phiên chính | catalog | — viết **trước** lần chạy chatbot đầu tiên |

- Đáp án tính trên `advertisers`, `creatives`, `creative_regions` bằng `scripts/ads_sql.py` (phiên chỉ đọc), không đi
  qua `ad_facts` → nếu bảng phẳng hay tool tính sai một kiểu thì đáp án không sai theo.
- Bộ câu: [scripts/ads_eval_independent.json](../../scripts/ads_eval_independent.json) (đề, `expect`, giá trị đáp án,
  `answer_sql`, giả định). Chạy: `python scripts/test_librechat.py --set independent --repeat 3`.
- Chấm: đúng tool + tham số (như bộ cũ) **và** mọi giá trị đáp án có trong câu trả lời (cùng hàm `missing_values` của
  datakit: số sai số 0,5%, ngày nhiều cách viết). Quy tắc chốt trước lần chạy: mỗi giá trị nhận các cách viết tương
  đương (FR/Pháp/France, VERIFIED/đã xác minh, Thứ Năm/thứ 5, ±4,76, tên nhà QC/từ đầu của tên); D05 ("thay đổi thế
  nào") chỉ bắt nêu ngày cao nhất. 9 câu tool không có đường làm duy nhất để `expect: null` (chỉ chấm đáp án).

## Kết quả (deepseek-flash, 3 lần mỗi câu, 75 lượt, 0 lượt lỗi)

| Chỉ số | Kết quả |
|---|---|
| Đúng tool + tham số (lượt có kỳ vọng) | **48/51** |
| Đáp án khớp SQL độc lập | **64/75** (63/75 sau khi đọc tay, xem D19) |
| Đạt cả hai (bộ chấm chặt) | **61/75** |
| Số bịa | **0** — mọi "số lạ" là phép cộng/trừ có ghi "tự tính" (đã kiểm số học) hoặc số làm tròn có "~" |
| Thời gian | 3–35 s/câu; lần 1 chậm hơn (cache lạnh) |

Theo câu:

| Câu | 3 lần | Ghi chú |
|---|---|---|
| D01, D03–D09, D11, D13–D15, D17, D20, D23 | đạt 3/3 | đếm, top N, theo ngày/tuần, so sánh nước, tỷ lệ, top mỗi nhóm, xem bản ghi, ngày đột biến |
| D16, D22, D24, D25 | đạt 3/3 | D16, D24, D25: nói rõ dữ liệu không có (lượt hiển thị chỉ có khoảng cho kỳ thống kê kết thúc 10/08/2026; chi tiêu/CTR; quảng cáo bị gỡ). D22 "thứ mấy nhiều nhất": tool không có chiều thứ, mô hình tự gộp theo ngày, ghi "tự tính", ra đúng Thứ Năm |
| D10 | 2/3 | một lần lọc `advertiser_location: FR` rồi trừ thay vì nhóm theo nước; đáp án vẫn đúng (81,6%) → bộ chấm chặt đường gọi |
| D12 | 1/3 | đáp án đúng cả 3 lần; hai lần gọi `limit=10` thay vì 3 (top 10 mỗi định dạng, vẫn đủ top 3) → bộ chấm chặt đường gọi |
| D02 "nhà QC chạy ở cả 3 nước" | 0/3 | **Lỗ hổng tool.** Đáp án 424.960 (nhà QC có creative ở mỗi nước). Tool chỉ lọc được creative chạy cả 3 nước → 399.042; mô hình **nói rõ** khác biệt này. Thiếu: giao tập nhà QC giữa các vùng |
| D18 "trung vị số ngày chạy ở Pháp" | 0/3 | **Lỗ hổng tool.** Không có trung vị; mô hình nói thẳng, suy ra trung vị thuộc nhóm "365+ ngày" (đúng: 682 ngày) |
| D19 "TB và trung vị creative mỗi nhà QC ở ES" | 0/3 (bộ chấm báo 1/3) | Trung bình 15,7 đúng (tự tính); trung vị: nói không tính được. Lần "đạt" là **báo nhầm của bộ chấm**: số 2 tình cờ có trong câu trả lời |
| D21 "nửa cuối so với nửa đầu tháng 10" | 0/3 | **Khác định nghĩa.** Tool: creative có bất kỳ vùng nào ghi nhận lần đầu trong khoảng (một creative có thể ở cả hai nửa) → −5,1%. Đáp án: theo ngày ghi nhận sớm nhất trên 3 vùng → −4,76%. Mô hình tự cảnh báo hai tập có thể trùng |

## Kết luận

- Câu thuộc kiểu tool đã có (15/25 câu): đúng và ổn định 3/3; trượt còn lại chỉ do bộ chấm chặt đường gọi.
- Bộ câu độc lập **tìm ra 2 lỗ hổng bộ 40 câu cũ không bắt**: (1) giao tập nhà QC giữa các vùng ("có mặt ở cả 3
  nước"), (2) trung vị (datakit đã có `percentile`, server ads chưa). Và một chỗ định nghĩa nên nói rõ: "quảng cáo mới
  trên toàn phạm vi" theo vùng nào.
- Ở mọi câu tool không làm được, mô hình **nói rõ giới hạn và không bịa số**: đúng nguyên tắc "không trả một con số
  sai" ([scenarios.md](scenarios.md)).
- Điểm yếu của bộ chấm: số nhỏ (vd. "2") dễ khớp nhầm; chưa sửa, đọc tay bù.

## Nếu sửa (chưa làm — đóng băng code trước bảo vệ)

| Lỗ hổng | Hướng | Ghi chú |
|---|---|---|
| Nhà QC có mặt ở cả N vùng | measure/bộ lọc mức nhà QC: số vùng khác nhau của nhà QC (`COUNT(DISTINCT region_code)` theo `advertiser_id`) | đếm trên 45,5 triệu dòng, cần đo thời gian |
| Trung vị | measure `median_duration_days` (`percentile_cont(0.5)`), như datakit | trung vị creative mỗi nhà QC là gộp hai tầng — datakit cũng chưa có |
| "Quảng cáo mới" toàn phạm vi | ghi chú trong tool/hướng dẫn: đếm theo vùng nào | chỉ là mô tả |

Theo luật eval: các câu đã đọc để phân tích ở trên vẫn dùng được để **đo lại** sau khi sửa, nhưng nếu dùng chúng để
chỉnh tool thì phải ghi điểm trước/sau và viết câu độc lập mới để đo.
