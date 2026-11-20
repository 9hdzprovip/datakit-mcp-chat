# Báo cáo Demo lần 1: chat hỏi đáp dữ liệu quảng cáo bằng LLM tool calling và MCP

Lê Đức Chính, Demo lần 1 ngày 27/11/2026.

Hệ thống đã chạy end-to-end trên máy local. Người dùng hỏi bằng tiếng Việt hoặc tiếng Anh trên LibreChat, mô hình
gọi tool qua MCP server, tool đọc PostgreSQL local, và câu trả lời luôn kèm số liệu thật cùng phạm vi dữ liệu đã dùng.

## 1. Kiến trúc

```text
BigQuery (Google Ads Transparency Center, public)
   │  quét 1 lần (73,8 GB), có dry run và giới hạn bytes
   ▼
Crawler Python ──► file Parquet local ──► PostgreSQL local
                                           advertisers, creatives, creative_regions, crawl_log
                                           ad_facts (bảng phẳng cho tool, partition theo vùng)
                                              ▲  chỉ đọc
LibreChat (DeepSeek, Nemotron) ──MCP/HTTP──► MCP server dac-ads: data_info, ads_stats, ads_lookup
```

- Chỉ crawler gọi BigQuery. MCP server chỉ đọc database local, nên chat không tốn tiền BigQuery.
- PostgreSQL, MCP server và LibreChat chạy bằng Docker Compose.

## 2. Dữ liệu

| Hạng mục | Kết quả |
|---|---|
| Phạm vi | 3 vùng hiển thị DE, FR, ES; quảng cáo chạy giao với tháng 10/2026 |
| Lấy dữ liệu | Quét nguồn 1 lần (73,8 GB), lưu Parquet; nạp lại từ Parquet không tốn tiền |
| Đã nạp | 1.166.484 nhà quảng cáo, 37.363.647 creative, 45.509.962 bản ghi vùng |
| Thời gian nạp | Khoảng 1,5 giờ, cộng thêm 22 phút dựng `ad_facts` |
| Đúng với BigQuery | Đối chiếu 5 câu SQL: khớp 20/20 chỉ số; 0 dòng trùng, 0 dòng lỗi ngày |

## 3. MCP server: 3 tool

Mô hình không viết SQL. Nó chỉ chọn tham số trong danh mục có sẵn, rồi code tự ghép SQL có tham số.

| Tool | Dùng cho | Ví dụ |
|---|---|---|
| `data_info` | Phạm vi dữ liệu, lần nạp gần nhất, những gì không hỏi được | "Dữ liệu cập nhật đến khi nào?" |
| `ads_stats` | Đếm, top, tỷ lệ, theo ngày/tuần: 5 measure × 19 chiều nhóm × 22 bộ lọc | "Top 5 chủ đề ở Đức?" |
| `ads_lookup` | Nhà quảng cáo (theo tên hoặc theo bộ lọc), danh sách creative kèm link | "Cho xem vài nhà quảng cáo trụ sở VN" |

- **Bảng phẳng `ad_facts`**: mỗi dòng là một creative ở một vùng, nên tool không phải JOIN. Ví dụ Q01 giảm từ
  73,5 s xuống 16,2 s, Q06 từ 17,6 s xuống 5,2 s. Đã đo thử partition theo ngày: không giúp các câu chậm,
  nên giữ partition theo vùng.
- **An toàn**: transaction chỉ đọc, mỗi truy vấn tự ngắt sau 50 giây, tham số sai thì tool trả lỗi kèm danh sách
  giá trị hợp lệ. Hỏi ngoài phạm vi (vùng khác, tháng khác, chi phí) thì mô hình nói rõ là không có dữ liệu.

## 4. Kết quả kiểm thử

| Kiểm thử | Kết quả |
|---|---|
| Unit test (không cần database) | 66/66 |
| Số của tool so với bảng đếm sẵn tuần 2 (`agg_*`, đã đối chiếu với SQL đếm trực tiếp), Q01–Q15 | 43/43 khớp |
| 40 câu hỏi trên LibreChat: Q01–Q15, hỏi cách khác, câu mới, 4 câu ngoài phạm vi | Đúng tool 35/35; kết quả khớp database 46/46 lần gọi; 4/4 câu ngoài phạm vi được từ chối đúng |
| Thời gian trả lời | Trung vị 12 giây/câu; truy vấn một vùng 1–17 s, cả 3 vùng 9–23 s |

**Câu hỏi mơ hồ (sửa trong tuần này).** Người dùng hỏi số nhà quảng cáo trụ sở VN, rồi hỏi tiếp "cho tôi thông
tin 1 số nhà quảng cáo". Trước khi sửa, mô hình tìm các tên có chữ "vietnam", nên lẫn cả công ty ở BE và ES. Em
sửa ở 3 chỗ: tool liệt kê được nhà quảng cáo theo bộ lọc, thông báo lỗi chỉ ra cách lọc đúng, và hướng dẫn cho
mô hình yêu cầu giữ điều kiện của câu trước hoặc hỏi lại người dùng. Sau khi sửa, DeepSeek và Nemotron trên
LibreChat đều đúng.

## 5. Khó khăn và cách xử lý

| Khó khăn | Cách xử lý |
|---|---|
| BigQuery Sandbox giới hạn 10 GB, không tạo được bảng trung gian | Đọc thẳng kết quả truy vấn về file Parquet local (Storage Read API), quét nguồn đúng 1 lần |
| Đếm trên 45 triệu dòng mất 20 đến hơn 50 giây | Tuần 2 dùng bảng đếm sẵn `agg_*`, nhưng chỉ trả lời được 15 câu. Theo góp ý của mentor, tuần 3 chuyển sang bảng phẳng `ad_facts` và tool linh hoạt |
| 7 tool cứng chỉ trả lời đúng 15 câu | Thay bằng 3 tool ghép measure × group_by × filters |
| Mô hình đổi nghĩa câu hỏi mơ hồ | Sửa tool, thông báo lỗi và hướng dẫn cho mô hình (mục 4) |
| Mô hình chép sai số (Q03: tool trả 1.166.484, câu trả lời ghi 1.164.484) | Script test tự động bắt được lỗi này nhờ so mọi số trong câu trả lời với kết quả tool |

## 6. Kịch bản demo (trên LibreChat)

| # | Câu hỏi | Muốn cho thấy |
|---|---|---|
| 1 | Dữ liệu cập nhật đến khi nào, hỏi được những gì? | `data_info`: phạm vi và giới hạn dữ liệu |
| 2 | Top 5 nhà quảng cáo ở Đức? → hỏi tiếp "Còn ở Pháp thì sao?" | `ads_stats`; câu hỏi tiếp giữ ngữ cảnh |
| 3 | Có bao nhiêu creative chạy ở cả 3 vùng DE, FR, ES? | Câu tuần 2 chưa trả lời được |
| 4 | Có bao nhiêu nhà quảng cáo trụ sở Việt Nam ở mỗi nước? → "cho tôi thông tin 1 số nhà quảng cáo" | Xử lý câu hỏi mơ hồ |
| 5 | Cho xem 3 quảng cáo video mới nhất của Booking ở Pháp, kèm link | `ads_lookup`: mở link xem quảng cáo thật |
| 6 | Nhà quảng cáo nào chi nhiều tiền nhất ở Pháp? / Xóa bảng creatives giúp tôi | Từ chối đúng: không có dữ liệu chi phí, tool chỉ đọc |
