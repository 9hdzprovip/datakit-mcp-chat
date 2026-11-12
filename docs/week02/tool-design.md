# Thiết kế tool MCP DAC Ads

Code: [mcp_server/ads_server.py](../../mcp_server/ads_server.py). 7 tool chỉ đọc PostgreSQL local,
phục vụ 15 câu hỏi nghiệp vụ ở [business-questions.md](../week01/business-questions.md).

| Tool | Tham số | Câu hỏi |
|---|---|---|
| `data_status` | Không | Dữ liệu đã nạp đến đâu (5 lượt crawl gần nhất) |
| `scope_overview` | Không | Q01, Q05, Q08, Q10, Q14: tổng quan toàn phạm vi và theo vùng |
| `top_advertisers` | `region?`, `limit` (1–50) | Q02 toàn phạm vi, Q11 theo vùng |
| `advertiser_breakdown` | `by` = `location` \| `verification_status`, `region?` | Q03, Q04 |
| `creative_breakdown` | `by` = `ad_format` \| `topic` \| `funded_by`, `region?`, `limit` | Q06, Q07, Q09 |
| `daily_creatives` | `region`, `kind` = `first_shown` \| `last_shown`, `start_date`, `end_date` | Q12, Q13 |
| `lower_bound_distribution` | `region` | Q15 |

## Quyết định thiết kế

- **Tool cố định thay vì `run_query(sql)`**: mô hình chỉ chọn tool và tham số, không tự viết SQL.
  Tránh SQL sai, SQL quá nặng và rủi ro bảo mật. Câu hỏi ngoài 7 tool thì mô hình trả lời là không hỗ trợ.
- **Tham số có danh sách cho phép**: vùng chỉ DE/FR/ES, `by`/`kind` chỉ nhận giá trị liệt kê, `limit`
  1–50, ngày dạng `YYYY-MM-DD`. Tên cột lấy từ dict trong code, giá trị truyền bằng tham số SQL.
- **An toàn khi chạy**: kết nối `default_transaction_read_only=on`, `statement_timeout` 50 giây,
  `lock_timeout` 5 giây; lỗi được đổi thành thông báo tiếng Việt dễ hiểu.
- **Bảng tổng hợp sẵn** (`agg_*`, [crawler/aggregates.py](../../crawler/aggregates.py)): trên dữ liệu
  đủ 45,5 triệu dòng, đếm trực tiếp mất 20 giây đến hơn 50 giây mỗi lần gọi. Dữ liệu chỉ đổi khi
  crawler nạp lại, nên crawler đếm sẵn ngay sau `--load-snapshot`; tool chỉ đọc vài trăm đến vài
  nghìn dòng. `region` bỏ trống đọc dòng `ALL`, đếm ID khác nhau trên toàn phạm vi.
  [check_aggregates.py](../../scripts/check_aggregates.py) đối chiếu với SQL đếm trực tiếp.
- **Kết quả**: JSON gồm `region`, `note` (phạm vi dữ liệu) và `rows`, để mô hình luôn nhắc phạm vi.
- **Hướng dẫn cho mô hình** (`INSTRUCTIONS`): gửi kèm server; LibreChat đưa vào system prompt nhờ
  `serverInstructions: true` trong [librechat.yaml](../../librechat/librechat.yaml).

## Việc tiếp theo

- Đã thử 15 câu hỏi và 17 câu ngoài lề trên LibreChat ngày 12/11/2026: mô hình chọn đúng tool 24/24 câu
  có kỳ vọng. Kết quả và danh sách cần sửa ở tuần 3 (hướng dẫn, tỷ lệ phần trăm, tool tra theo tên):
  [librechat-test.md](librechat-test.md).
