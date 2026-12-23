---
paths:
  - "datasets/**/questions.yaml"
  - "datakit/evaluate.py"
  - "scripts/ads/eval_chatbot.py"
  - "data/**/eval/**"
---

# Đánh giá trung thực

- Bộ `holdout` chỉ để đo. Không sửa tool, mô tả model hay hướng dẫn dựa trên một câu holdout cụ thể. Câu holdout
  đã dùng để phân tích/sửa thì chuyển sang `main` và viết câu holdout mới (ghi lại trong `status.md`).
- Câu trượt: đọc câu trả lời thật trước khi kết luận. Phân loại: lỗi tool / dữ liệu / mô hình / bộ chấm.
- Sửa ở tool, dữ liệu hoặc bộ chấm (tổng quát), KHÔNG thêm câu vào hướng dẫn cho riêng một câu test.
- Sửa bộ chấm sau khi xem kết quả thì ghi cả điểm trước và sau.
