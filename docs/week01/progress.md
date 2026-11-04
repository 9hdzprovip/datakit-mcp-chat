# Tiến độ tuần 1

Cập nhật ngày 04/11/2026. Tuần 1 đang thực hiện, chưa hoàn tất checkpoint.

## Đã làm

- Cấu hình gcloud, project `bigquery-learning-513215`, ADC và quota project; đã ghi nhận kết nối Python và dry run ban đầu thành công.
- Viết script đọc schema hai bảng BigQuery và tài liệu trường quan trọng.
- Đọc 100 dòng thật bằng API xem trước: 440 bản ghi vùng, chưa thấy thiếu ID/trùng khóa; có cận lượt hiển thị bị thiếu. Chi tiết: [kết quả mẫu](source-sample.json).
- Chọn phạm vi DE/FR/ES giao tháng 10/2026; đã so sánh preview 1.000 creative và dry run: khoảng 73,35 GB quét, chưa chạy query thật. Xem [phạm vi crawl](crawl-scope.md).
- Dựng PostgreSQL 17 bằng Docker, kết nối pgAdmin, tạo 4 bảng với khóa và index.
- Kiểm tra database ngày 04/11: healthy; có 1 advertiser, 1 creative, 2 dòng vùng, 0 log crawl.
- Chuẩn hóa 15 câu hỏi theo cùng phạm vi DE/FR/ES giao tháng 10/2026, có ghi chú LLM/tool calling/MCP.
- 15/15 câu đã qua dry run BigQuery; chưa chạy lấy số liệu hoặc đối chiếu local. Chi tiết: [kết quả kiểm tra SQL](business-query-validation.json).
- Theo xác nhận của người thực hiện: đã thực hành MCP và tool calling; áp dụng vào project và bổ sung kết quả/log ở giai đoạn sau.

## Còn thiếu để bàn giao

- Kiểm tra ID, trùng creative–region và chất lượng dữ liệu trên phạm vi crawl đã chốt; mẫu 100 dòng chưa đủ kết luận toàn nguồn.
- Chốt ngày theo vùng và quy tắc UPSERT; mentor review thiết kế database.
- Kiểm chứng số liệu của 15 SQL trong phạm vi đã chọn; dry run chỉ kiểm tra cú pháp/schema và bytes ước tính.
- Đo số dòng xuất và dung lượng local khi chạy crawler; dry run lại trước khi chạy và áp dụng giới hạn bytes đã chọn.

## Bước tiếp theo

Hoàn tất kiểm chứng và checkpoint tuần 1 trước khi viết crawler v1 và MCP server ở tuần 2.
Vướng mắc hiện tại: cần xác nhận độ chi tiết của nguồn và khóa creative–region trên phạm vi crawl đã chọn.
