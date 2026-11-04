# Tiến độ tuần 1

Cập nhật ngày 04/11/2026. Đã hoàn thành các đầu việc kỹ thuật tuần 1, sẵn sàng chuyển sang tuần 2.

## Đã làm

- Cấu hình gcloud, project `bigquery-learning-513215`, ADC và quota project; đã ghi nhận kết nối Python và dry run ban đầu thành công.
- Viết script đọc schema hai bảng BigQuery và tài liệu trường quan trọng.
- Đọc 100 dòng thật bằng API xem trước: 440 bản ghi vùng, chưa thấy thiếu ID/trùng khóa; có cận lượt hiển thị bị thiếu. Chi tiết: [từ điển dữ liệu](bigquery-data-dictionary.md).
- Chọn phạm vi DE/FR/ES giao tháng 10/2026, có preview và dry run. Xem [phạm vi crawl](crawl-scope.md).
- Dựng PostgreSQL 17 bằng Docker, kết nối pgAdmin, tạo 4 bảng với khóa và index.
- Kiểm tra database ngày 04/11: healthy; có 1 advertiser, 1 creative, 2 dòng vùng, 0 log crawl.
- Chuẩn hóa 15 câu hỏi theo cùng phạm vi DE/FR/ES giao tháng 10/2026, có ghi chú LLM/tool calling/MCP.
- 15/15 câu đã qua dry run và chạy lấy số liệu thật; 11/11 phép đối chiếu nhất quán đạt. Xác nhận khóa trên 43.509.957 dòng vùng. Chi tiết: [kết quả kiểm chứng](verification-results.md).
- Theo xác nhận của người thực hiện: đã thực hành MCP và tool calling; áp dụng vào project và bổ sung kết quả/log ở giai đoạn sau.

## Bàn giao tuần 1

- Tài liệu LLM/MCP, data dictionary, 15 câu hỏi và kết quả, SQL schema, quy tắc UPSERT và phạm vi crawl đã có trong repo.
- Sẵn sàng trình bày checkpoint/review theo kế hoạch; trạng thái này không thay cho xác nhận review của mentor.

## Bước tiếp theo

Tuần 2: viết crawler pilot với mẫu nhỏ, UPSERT vào PostgreSQL và đối chiếu cùng mẫu với BigQuery;
đo dung lượng local trước khi nạp toàn phạm vi. Song song dựng MCP Hello trong repo.
Phần tích hợp MCP/tool calling và bổ sung log thực hành làm ở giai đoạn sau theo thống nhất.
