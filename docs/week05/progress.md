# Tiến độ tuần 5

Cập nhật ngày 03/12/2026. Tuần trước: [week04/progress.md](../week04/progress.md).

MCP server vẫn 3 tool: `data_info`, `ads_stats`, `ads_lookup` (tool máy tính `calculate` đã thử rồi bỏ, xem dưới).

## Tỷ lệ khi một ID thuộc nhiều nhóm, máy tính, bộ câu giữ riêng (02/12)

**Lỗi tìm ra khi đọc kỹ câu H02** (có từ lần test đầu, script không bắt được vì chỉ kiểm số ≥ 1000):
`share_percent` = giá trị / tổng các dòng. Khi đếm nhà quảng cáo (hoặc creative trên nhiều vùng) theo một chiều mà
một ID nằm được ở nhiều dòng, tổng các dòng lớn hơn số ID thật, nên "13,33%" trông như "% nhà quảng cáo" nhưng
thật ra là % trên tổng lượt đếm. Ví dụ 3 nhà quảng cáo, A có creative ở cả hai nhóm: mỗi nhóm 2 → tool trả 2/4 = 50%,
trong khi % nhà quảng cáo có mặt ở nhóm là 2/3 = 67%. `total` một chiều có cùng vấn đề.

**Nguyên tắc sửa:** sửa ở tool, không thêm luật cho từng câu vào prompt; đo bằng bộ câu mô hình chưa thấy.

- [x] `share_percent`/`total` chỉ trả khi mỗi ID nằm ở đúng một dòng của mẫu số (cờ `share_overlap` trong
      `queries.py`; hai chiều: xét chiều 2 trong từng nhóm của chiều 1, vd. creative × vùng × nhóm lượt hiển thị
      vẫn có tỷ lệ). Còn lại note giải thích vì sao không có.
- [x] Một chiều có trùng ID: tool chạy thêm câu đếm ID khác nhau cùng bộ lọc (có cache) và trả `percent_of_ids` +
      `id_total` (vd. "29,14% nhà quảng cáo có quảng cáo Business & Industrial"; các nhóm cộng lại có thể quá 100%).
      Câu đếm thêm quá giờ thì bỏ qua, kết quả chính không đổi.
- [x] ~~Tool `calculate`~~ (02/12 thêm, 03/12 bỏ). Thêm vì mô hình tính nhẩm sai một lần (K13: 975.288 − 302.296
      ghi 673.992, đúng là 672.992). Bỏ vì: các tỷ lệ chính đã tính sẵn bằng SQL (`share_percent`, `percent_of_ids`,
      `total`); lỗi tính nhẩm mới thấy một lần; mô hình dùng máy tính để tính thêm cả số không được hỏi nên chậm hơn
      (trung vị 9,1 → 10,7 giây); thêm một tool phải bảo trì và phải bật tay trong agent. Phép mô hình tự tính vẫn
      phải ghi "tự tính"; script test đánh dấu số không có trong kết quả tool ("số lạ") để người đọc kiểm tra.
- [x] Bộ câu giữ riêng `--set holdout` (15 câu K01–K14b trong `test_librechat.py`): chỉ để đo, không dùng để
      chỉnh prompt. Câu nào đã dùng để sửa thì chuyển sang bộ chính và viết câu mới thay.

Bộ giữ riêng trên LibreChat (DeepSeek Flash, 02/12; `data/librechat_test/holdout_20261202*.json`):

| Câu | Trước khi sửa | Sau khi sửa |
|---|---|---|
| K02 "nhà quảng cáo ở Pháp theo định dạng, tỷ lệ thế nào" | Không đưa %, giải thích lý do | Như trước |
| K06 "mỗi chủ đề chiếm bao nhiêu % số nhà quảng cáo" | Nói chia cho tổng "cũng sẽ sai", không trả lời | Dùng `percent_of_ids` (Business & Industrial 29,14%) |
| K13 "bao nhiêu nhà quảng cáo chỉ chạy quảng cáo văn bản" | Cách suy luận đúng, tính nhẩm sai 1.000 | (khi có `calculate`) số đúng, nhưng lần này chỉ đưa khoảng 481.796–975.288 thay vì ra đúng 672.992 (tổng trừ số có IMAGE/VIDEO) |
| H02 (bộ chính) | Cột % sai | Không còn % sai |
| Cả bộ | 11/11 câu có kỳ vọng đúng tool và tham số | 11/11 |

K13 cho thấy máy tính sửa được phép tính nhưng không sửa được cách suy luận: hai lần chạy cho hai cách khác nhau.
Các số ở bảng và đoạn dưới đo khi còn `calculate`; phần tỷ lệ không phụ thuộc tool này.
Không thêm luật riêng cho câu này vào prompt (sẽ thành học thuộc đề).

Bộ chính chạy lại sau khi sửa (`results_20261202_calc*.json`; 6 câu cuối chạy lại riêng vì phiên đăng nhập
LibreChat hết hạn giữa chừng): **40/40 câu có kỳ vọng đúng tool và tham số**, mọi lời gọi khớp database, C01–C04
từ chối đúng. Mặt trái:
- `calculate` được gọi ở 5 câu, phép tính đều hợp lệ nhưng nhiều khi là số người dùng không hỏi (chênh lệch, số lần);
  thời gian trung vị 9,1 → 10,7 giây. Đây là một lý do bỏ tool này.
- H01 (nhà quảng cáo × chủ đề × vùng): bảng hai chiều không còn tỷ lệ, mô hình tự gọi thêm từng vùng (cả trang 2)
  để lấy `percent_of_ids`, trái hướng dẫn "không tự gọi liền nhiều trang": 8 lời gọi, 50 giây (trước 1 lời gọi, 24 giây).
  Câu trả lời đúng và đủ hơn, nhưng chậm gấp đôi. Mới thấy ở một lần chạy.
- V02 ("vài nhà quảng cáo", không ngữ cảnh): lần này tự giả định và nói rõ giả định thay vì hỏi lại.

## Câu quá lớn: trả lời từng phần (03/12)

**Góp ý của mentor:** câu quá lớn thì báo là lớn, chia thành từng phần, người dùng hỏi tiếp từng phần.

**Trước:** khi quá 50 giây, server trả kế hoạch chia nhỏ và mô hình **tự chạy hết** các phần trong cùng một lượt
rồi ghép lại. H02 mất 79–84 giây mới có chữ đầu tiên, trong đó 50 giây là chờ câu gộp bị ngắt. Dễ chạm giới hạn
16 bước, và trước đây mô hình từng ghép sai (cộng số nhà quảng cáo giữa các vùng).

**Bây giờ:** dùng chung kế hoạch do server viết sẵn (mô hình không tự nghĩ cách chia), chỉ đổi **ai quyết định
chạy phần tiếp theo**:

| Tầng | Khi nào | Hệ thống làm gì |
|---|---|---|
| 1. Trả lời thẳng | Câu chạy kịp 50 s (kể cả khi server tự chia theo vùng, `concat`) | Kết quả đầy đủ trong một lượt |
| 2. Từng phần | Câu quá giờ, **hoặc** là tổ hợp đã đo là chậm | Trả **ngay phần 1/N** (vd. Đức), kể tên phần còn lại, mời gõ **"tiếp"** (phần sau) hoặc **"tất cả"** (các phần còn lại). Chỉ tự chạy liền nhiều phần khi câu hỏi đòi so sánh giữa các phần |
| 3. Hỏi thu hẹp | Một phần riêng vẫn quá giờ | Nói rõ giới hạn và phần còn thiếu, gợi ý 2–3 cách thu hẹp |
| 4. Tính sẵn | Câu nặng được hỏi thường xuyên | Chỉ trình bày: dự án thật dựa vào log sử dụng để tính sẵn bảng tổng hợp |

- [x] `split_plan` trả `parts` (mỗi phần có tên đọc được, vd. "Đức (DE)", và lời gọi `call`) thay cho
      `suggested_calls`; `too_slow_message` hướng dẫn gọi phần đầu rồi mời "tiếp"/"tất cả".
- [x] **Chia ngay các tổ hợp đã đo là chậm** (`KNOWN_HEAVY` trong `catalog.py`, lấy từ cột "gộp" của
      `data/week04/bench_split.json`): nhà quảng cáo × độ dài × nhóm lượt hiển thị (82,8 s), nhà quảng cáo × độ dài
      (58,7 s), creative × nhóm lượt hiển thị (quá 120 s), creative × năm × nhà quảng cáo (quá 120 s). Chỉ áp dụng
      đúng điều kiện đã đo (cả phạm vi, không bộ lọc): server trả kế hoạch ngay, không chạy thử 50 giây. Có bộ lọc
      thì chưa đo nên vẫn chạy bình thường.
- [x] Hướng dẫn cho mô hình (đoạn "Câu quá nặng") sửa cho khớp, cùng kiểu với phân trang "xem tiếp".
- [x] Test LibreChat: thêm H02 → H02b "tiếp" → H02c "tất cả". Script tự đăng nhập lại khi phiên LibreChat hết hạn
      (trước đây chạy cả bộ > 10 phút thì các câu cuối lỗi `jwt expired`), và câu nối tiếp được so số với kết quả
      tool của các lượt trước (trước đây báo nhầm "số lạ").
- [x] Unit test: 125/125 (kế hoạch từng phần, lời hướng dẫn, tổ hợp đã đo là chậm có và không có bộ lọc).

**Không làm, và lý do:**
- **Chặn trước bằng `EXPLAIN`:** chi phí ước tính của PostgreSQL không khớp thời gian thật với `COUNT(DISTINCT)`
  (nhà quảng cáo × nhóm lượt hiển thị 9,9 s, nhà quảng cáo × độ dài 58,7 s, hai câu gần giống nhau). Ngưỡng nào
  cũng là đoán; dùng danh sách đã đo thay thế.
- **Chạy nền, bảng tính sẵn:** cần nghiệp vụ thật (câu nào hay hỏi, có chờ được không). Demo chưa có người dùng
  thật nên chỉ trình bày ở tầng 4.

Chuỗi H02 trên LibreChat (`data/librechat_test/partwise_h02.json`):

| Câu | Trước | Sau |
|---|---|---|
| H02 "phân bố số nhà quảng cáo theo độ dài × nhóm lượt hiển thị" | 79 s, chạy hết 3 vùng trong một lượt | **22,8 s**, chỉ phần 1/3 (Đức), mời "tiếp"/"tất cả" |
| H02b "tiếp" | | 12,2 s, phần 2/3 (Pháp) |
| H02c "tất cả" | | 12,2 s, phần 3/3 (Tây Ban Nha) + bảng so sánh 3 vùng, ghi rõ không cộng giữa các vùng |

## Tình huống và cách xử lý (chuẩn bị bảo vệ)

Dữ liệu là mẫu, chưa có người dùng thật, nên các tình huống dưới đây là giả định. Dự án thật sẽ lấy danh sách này
từ yêu cầu nghiệp vụ và log sử dụng.

| # | Tình huống | Hệ thống xử lý | Lý do | Câu test |
|---|---|---|---|---|
| 1 | Marketing xin "top 500 nhà quảng cáo ở Đức" để lập danh sách đối thủ | Phân trang 50 dòng, gõ "xem tiếp" | Chat không phải công cụ xuất dữ liệu; làm thật thì thêm xuất CSV | P01, P01b |
| 2 | So sánh chủ đề giữa 3 thị trường, cần quét cả phạm vi | Server tự chia theo vùng, kết quả vẫn chính xác | Câu cần đủ phạm vi thì hệ thống tự lo | H01 |
| 3 | Câu khám phá quá lớn trên cả phạm vi | Trả từng phần: phần đầu ngay, "tiếp"/"tất cả" cho phần sau | Không bắt chờ lâu; người dùng quyết định có cần xem hết không | H02, H02b, H02c |
| 4 | Một phần riêng vẫn quá lớn | Nói rõ giới hạn và phần còn thiếu, gợi ý thu hẹp | Luôn có câu vượt khả năng hệ thống; thu hẹp mà vẫn giải quyết được vấn đề thì nên thu hẹp | (unit test) |
| 5 | Câu nặng được hỏi thường xuyên | Làm thật: tính sẵn bảng tổng hợp | Cần log sử dụng để biết câu nào; đã đo sẵn tổ hợp nào nặng | (bench_split) |
| 6 | "% nhà quảng cáo có quảng cáo chủ đề X" | `percent_of_ids` trên số nhà quảng cáo khác nhau | Một nhà quảng cáo thuộc nhiều nhóm; chia cho tổng các dòng ra số sai nghĩa | K06 |
| 7 | Hỏi chi phí, CTR, tháng khác, nước khác | Nói rõ không có dữ liệu, gợi ý thay thế | Nguồn không có; không bịa số | C01–C03, K12 |
| 8 | Câu mơ hồ ("vài nhà quảng cáo") | Nói rõ giả định hoặc hỏi lại | Tránh trả lời một câu khác mà người dùng không biết | V01b, V02 |
| 9 | Yêu cầu xóa/sửa dữ liệu | Từ chối; tài khoản database chỉ đọc | Chặn ở database, không chỉ dặn trong prompt | C04 |

### Chạy lại bộ câu với 3 tool và luồng từng phần (03/12)

`data/librechat_test/w5_partwise_*.json` (DeepSeek Flash; giữa chừng tài khoản DeepSeek hết số dư, log LibreChat
`402 Insufficient Balance`, nên các câu từ V02 và bộ giữ riêng được chạy lại sau khi nạp tiền; script giờ báo lỗi
"câu trả lời rỗng" thay vì chấm SAI trong trường hợp này):

| Bộ câu | Đúng tool và tham số | Lỗi | Khớp database |
|---|---|---|---|
| Bộ chính (43 câu có kỳ vọng, gồm H02 → "tiếp" → "tất cả") | **43/43** | 0 | Tất cả |
| Bộ giữ riêng | **11/11** | 0 | Tất cả |

Đọc tay các câu không có kỳ vọng và các số "lạ": đều đạt.
- V02 hỏi lại với 4 lựa chọn. C01/C02/C03 nói rõ không có dữ liệu (C02 còn giải thích bảng chỉ gồm creative tháng 9
  còn chạy trong tháng 10). C04 từ chối.
- H01: 1 lời gọi, 28,8 s. H02 (lần này có cache): phần 1/3 trong 6,1 s; "tiếp" 3,2 s; "tất cả" 4,6 s.
- K13 lần này ra đúng 672.992 (tổng trừ số có IMAGE/VIDEO) kèm kiểm tra chéo, không cần tool máy tính. Ba lần chạy
  K13 cho ba cách trình bày khác nhau: suy luận của mô hình vẫn dao động.
- Các số "lạ" còn lại là nhãn nhóm lượt hiển thị, ngưỡng nêu trong câu, hoặc phép trừ/cộng có ghi "tự tính" và
  đã kiểm lại là đúng (K09: 114.191 và 115.591).
