# Tiến độ tuần 4

Cập nhật ngày 27/11/2026. Tuần trước: [week03/progress.md](../week03/progress.md).

Từ 27/11 chỉ dùng **LibreChat** làm giao diện chat; app Streamlit (`chat_app/`) không phát triển tiếp.

## Câu hỏi mơ hồ

**Lỗi gặp khi thử app chat:** hỏi "Có bao nhiêu nhà quảng cáo trụ sở Việt Nam ở mỗi nước?", rồi hỏi tiếp
"có thể cho tôi thông tin 1 số nhà quảng cáo không". Mô hình (Nemotron 3 Ultra) hiểu đúng ý và gọi
`ads_lookup(what=advertisers, filters={advertiser_location:[VN]})`. Nhưng tool bắt buộc phải có tên, và
thông báo lỗi chỉ nói "cần name". Mô hình nghe theo và tự đặt `name="vietnam"`, nên trả về các nhà quảng cáo
có chữ "vietnam" trong tên: lẫn cả công ty đăng ký ở BE và ES, đồng thời bỏ sót phần lớn công ty VN.

Đã sửa ở 3 chỗ trong [ads_server.py](../../mcp_server/ads_server.py):

- [x] **Tool:** `ads_lookup(what=advertisers)` không có `name` thì liệt kê theo `filters` (nước đăng ký,
      xác minh, vùng, định dạng...). Kết quả xếp theo số creative thỏa bộ lọc và có thêm `n_matches`. Khi tìm
      theo tên, tool vẫn áp dụng `advertiser_location` và `verification_status`. Thử trên dữ liệu đủ: VN có
      5.516 nhà quảng cáo (khớp `ads_stats`), mất 1,7–8,6 giây.
- [x] **Thông báo lỗi:** khi không có tên và không có bộ lọc, thông báo chỉ cách đúng (`advertiser_location`),
      dặn không dùng tên nước làm `name`, và dặn hỏi lại người dùng nếu câu hỏi chưa rõ.
- [x] **Hướng dẫn cho mô hình:** câu nối tiếp thì giữ điều kiện của câu trước và nói rõ giả định; không có
      ngữ cảnh thì hỏi lại kèm 2–3 lựa chọn bằng lời thường; không đổi nghĩa câu hỏi cho vừa tool.
- [x] Unit test: 66/66. Thêm câu V01, V01b (hỏi tiếp V01) và V02 vào bộ câu của
      [test_librechat.py](../../scripts/test_librechat.py), dùng chung cho `test_chat_app.py`.
- [x] Chạy lại 3 câu trên **LibreChat** (giao diện chính từ tuần 4, theo góp ý của mentor), sau khi build lại
      `ads-mcp` và khởi động lại `dac-librechat`:

      | Model | V01 | V01b (hỏi tiếp) | V02 (không ngữ cảnh) |
      |---|---|---|---|
      | DeepSeek Flash | Đúng tool, khớp database | `ads_lookup` lọc VN, khớp database, nói rõ "hiểu là trụ sở VN như câu trước" | Hỏi lại, 3 lựa chọn |
      | Nemotron 3 Ultra | Đúng tool, khớp database | `ads_lookup` lọc VN, khớp database | Hỏi lại, 4 lựa chọn |

      Trên app Streamlit, Nemotron cũng cho kết quả tương tự. Khác biệt duy nhất: lần chạy đầu (prompt cũ),
      ở V01b mô hình hỏi lại chứ không trả lời luôn.
- [ ] Còn lại: DeepSeek trên LibreChat lặp câu "Hiểu là…" hai lần (một lần trước khi gọi tool, một lần sau).
      Nemotron ở V02 có gợi ý "xem mẫu ngẫu nhiên", nhưng tool chưa hỗ trợ cách này.

## Phân trang và câu quá 50 giây (issue #16)

Góp ý của mentor sau demo 1: phải xử lý được khi người dùng xin dữ liệu lớn và khi truy vấn chạy quá 50 giây,
mà vẫn giải quyết được bài toán cho người dùng (phân trang, ép hỏi phạm vi nhỏ hơn, hoặc chia nhỏ truy vấn).

**Hiện trạng trước khi sửa** (LibreChat, DeepSeek Flash, 27/11): logic cũ chỉ ngắt **từng câu SQL** ở 50 giây.
Lỗi trả về chỉ ghi "thử thu hẹp", không nói cách chia; không có gì ngăn mô hình gọi lại câu vừa lỗi.

| Câu hỏi | Kết quả |
|---|---|
| Top 500 nhà quảng cáo ở Đức | Chỉ được 50 dòng, không có cách xem tiếp |
| 200 video mới nhất ở Pháp kèm link | Tool trả 50 dòng, mô hình chỉ in được 38 |
| Số nhà quảng cáo theo chủ đề × vùng | Bị ngắt ở 50 giây; mô hình tự tách theo vùng; cả lượt 93 giây, 7 lần gọi |
| Số nhà quảng cáo theo độ dài ghi nhận × nhóm lượt hiển thị | Bị ngắt 3 lần (có lần gọi lại đúng câu vừa lỗi); 196 giây; chỉ trả lời được DE; tự cộng số đếm khác nhau nên sai |

### Cách làm

- [x] **Phân trang.** `ads_stats` và `ads_lookup` thêm `offset` (0–1000). Kết quả có khối
      `page = {offset, limit, returned, total, has_more, next_offset}`. Mỗi trang tối đa 50 dòng (thống kê,
      nhà quảng cáo) hoặc 20 dòng (creative kèm link, để mô hình in được hết). Hướng dẫn cho mô hình: nói rõ
      "đang hiện X–Y trên tổng Z", mời gõ "xem tiếp", không tự gọi liền nhiều trang.
- [x] **Cache lật trang.** `ads_stats` một chiều lấy cả khối 500 hạng chứa trang cần xem. Kết quả được
      cache theo câu SQL và thời điểm dựng `ad_facts`, nên trang 2–10 trả ngay, không chạy lại phép gộp.
- [x] **Server tự chia theo vùng.** Khi `region` là một chiều nhóm và không lọc vùng, câu SQL được dựng thành
      3 nhánh (mỗi nhánh một partition) nối bằng `UNION ALL`. Kết quả vẫn chính xác vì mỗi nhóm thuộc đúng
      một vùng. Đã thử thêm hai kiểu khác: loại trùng ID giữa các vùng (`union`) và cộng dồn (`sum`). Cả hai
      không nhanh hơn nên không bật (bảng đo dưới).
- [x] **Câu vẫn quá 50 giây.** Lỗi trả về kèm kế hoạch chia nhỏ (`split_plan`):
      - `suggested_calls`: từng vùng; nếu đã lọc 1 vùng thì tách từng chiều.
      - `merge_rule`: `region_records` cộng được; `creatives`/`advertisers` không được cộng.
      - `if_still_too_slow`: dừng và hỏi người dùng thu hẹp, kèm 2–3 gợi ý.
      - Lời nhắn bắt buộc: "KHÔNG gọi lại cùng tham số".
- [x] **Nhớ câu vừa quá giờ.** Gọi lại đúng câu đó trong 30 phút thì báo lỗi ngay, không chạy thêm 50 giây.
- [x] **Lưới an toàn trong LibreChat.** Agent tối đa 16 bước mỗi câu hỏi (`endpoints.agents.recursionLimit`,
      mặc định của LibreChat là 50).
- [x] Giới hạn thời gian chỉnh được bằng `ADS_STATEMENT_TIMEOUT_MS` để giả lập câu chậm khi test.

### Đo: gộp 3 vùng hay chia theo vùng

Script [bench_split.py](../../scripts/bench_split.py) chạy mỗi câu theo cả hai cách, giới hạn 120 giây
(`data/week04/bench_split.json`). Hai cách cho kết quả giống hệt nhau ở mọi câu chạy xong.

| Câu | Kiểu chia | Gộp | Chia theo vùng |
|---|---|---|---|
| Nhà quảng cáo × chủ đề × vùng | concat | 74,3 s | **13,0 s** |
| Nhà quảng cáo × vùng (Q01 theo vùng) | concat | 21,6 s | **9,2 s** |
| Creative × vùng (Q10) | concat | 8,4 s | 8,5 s |
| Nhà quảng cáo × độ dài × nhóm lượt hiển thị | union | 82,8 s | 69,8 s |
| Nhà quảng cáo × độ dài | union | 58,7 s | 48,8 s |
| Nhà quảng cáo × nhóm lượt hiển thị | union | **9,9 s** | 48,1 s |
| Nhà quảng cáo toàn phạm vi (Q01) | union | **13,7 s** | 18,8 s |
| Nhà quảng cáo × nước đăng ký (Q03) | union | **19,9 s** | 29,1 s |
| Top nhà quảng cáo (Q02), chủ đề (Q07), có số lượt (Q14) | sum | 8,2–21,6 s | 9,9–23,3 s |
| Creative × nhóm lượt hiển thị; creative × năm × nhà quảng cáo | union | quá 120 s | quá 120 s |

Kết luận: chỉ bật `concat` (`AUTO_SPLIT` trong [catalog.py](../../mcp_server/ads/catalog.py)). Các câu đếm
khác nhau trên cả phạm vi mà vẫn quá 50 giây thì đi qua kế hoạch chia nhỏ ở trên.

### Kết quả trên LibreChat sau khi sửa

`scripts/test_librechat.py --only P01,P01b,P02,H01,H02` (`data/librechat_test/paging_heavy.json`):

| Câu | Trước | Sau |
|---|---|---|
| P01 top 500 ở Đức | 50 dòng, không xem tiếp được | "Dòng 1–50 trên tổng 818.952", 22,9 s |
| P01b "xem tiếp" | (không có) | Hạng 51–100, `offset=50`, **7,7 s** nhờ cache |
| P02 200 video ở Pháp | In 38/50 dòng | In đủ 20/20 dòng kèm link, mời "xem tiếp", 15,2 s |
| H01 nhà quảng cáo × chủ đề × vùng | 93 s, 7 lần gọi, 1 lần bị ngắt | **28,9 s, 1 lần gọi**, không lỗi |
| H02 nhà quảng cáo × độ dài × nhóm lượt hiển thị | 196 s, 3 lần bị ngắt, chỉ DE, cộng sai | **79 s**: 1 lần bị ngắt rồi gọi đúng 3 vùng theo `suggested_calls`; đủ DE/FR/ES; ghi rõ "không cộng được giữa các vùng" |

Cả 3 câu có kỳ vọng đều đúng tool và tham số. Mọi lời gọi đều khớp với truy vấn trực tiếp trên database.

Chạy lại toàn bộ bộ câu (`data/librechat_test/results_week04_paging.json`): **39/40 câu có kỳ vọng đúng tool và
tham số, 0 câu lỗi**, mọi lời gọi khớp database. Câu chấm sai là B02 ("Top 5 nhà quảng cáo trụ sở VN"): mô hình gọi
`limit=10` thay vì 5, nhưng vẫn trả lời đúng 5 nhà quảng cáo. H02 lần này chỉ mất 10,7 giây vì server đã nhớ câu
gộp vừa quá giờ ở lần chạy trước (báo lỗi ngay, không chạy lại 50 giây) và lấy kết quả từng vùng từ cache.

## SQL injection

Mentor yêu cầu nghiên cứu thêm. Rà lại cả tool lẫn tầng database:

- [x] **Tool không cho mô hình viết SQL.**
  - Thước đo, chiều nhóm và cách sắp xếp chỉ được chọn từ danh mục viết sẵn (`Literal`, `_choice`).
  - `Filters` từ chối trường lạ (`extra="forbid"`).
  - Mọi giá trị người dùng đi qua tham số `%s`. psycopg 3 gửi tham số tách khỏi câu lệnh, nên không chạy được
    nhiều câu lệnh trong một lần gọi.
  - Chuỗi `LIKE` được escape `%`, `_`, `\`.
  - Phần ghép vào chuỗi SQL chỉ lấy từ hằng số, ví dụ mã vùng trong `REGIONS`.
- [x] **Test `InjectionTest`.** Thử 5 chuỗi tấn công (`'); DROP TABLE …`, `' OR '1'='1`,
      `UNION SELECT … pg_shadow`, …) vào mọi trường, ở cả hai chế độ chia và không chia vùng:
      - Trường tự do (tên, chủ đề, nước, mã ID, đơn vị tài trợ): chuỗi chỉ nằm trong tham số, không xuất hiện
        trong câu SQL.
      - Trường chọn từ danh sách (vùng, định dạng, thước đo, chiều nhóm, sort, ngày, số): bị từ chối.
- [x] **Tầng database.** Trước đây MCP dùng `ads_user`, là chủ sở hữu bảng nên có quyền ghi cả 5 bảng.
      Chế độ chỉ đọc của transaction chỉ là một cài đặt: nếu có lỗi ghép chuỗi lọt qua, câu lệnh độc có thể tự
      tắt nó. Đã thêm role **`ads_reader`** ([06_mcp_reader.sql](../../db/migrations/06_mcp_reader.sql)):
      - Chỉ có `SELECT` trên đúng 5 bảng MCP đọc.
      - Mặc định transaction chỉ đọc, giới hạn 60 giây, tối đa 10 kết nối.
      - `ads-mcp` dùng role này qua `MCP_PGUSER` / `MCP_PGPASSWORD` trong `.env`.
      - Đã kiểm tra trong container: `DELETE` bị chặn bởi chế độ chỉ đọc. Khi tự tắt chế độ chỉ đọc thì
        `DELETE`, `TRUNCATE`, `CREATE TABLE` vẫn bị chặn (`InsufficientPrivilege`).
      - `data_info` báo `db_access = {db_user: ads_reader, read_only: true}`.

## Tách mã MCP

`mcp_server/ads_server.py` (1.026 dòng) được tách thành package [mcp_server/ads/](../../mcp_server/ads/).
`ads_server.py` giờ chỉ còn 64 dòng: tạo server, đăng ký 3 tool, chạy stdio/HTTP.

| File | Nội dung |
|---|---|
| `catalog.py` | Phạm vi, giới hạn, thước đo, chiều nhóm, `Filters` |
| `params.py` | Kiểm tra tham số |
| `queries.py` | Dựng SQL (hàm thuần): WHERE, thống kê, phân trang, chia vùng, `split_plan` |
| `db.py` | Chạy SQL chỉ đọc, timeout, cache, nhớ câu quá giờ, kiểm tra quyền |
| `tools.py` | `data_info`, `ads_stats`, `ads_lookup` |
| `instructions.py` | Hướng dẫn gửi kèm cho mô hình |

Unit test: 113/113 (thêm test phân trang, chia vùng, kế hoạch chia nhỏ, cache, nhớ câu quá giờ, injection).

## Chưa làm (hướng tiếp theo)

- **Chặn trước bằng `EXPLAIN`:** ước lượng chi phí của PostgreSQL không đáng tin với `COUNT(DISTINCT)`.
- **Bảng tính sẵn** cho các câu đếm nhà quảng cáo trên cả phạm vi (vẫn 50–80 giây). Phải sửa `facts.py`, và
  chỉ phủ được những tổ hợp biết trước.
- **Chạy nền với `job_id`** cho câu thật sự lâu: chưa rõ LibreChat hỗ trợ tốt đến đâu.
