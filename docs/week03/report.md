# Báo cáo tuần 3

Ngày 19/11/2026. Chi tiết từng việc: [progress.md](progress.md). Thiết kế và số đo:
[tool-design.md](tool-design.md).

## Tóm tắt

- Thay 7 tool bám sát Q01–Q15 bằng **3 tool linh hoạt**. Tool chính `ads_stats` ghép thước đo × chiều nhóm ×
  bộ lọc từ danh mục cố định. Mô hình không viết SQL, và không cần thêm bảng `agg_*` cho mỗi kiểu câu hỏi mới.
- Tool đọc **bảng phẳng `ad_facts`** (45,5 triệu dòng, partition theo vùng) thay cho các bảng `agg_*`.
  Số của tool khớp `agg_*` ở **43/43** phép so. Câu theo một vùng mất 1–17 giây, câu trên cả 3 vùng mất 9–23 giây.
- Đã đo partition theo ngày như anh/chị gợi ý. Phương án này không giúp các câu chậm, nên em **giữ partition theo vùng**.
- Thêm **app chat riêng (Streamlit)**: đổi model giữa chừng vẫn giữ ngữ cảnh, có lịch sử chat, dự án và trang
  hướng dẫn. LibreChat vẫn chạy song song.
- Thử 40 câu trên cả LibreChat và app chat: **đúng tool 35/35**, kết quả tool **khớp database 46/46** lần gọi,
  trung vị 11–12 giây/câu. Có 1 lỗi: mô hình chép sai một chữ số ở câu Q03.

## Góp ý sau tuần 2 và kết quả

| Góp ý | Đã làm | Kết quả |
|---|---|---|
| Tool cứng, chỉ trả lời đúng 15 câu | 3 tool: `data_info`, `ads_stats`, `ads_lookup` | Trả lời được các câu tuần 2 chưa làm được: theo tên nhà quảng cáo, theo nước đăng ký, creative chạy ở cả 3 vùng, theo tuần, đang chạy ngày X, lọc kết hợp, xem creative kèm link |
| Không dùng bảng `agg_*`, không dùng `run_query(sql)` | Code tự dựng SQL có tham số từ danh mục cố định; tool đọc `ad_facts` | Crawler không còn tính `agg_*`; bảng này chỉ còn dùng để đối chiếu số |
| Truy vấn đủ nhanh, thử partition theo ngày | Bảng phẳng bỏ JOIN với `creatives` (9,8 GB); partition theo vùng; đo thử partition phụ theo `first_shown` | Q06: 17,6 s → 5,2 s. Q01: 73,5 s → 16,2 s. Partition theo ngày: không áp dụng (xem bên dưới) |
| Đổi model giữa chừng, có hướng dẫn cho người dùng | App chat Streamlit (cổng 8501) | Đổi từ DeepSeek sang Nemotron giữa cuộc chat vẫn trả lời đúng câu hỏi tiếp |

## Tool MCP và bảng `ad_facts`

- **`ads_stats`**: 5 thước đo (creative, nhà quảng cáo, bản ghi vùng…) × 19 chiều nhóm (tối đa 2 chiều) ×
  22 bộ lọc. Tham số sai thì tool trả lỗi kèm danh sách giá trị hợp lệ để mô hình gọi lại cho đúng.
- **`ads_lookup`**: xem thông tin một nhà quảng cáo, hoặc liệt kê creative kèm link Ads Transparency Center.
- **`data_info`**: cho biết phạm vi dữ liệu, lượt crawl và những gì không hỏi được.
- **Chỉ đọc**: transaction read-only, tự ngắt sau 50 giây.
- **`ad_facts`**: mỗi dòng là một creative ở một vùng, chép sẵn thuộc tính của creative và nhà quảng cáo, có thêm
  cột `region_set` và `is_primary` để đếm đúng creative trên cả 3 vùng. Bảng dựng lại toàn bộ sau mỗi lần nạp
  (22 phút), nặng 11 GB tính cả index.

| Nhóm câu hỏi | Thời gian truy vấn |
|---|---|
| Một vùng, đếm creative (định dạng, chủ đề, theo ngày) | 0,7–5,4 s |
| Một vùng, liên quan nhà quảng cáo | 1,3–16,6 s |
| Cả 3 vùng | 8,6–22,8 s |

## Partition theo ngày: đã đo, không áp dụng

Em dựng thử bản sao vùng DE (21,6 triệu dòng), chia 13 partition theo `first_shown`, rồi chạy 11 câu tiêu biểu
trên cả hai bảng. Cả 11 câu cho kết quả giống hệt nhau.

- Câu "creative mới trong tuần/tháng X" nhanh hơn 3–10 lần, vì chỉ đọc 1 partition. Tuy vậy các câu này vốn đã
  nhanh nhờ index `first_shown`: thời gian giảm từ 0,8–2,5 s xuống còn 0,1–0,9 s.
- Các câu còn lại không nhanh hơn, vì vẫn phải đọc cả 13 partition. Đó là câu không lọc ngày, câu "đang chạy
  ngày X", câu lọc ngày cuối và câu đếm nhà quảng cáo. Nguyên nhân: 93% quảng cáo bắt đầu trước tháng 10 nhưng
  vẫn chạy đến tháng 10.
- Phương án này còn làm mất khóa chính `(region_code, creative_id)`, vì khóa chính của bảng partition phải chứa
  cột partition.

Nếu sau này nạp nhiều tháng, em sẽ partition theo kỳ crawl. Số đo đầy đủ ở [tool-design.md](tool-design.md),
mục 3.

## App chat

- Gọi các model có API kiểu OpenAI (DeepSeek, OpenRouter) và MCP `dac-ads` qua HTTP.
- Lịch sử chat dùng chung cho mọi model, nên đổi model giữa chừng vẫn giữ ngữ cảnh.
- Mỗi câu trả lời có ô xem tool đã gọi (tham số, dữ liệu gốc), kèm tên model và thời gian.
- Thanh bên có lịch sử chat và **dự án**. Hướng dẫn riêng của dự án được gửi kèm cho model, ví dụ dự án
  "chỉ phân tích DE".
- Trang hướng dẫn: dữ liệu có gì, câu hỏi mẫu, cách đọc số, những gì không hỏi được.

## Kiểm thử

| Kiểm thử | Kết quả |
|---|---|
| Unit test (không cần database) | 59/59 |
| `check_facts.py`: `ads_stats` so với `agg_*`, Q01–Q15 theo từng vùng và toàn phạm vi | 43/43 khớp, trung vị 5,2 s |
| 40 câu trên LibreChat (16/11) | Đúng tool 35/35, khớp database 46/46, 0 số sai |
| 40 câu trên app chat (19/11, [chat-app-test.md](chat-app-test.md)) | Đúng tool 35/35, khớp database 46/46, 1 số chép sai |

Bộ 40 câu gồm Q01–Q15, các câu hỏi theo cách khác (tiếng Anh, văn nói, câu hỏi tiếp), các câu tuần 2 chưa trả lời
được, 8 câu mới và 4 câu ngoài phạm vi (vùng khác, tháng khác, chi tiêu, yêu cầu xóa bảng). Các câu ngoài phạm vi
đều được từ chối hoặc giải thích đúng.

**Lỗi tìm thấy:** ở Q03, tool trả tổng 1.166.484 nhà quảng cáo, nhưng câu trả lời ghi 1.164.484. Bảng chi tiết
vẫn đúng. Script kiểm tra tự động bắt được lỗi này.

## Chưa làm, chuyển sang tuần 4

- **Giảm lỗi chép sai số.** Thêm hướng dẫn "chép nguyên số `total`", và cho app hiện sẵn `total` dưới câu trả lời.
- **Tài khoản PostgreSQL chỉ có quyền `SELECT` cho MCP**, và **tăng `shared_buffers`**. Cả hai cần tài khoản admin
  của máy công ty.
- **App chat:** chạy trong Docker Compose, thêm đăng nhập nếu nhiều người dùng chung.
- **Thêm vào script test** câu kiểm tra đổi model giữa chừng.

## Câu hỏi cho mentor

1. Câu hỏi về ngày ngoài tháng 10 (ví dụ "tháng 9"): nên trả số kèm ghi chú, hay từ chối hẳn? Hiện mô hình xử lý
   không đồng nhất: lần thử trên LibreChat trả số kèm ghi chú, lần thử trên app chat thì từ chối.
2. Có dự định nạp thêm tháng khác không? Nếu có, em sẽ partition theo kỳ crawl.
3. Giao diện: tiếp tục phát triển app chat riêng, hay quay lại cấu hình LibreChat?
4. Câu trên cả 3 vùng mất 9–23 giây (cả lượt trả lời trung vị 11–12 giây). Có cần nhanh hơn không? Nếu có,
   em đề xuất theo thứ tự: tăng `shared_buffers`, thêm bảng nhỏ (nhà quảng cáo × vùng), hoặc dùng database lưu
   theo cột (DuckDB, ClickHouse).
