# Tiến độ tuần 4

Cập nhật ngày 20/11/2026. Tuần trước: [week03/progress.md](../week03/progress.md).

## Câu hỏi mơ hồ

**Lỗi gặp khi thử app chat:** hỏi "Có bao nhiêu nhà quảng cáo trụ sở Việt Nam ở mỗi nước?", rồi hỏi tiếp
"có thể cho tôi thông tin 1 số nhà quảng cáo không". Mô hình (Nemotron 3 Ultra) hiểu đúng ý và gọi
`ads_lookup(what=advertisers, filters={advertiser_location:[VN]})`. Nhưng tool bắt buộc phải có tên, và
thông báo lỗi chỉ nói "cần name". Mô hình nghe theo và tự đặt `name="vietnam"`, nên trả về các nhà quảng cáo
có chữ "vietnam" trong tên: lẫn cả công ty đăng ký ở BE và ES, đồng thời bỏ sót phần lớn công ty VN.

Đã sửa ở 3 chỗ trong [ads_server.py](../../mcp_server/ads_server.py):

- [x] **Tool:** `ads_lookup(what=advertisers)` không có `name` thì liệt kê theo `filters` (nước đăng ký,
      xác minh, vùng, định dạng...). Kết quả xếp theo số creative thỏa bộ lọc và có thêm `n_matches`. Khi tìm
      theo tên, tool vẫn áp dụng `advertiser_location` và `verification_status`. Thử trên dữ liệu đủ: VN có
      5.516 nhà quảng cáo (khớp `ads_stats`), mất 1,7–8,6 giây.
- [x] **Thông báo lỗi:** khi không có tên và không có bộ lọc, thông báo chỉ cách đúng (`advertiser_location`),
      dặn không dùng tên nước làm `name`, và dặn hỏi lại người dùng nếu câu hỏi chưa rõ.
- [x] **Hướng dẫn cho mô hình:** câu nối tiếp thì giữ điều kiện của câu trước và nói rõ giả định; không có
      ngữ cảnh thì hỏi lại kèm 2–3 lựa chọn bằng lời thường; không đổi nghĩa câu hỏi cho vừa tool.
- [x] Unit test: 66/66. Thêm câu V01, V01b (hỏi tiếp V01) và V02 vào bộ câu của
      [test_librechat.py](../../scripts/test_librechat.py), dùng chung cho `test_chat_app.py`.
- [x] Chạy lại 3 câu trên **LibreChat** (giao diện chính từ tuần 4, theo góp ý của mentor), sau khi build lại
      `ads-mcp` và khởi động lại `dac-librechat`:

      | Model | V01 | V01b (hỏi tiếp) | V02 (không ngữ cảnh) |
      |---|---|---|---|
      | DeepSeek Flash | Đúng tool, khớp database | `ads_lookup` lọc VN, khớp database, nói rõ "hiểu là trụ sở VN như câu trước" | Hỏi lại, 3 lựa chọn |
      | Nemotron 3 Ultra | Đúng tool, khớp database | `ads_lookup` lọc VN, khớp database | Hỏi lại, 4 lựa chọn |

      Trên app Streamlit, Nemotron cũng cho kết quả tương tự. Khác biệt duy nhất: lần chạy đầu (prompt cũ),
      ở V01b mô hình hỏi lại chứ không trả lời luôn.
- [ ] Còn lại: DeepSeek trên LibreChat lặp câu "Hiểu là…" hai lần (một lần trước khi gọi tool, một lần sau).
      Nemotron ở V02 có gợi ý "xem mẫu ngẫu nhiên", nhưng tool chưa hỗ trợ cách này.
