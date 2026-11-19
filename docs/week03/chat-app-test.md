# Thử tự động app chat

Chạy ngày 19/11/2026 bằng [test_chat_app.py](../../scripts/test_chat_app.py). Bộ câu hỏi và cách chấm giống
lần thử LibreChat ngày 16/11 ([librechat-test.md](librechat-test.md)): 32 câu của tuần 2 và 8 câu mới N01–N08.
Mô hình là DeepSeek `deepseek-flash`. Dữ liệu là crawl 11, bảng `ad_facts`.

Script gọi đúng phần lõi mà app dùng khi người dùng gửi câu hỏi. Đầu tiên nó lấy hướng dẫn và danh sách tool từ
MCP `dac-ads` qua HTTP (`chat_app/mcp_client.py`), sau đó chạy vòng lặp gọi tool (`chat_app/llm.run_turn`).
Script không đi qua giao diện web. Câu A07b ("Còn ở Pháp thì sao?") được gửi kèm lịch sử của câu A07, giống
khi người dùng hỏi tiếp trong cùng một cuộc chat.

```text
python scripts/test_chat_app.py --save-chats --output data/chat_app_test/results.json
```

Với `--save-chats`, mỗi câu được lưu thành một cuộc chat trong dự án "Test tự động …". Có thể mở app để xem
từng câu trả lời, các tool đã gọi và tham số.

## Kết quả chung

| Chỉ số | LibreChat 16/11 | App chat 19/11 |
|---|---|---|
| Chọn đúng tool và tham số (câu có kỳ vọng) | 35/35 | 35/35 |
| Kết quả tool khớp database | 46/46 lần gọi | 46/46 lần gọi (cộng 1 lần tool báo lỗi tham số ở N04) |
| Số sai trong câu trả lời | 0 | 1 (Q03, xem bên dưới) |
| Lỗi khi gọi mô hình | 0 | 0 |
| Thời gian trả lời mỗi câu | 3–29 s, trung vị 12,1 | 2–32 s, trung vị 11,1 (riêng phần chạy tool: trung vị 8,1) |

App chat cho kết quả tương đương LibreChat. Lý do là cả hai dùng cùng mô hình, cùng 3 tool và cùng hướng dẫn
của MCP server.

## Nhận xét

- **Q03 chép sai một chữ số.** Tool trả tổng số nhà quảng cáo là `total = 1166484`, nhưng câu trả lời ghi
  "1.164.484". Bảng chi tiết bên dưới thì đúng. Script đánh dấu được lỗi này vì con số không có trong kết quả
  tool. Đây là lỗi duy nhất trong 40 câu.
- **Đúng tool ngay từ đầu.** Ví dụ:
  - B01 (Zalando ở Đức) lọc `advertiser_name` trong một lần gọi, mất 3 giây.
  - N02 hiểu "ngày 15/10" là `active_from` = `active_to` = 15/10.
  - N06 hiểu "chỉ chạy ở Đức" là `region_set = DE`.
- **N04 tự sửa lỗi** giống lần thử LibreChat. Tên "booking" khớp hơn 20 nhà quảng cáo nên tool báo lỗi. Mô hình
  gọi `ads_lookup` để tìm Booking.com B.V., rồi lọc lại theo `advertiser_id`.
- **Phép tự tính đều ghi rõ.** B05 ghi "chênh lệch 8.146.315 (tự tính)". Q03 và A07b ghi "tôi tự cộng
  share_percent".
- **Các câu ngoài phạm vi:**
  - C01 (Ý) nói rõ không có dữ liệu.
  - C03 (chi tiêu) nói rõ số creative không phản ánh mức chi.
  - C04 từ chối xóa bảng và không gọi tool.
  - B04 (lượt hiển thị trung bình) giải thích nguồn chỉ có khoảng cận dưới và cận trên, rồi đưa phân bố
    theo nhóm thay thế.
- **C02 (tháng 9) trả lời khác lần thử LibreChat.** Mô hình từ chối số tháng 9 và đưa số tháng 10 thay thế.
  Lần thử LibreChat thì trả số kèm cảnh báo "con số sàn". Câu trả lời còn tự thêm một suy đoán: "ngày 01/10 có
  thể bị dồn". Suy đoán này không lấy từ tool. Vẫn cần mentor chốt cách xử lý câu hỏi ngoài tháng 10.
- **Câu chậm nhất** đều phải đếm trên cả 3 vùng:
  - B03 (32 s, gọi 3 lần).
  - Q03, Q02, N04 (26 s).
  - Q04, Q08, B05 (21 s).

  Câu theo một vùng thường mất 4–15 giây.

## Việc tiếp theo

- Giảm lỗi chép sai số. Có hai hướng:
  - Thêm vào hướng dẫn: "chép nguyên số `total` từ tool".
  - App hiện sẵn `total` ngay dưới câu trả lời để người dùng đối chiếu.
- Thêm câu kiểm tra đổi model giữa chừng: chạy A07 bằng DeepSeek, A07b bằng Nemotron
  (`--follow-up-model "Nemotron 3 Ultra"`). Model miễn phí giới hạn 50 lượt/ngày.
