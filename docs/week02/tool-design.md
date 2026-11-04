# Thiết kế tool dự kiến

Bản nháp tuần 2; chưa triển khai các tool database. MCP Hello sẽ thử trước bằng tool đơn giản.

| Tool | Tham số dự kiến | Kết quả / câu hỏi phục vụ |
|---|---|---|
| `list_tables` | Không | Danh sách bảng local được phép đọc |
| `describe_table` | `table_name` | Cột, kiểu dữ liệu và khóa của bảng |
| `run_query` | `sql` | Truy vấn chỉ đọc; parser, giới hạn bảng/dòng/thời gian ở tuần 3 |
| `creative_count_by_region` | `region` | Số creative khác nhau trong dữ liệu đã crawl |
| `top_advertisers` | `region`, `limit` | Nhà quảng cáo có nhiều creative nhất tại vùng |
| `ad_format_distribution` | `region` | Số creative theo định dạng tại vùng |

Ví dụ: “Top 10 nhà quảng cáo tại DE trong dữ liệu đã crawl?” → `top_advertisers(region="DE", limit=10)`.
Tham số, định dạng trả về và giới hạn cụ thể sẽ chốt khi triển khai. Các tool database chỉ đọc PostgreSQL local.
