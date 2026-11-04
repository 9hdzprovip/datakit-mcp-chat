# DAC — Phân tích dữ liệu quảng cáo bằng LLM và MCP

Ứng dụng chat giúp người dùng hỏi số liệu quảng cáo bằng ngôn ngữ tự nhiên.

```text
BigQuery → Python crawler → PostgreSQL local
Ứng dụng chat → MCP server → PostgreSQL local
```

MCP truy vấn database local; crawler phụ trách lấy dữ liệu từ BigQuery.

## Tiến độ

- Tuần 1: đã hoàn thành phần kỹ thuật; [15 SQL và khóa đã kiểm chứng trên nguồn](docs/week01/verification-results.md).
- Tuần 2: [đã setup thư mục](docs/week02/progress.md), tiếp theo viết crawler v1 và MCP Hello.
- Tuần 3–8: phát triển tool, tích hợp chat, kiểm thử và bàn giao.

## Tài liệu tuần 1

- [Tiến độ](docs/week01/progress.md)
- [LLM, tool calling và MCP](docs/week01/llm-tool-calling-mcp.md)
- [Từ điển dữ liệu](docs/week01/bigquery-data-dictionary.md)
- [15 câu hỏi và SQL](docs/week01/business-questions.md)
- [Thiết kế database](docs/week01/database-design.md)
- [Phạm vi crawl](docs/week01/crawl-scope.md)

PostgreSQL chạy bằng Docker Compose tại `127.0.0.1:5433`, database `ads_local`.
Mật khẩu đặt trong `.env` trên máy; không đưa file này lên Git.

## Setup tuần 2

- `crawler/`: code lấy và nạp dữ liệu BigQuery → PostgreSQL.
- `mcp_server/`: MCP Hello, sau đó bổ sung tool database.
- `tests/`: kiểm thử chuyển dữ liệu, UPSERT và tool khi triển khai.
- `db/migrations/`: SQL cập nhật database đã tồn tại; `db/init/` khởi tạo database mới.
- `docs/week02/`: [tiến độ](docs/week02/progress.md) và [thiết kế tool](docs/week02/tool-design.md).

Dùng lại SQL trong `sql/` và script khảo sát trong `scripts/`.
[.env.example](.env.example) là mẫu cấu hình cho máy mới; các thư mục code hiện mới là khung setup.

## Kiểm tra mẫu nguồn

Dùng Python và ADC đã xác thực, chạy tại thư mục repo:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/profile_source.py --sample-size 100
```

Script đọc mẫu bằng API xem trước, không tạo query job; mặc định chỉ hiển thị kết quả.
Khi cần lưu JSON, thêm `--output ten-file.json`; các script kiểm tra khác cũng hỗ trợ tùy chọn này.
Mẫu không lọc vùng/thời gian và không ngẫu nhiên,
nên chưa xác nhận được khóa trên toàn bộ nguồn. Xem thêm [ví dụ BigQuery](https://docs.cloud.google.com/bigquery/docs/samples/bigquery-browse-table).
