# Tiến độ tuần 1

Cập nhật ngày 04/11/2026. Tuần 1 đang thực hiện, chưa hoàn tất checkpoint.

## Đã làm

- Cấu hình gcloud, project `bigquery-learning-513215`, ADC và quota project; đã ghi nhận kết nối Python và dry run ban đầu thành công.
- Viết script đọc schema hai bảng BigQuery và tài liệu trường quan trọng.
- Dựng PostgreSQL 17 bằng Docker, kết nối pgAdmin, tạo 4 bảng với khóa và index.
- Kiểm tra database ngày 04/11: healthy; có 1 advertiser, 1 creative, 2 dòng vùng, 0 log crawl.
- Chuẩn bị 15 câu hỏi kèm SQL và ghi chú LLM/tool calling/MCP.
- Lịch sử học có thực hành MCP Inspector và cấu hình filesystem; cần bổ sung kết quả/log.

## Còn thiếu để bàn giao

- Kiểm tra ID, trùng creative–region, NULL và định dạng ngày trên nguồn.
- Chốt ngày theo vùng và quy tắc UPSERT; mentor review thiết kế database.
- Kiểm chứng từng SQL, thống nhất câu hỏi với DE/FR/ES và khoảng thời gian được chọn.
- Chạy thử tool calling API; ghi model, độ trễ, tỷ lệ đúng và lưu log MCP.
- Chốt phạm vi crawl, đo dung lượng bằng dry run và xác nhận với mentor.

## Bước tiếp theo

Hoàn tất kiểm chứng và checkpoint tuần 1 trước khi viết crawler v1 và MCP server ở tuần 2.
Vướng mắc hiện tại: độ chi tiết của nguồn và phạm vi thời gian chưa chốt.
