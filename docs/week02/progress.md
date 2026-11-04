# Tiến độ tuần 2

Trạng thái: đã setup thư mục, chưa triển khai crawler hoặc MCP Hello trong repo.
Nhánh làm việc: `feat/week02-crawler-mcp`.

## Việc cần làm

- [ ] Crawler pilot: đọc region/ngày, dry run, giới hạn bytes rồi lấy mẫu nhỏ.
- [ ] Kiểm tra và chuyển dữ liệu; UPSERT trong transaction, ghi phạm vi/số dòng/bytes vào `crawl_log`.
- [ ] Chạy lại cùng mẫu không tạo dòng trùng; đối chiếu 3–5 SQL giữa BigQuery và local.
- [ ] MCP Hello có 2–3 tool, thử bằng Inspector và một client.
- [ ] Hoàn thiện thiết kế tool, hướng dẫn chạy và kết quả thử.

Phạm vi dữ liệu kế thừa [tuần 1](../week01/crawl-scope.md). Lần nạp đầu dùng mẫu nhỏ;
chưa nạp toàn bộ 43,5 triệu dòng vùng.
