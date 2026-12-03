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
