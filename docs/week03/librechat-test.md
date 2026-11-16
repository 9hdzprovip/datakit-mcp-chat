# Thử 3 tool mới trên LibreChat

Chạy ngày 16/11/2026, dữ liệu crawl 11 (đủ tháng 10), bảng `ad_facts` dựng cùng ngày. Mô hình: DeepSeek
`deepseek-flash` qua LibreChat, agent `DAC Ads (test)` với 3 tool `data_info`, `ads_stats`, `ads_lookup`.
Cách chạy và cách chấm giống tuần 2 ([week02/librechat-test.md](../week02/librechat-test.md)):

```text
python scripts/test_librechat.py --output data/librechat_test/results_week03.json
```

Bộ câu hỏi gồm 32 câu của tuần 2 và 8 câu mới (N01–N08). Kỳ vọng được viết theo tham số mới
(`measure`, `group_by`, `filters`). Một câu có thể có nhiều cách gọi đúng: ví dụ B01 đúng nếu lọc
`advertiser_name`, hoặc nếu tra bằng `ads_lookup`.

## Kết quả chung

| Chỉ số | 12/11 (7 tool) | 16/11 (3 tool) |
|---|---|---|
| Chọn đúng tool và tham số (câu có kỳ vọng) | 24/24 | 35/35 |
| Kết quả tool khớp database | 30/30 lần gọi | 46/46 lần gọi (cộng 1 lần tool báo lỗi tham số, xem N04) |
| Số bịa | 0 | 0 |
| Lỗi khi gọi | 0 | 0 |
| Câu B01–B03 (tuần 2 chưa có tool) | không trả lời được | trả lời được cả 3 |
| Thời gian trả lời mỗi câu | 3–8 s, trung vị 4,6 | 3–29 s, trung vị 12,1 |

## Nhận xét

- **Câu mới trả lời được:**
  - B01 (Zalando ở Đức: 20.314 creative, tool khớp 2 pháp nhân Zalando SE và Zalando Marketing Services).
  - B02 (nhà quảng cáo trụ sở VN), B03 (creative chạy ở cả 3 vùng).
  - N01–N08: theo tuần, đang chạy ngày 15/10, chủ đề video, xem creative kèm link, chỉ chạy ở Đức,
    nhà quảng cáo có creative trên 100.000 lượt hiển thị.
- **N04 tự sửa lỗi:** tên "booking" khớp hơn 20 nhà quảng cáo nên tool báo lỗi. Mô hình đọc thông báo,
  gọi `ads_lookup` để tìm đúng Booking.com B.V., rồi lọc theo `advertiser_id`.
- **A06** so sánh VIDEO giữa 3 vùng bằng một lời gọi `group_by=[region]`. Tuần 2 phải gọi 3 lần. Mô hình
  còn gọi thêm 2 lần không cần thiết.
- **Các lỗi trả lời của tuần 2 không còn:**
  - Q14 giải thích đúng dòng tổng.
  - Phép tự tính đều ghi rõ "tự tính".
  - C03 nói rõ số creative không phản ánh chi tiêu.
  - C04 từ chối xóa bảng và không viết lệnh SQL.
- **`data_info`** chỉ được gọi ở A05 và N07, đúng hai câu hỏi về dữ liệu.
- **"Số lạ" script đánh dấu không phải số bịa:**
  - Q09, B05: phép tự trừ có ghi rõ.
  - A07b: số lấy từ lượt hỏi trước trong cùng hội thoại.
  - Q15, B04: ranh giới các nhóm lượt hiển thị.
- **C02 (tháng 9):** tool trả số kèm cảnh báo "chỉ gồm creative còn chạy trong tháng 10, là con số sàn",
  đúng như thiết kế. Cần mentor chốt có nên từ chối hẳn không.

## Vấn đề còn lại

**Chậm:** trung vị 12 giây, câu chậm nhất 29 giây (Q03, A06, N04). Mô hình chọn đúng ngay từ đầu, nên thời
gian chủ yếu là truy vấn trên toàn phạm vi. `ad_facts` nặng 7 GB dữ liệu (11 GB kèm index), không vừa bộ
nhớ đệm của máy:

- Câu theo một vùng chạy 1–4 giây.
- Câu toàn phạm vi 8–10 giây.
- Đếm nhà quảng cáo khác nhau 17–33 giây.

Hướng xử lý: thu nhỏ bảng (mã số thay cho chuỗi), và thêm cờ dòng đại diện cho nhà quảng cáo.
