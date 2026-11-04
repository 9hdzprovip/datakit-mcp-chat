# DAC — Phân tích dữ liệu quảng cáo bằng LLM và MCP

Ứng dụng chat giúp người dùng hỏi số liệu quảng cáo bằng ngôn ngữ tự nhiên.

```text
BigQuery → Python crawler → PostgreSQL local
Ứng dụng chat → MCP server → PostgreSQL local
```

MCP truy vấn database local; crawler phụ trách lấy dữ liệu từ BigQuery.

## Tiến độ

- Tuần 1: khảo sát dữ liệu, thiết kế database và kiểm chứng SQL.
- Tuần 2: viết crawler v1 và MCP server đầu tiên.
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
