# Tiến độ tuần 3

Cập nhật ngày 18/11/2026. Nhánh `feat/week03-flexible-tools`.

## Mục tiêu

Theo góp ý của mentor sau báo cáo tuần 2:

1. **Tool linh hoạt hơn.** 7 tool hiện tại bám đúng 15 câu Q01–Q15, nên nhiều câu khác không trả lời được:
   tra theo tên nhà quảng cáo, nhà quảng cáo theo nước đăng ký, creative chạy ở cả 3 vùng, thống kê theo
   tuần, lọc kết hợp nhiều điều kiện.
2. **Không dùng bảng tổng hợp `agg_*`**: mỗi kiểu câu hỏi mới lại phải thêm một bảng.
   **Không dùng `run_query(sql)`**: mô hình vẫn có thể viết SQL sai.
3. **Truy vấn đủ nhanh** khi đọc dữ liệu chi tiết. Mentor gợi ý partition theo ngày.
4. **Giao diện chat**: đổi model ngay trong một cuộc chat và có hướng dẫn cho người dùng, hai việc
   LibreChat chưa làm được theo cách đang dùng.

## Việc cần làm

### Phần A: tool MCP

- [x] Đo thời gian truy vấn trên bảng gốc và đánh giá phương án partition theo ngày (xem bên dưới).
- [x] Thiết kế 3 tool chia theo kiểu kết quả: `data_info`, `ads_stats`, `ads_lookup`.
- [x] Viết bảng phẳng `ad_facts`, chia partition theo vùng:
      [05_facts.sql](../../db/migrations/05_facts.sql), [crawler/facts.py](../../crawler/facts.py);
      nối vào `crawl.py` (`--load-snapshot` tự dựng, thêm cờ `--refresh-facts`).
- [x] Viết lại [mcp_server/ads_server.py](../../mcp_server/ads_server.py) và hướng dẫn cho mô hình
      (sửa các lỗi ghi trong [librechat-test.md](../week02/librechat-test.md)).
- [x] Viết lại unit test (59 test, không cần database) và script đối chiếu
      [check_facts.py](../../scripts/check_facts.py).
- [x] Dựng `ad_facts` trên dữ liệu đủ (crawl 11): 45.509.962 dòng, khoảng 22 phút, 7 GB dữ liệu và 11 GB kèm index.
- [x] Chạy `check_facts.py`: 42/43 phép khớp `agg_*`. Phép còn lại (số nhà quảng cáo theo từng vùng)
      không lệch số mà vượt giới hạn 50 giây của tool (đo lại 18/11: 21–22 giây, khớp số). Trung vị 3,9 giây; câu theo một vùng 0,6–4 giây, câu toàn phạm vi 8–33 giây.
- [x] Build lại container `ads-mcp`; agent test cập nhật tự động. Agent `DAC Ads` của tài khoản chính
      phải chọn lại 3 tool trong Agent Builder.
- [x] Thử 40 câu trên LibreChat: đúng tool 35/35, khớp database, không số bịa, trung vị 12 giây/câu
      ([librechat-test.md](librechat-test.md)).
- [x] Đo lại câu chậm nhất (số nhà quảng cáo theo từng vùng) và thử cách tăng tốc. Quyết định giữ nguyên
      `ad_facts`, không thu nhỏ bảng (xem "Kết quả đo: câu đếm nhà quảng cáo" bên dưới).
- [ ] Nếu cần nhanh hơn: chỉnh cấu hình PostgreSQL (`shared_buffers`; cần tài khoản admin), hoặc đếm sẵn
      vài câu nóng làm bộ nhớ đệm phía sau `ads_stats` (hỏi mentor).
- [ ] Đo thêm phương án partition phụ theo `first_shown` (gợi ý của mentor), giữ nếu nhanh hơn.
- [ ] Tạo tài khoản PostgreSQL chỉ có quyền `SELECT` cho MCP (cần tài khoản admin).
- [ ] Bỏ bước tính `agg_*` khỏi crawler khi tool mới đã khớp số.
- [ ] Viết [tool-design.md](tool-design.md): thiết kế 3 tool, bảng đo trước/sau, lý do chọn partition.

### Phần B: giao diện chat

LibreChat giữ nguyên (cổng 3080). Thêm app chat riêng bằng Streamlit ([chat_app/](../../chat_app/), cổng 8501),
nhánh `feat/week03-chat-app`.

- [x] Gọi model kiểu OpenAI (DeepSeek, OpenRouter) và MCP `dac-ads` qua Streamable HTTP. Lịch sử chat dùng
      chung cho mọi model nên **đổi model giữa chừng vẫn giữ ngữ cảnh**: đã thử DeepSeek trả lời "Top 3 ở Đức",
      đổi sang Nemotron hỏi "Còn ở Pháp thì sao?" thì gọi đúng tool cho FR.
- [x] Giao diện kiểu app chat: nút chọn model dưới ô nhập, câu hỏi dạng bong bóng, mỗi câu trả lời có ô xem
      tool đã gọi (tham số, dữ liệu gốc), tên model và thời gian.
- [x] Thanh bên: lịch sử chat theo ngày (mở lại, xóa), **dự án** gom chat như thư mục. Hướng dẫn riêng của dự án
      được gửi kèm cho model: thử dự án "chỉ phân tích DE" thì câu "top 5 chủ đề?" tự trả lời cho Đức.
- [x] Trang hướng dẫn: dữ liệu có gì, câu hỏi mẫu, cách đọc số, những gì không hỏi được, chọn model.
- [ ] Chưa có đăng nhập: mọi người mở app trên máy dùng chung lịch sử. Cần làm nếu triển khai cho nhiều người.
- [ ] Chạy app trong Docker Compose (thêm service cạnh `ads-mcp`).
- [ ] Script thử tự động cho app (dùng lại bộ câu của `test_librechat.py`, gọi thẳng `chat_app/llm.py`).

### Báo cáo

- [ ] Chạy lại bộ câu hỏi (32 câu cũ + câu mới), so với lần 12/11.
- [ ] Cập nhật README, CLAUDE.md và báo cáo tuần 3 cho mentor.

## Kết quả đo: partition theo ngày

Đo trên PostgreSQL 18 máy công ty, 45.509.962 bản ghi vùng, chỉ đọc.

| Câu hỏi | Mặc định | Tăng worker song song lên 8 |
|---|---|---|
| Creative mới tuần 25–31/10 (lọc `first_shown`, có index) | 0,0 s | – |
| Creative mới ngày 01–31/10 tại FR theo ngày | 0,2 s | – |
| Q06: DE theo định dạng (JOIN `creatives` 9,8 GB) | 29 s | 17,6 s |
| Creative mới tuần 25–31/10 tại DE theo định dạng (JOIN) | 21,5 s | 12,5 s |
| Đang chạy ngày 31/10 tại DE theo định dạng (JOIN) | 29,3 s | – |
| Q01: số nhà quảng cáo khác nhau, toàn phạm vi | 100 s | 73,5 s |

Phân bố `first_shown` (năm/tháng ghi nhận lần đầu) của các bản ghi:

| Ghi nhận lần đầu | Số bản ghi | Tỷ lệ |
|---|---|---|
| 2023 | 15.958.434 | 35% |
| 2024 | 8.312.388 | 18% |
| 2025 | 7.751.107 | 17% |
| 01–09/2026 | 10.292.360 | 23% |
| 10/2026 | 3.195.673 | 7% |

Kết luận:

- Mọi bản ghi trong database đều chạy trong tháng 10, nhưng 93% bắt đầu từ trước đó. Câu hỏi "đang chạy
  trong tuần/ngày X" vẫn khớp 70–93% dữ liệu, nên partition theo ngày gần như không bỏ qua được partition nào.
- Câu hỏi "creative mới trong tuần/ngày X" đã nhanh sẵn nhờ index `(region_code, first_shown)`.
- Chỗ chậm thật là **JOIN với bảng `creatives`** và **đếm ID khác nhau trên toàn phạm vi**. Vì vậy hướng xử lý
  là bảng phẳng `ad_facts`: mỗi dòng có sẵn thuộc tính creative và nhà quảng cáo, nên không phải JOIN.
- Partition theo ngày có ích khi database chứa nhiều tháng và người dùng hỏi theo một tháng cụ thể.
  Khi đó nên chia theo kỳ crawl. Vẫn đo thêm phương án mentor gợi ý trên `ad_facts` để có số so sánh.

## Kết quả đo: câu đếm nhà quảng cáo

Đo ngày 18/11 trên máy công ty, câu `ads_stats(measure="advertisers", group_by=["region"])`, đã có sẵn
8 worker song song, `work_mem = 128MB` và đếm bằng `SELECT DISTINCT` trong subquery. Chỉ đổi thiết lập
trong phiên, không sửa bảng. Mọi lần chạy đều ra cùng số: DE 818.952, FR 706.882, ES 690.874.

| Cách chạy | Lần 1 | Lần 2 |
|---|---|---|
| Hiện tại | 21,9 s | 21,0 s |
| Gộp riêng từng partition (`enable_partitionwise_aggregate`) | 21,5 s | 22,0 s |
| Ép dùng index (`enable_seqscan = off`) | 42,7 s | 42,6 s |
| Cả hai | 46,5 s | 49,2 s |

`EXPLAIN ANALYZE` cho thấy thời gian chia đều cho ba bước: khoảng 7 giây đọc 7 GB từ ổ đĩa, khoảng 9 giây
sắp xếp 2,2 triệu cặp (vùng, nhà quảng cáo), khoảng 5 giây gộp kết quả từ các worker. Lần chạy thứ hai không
nhanh hơn nên dữ liệu không nằm vừa trong bộ nhớ đệm, lần nào cũng đọc lại từ đĩa.

Kết luận:

- Chỉnh thiết lập không giúp được nữa; dùng index chậm gấp đôi.
- Giữ nguyên: 21 giây chấp nhận được cho một câu trên toàn phạm vi; câu theo một vùng vẫn 0,6–4 giây.
- Không làm "mã số thay chuỗi": phải sửa nhiều chỗ mà chỉ bớt được phần đọc đĩa. Đây cũng là việc database
  lưu theo cột (DuckDB, ClickHouse) tự làm.
- Không làm cờ dòng đại diện cho nhà quảng cáo: bỏ được bước sắp xếp nhưng vẫn đọc 7 GB, ước khoảng 8–10 giây.
- Nếu cần nhanh hẳn: thêm bảng nhỏ (nhà quảng cáo, vùng), khoảng 2,2 triệu dòng, dùng chung cho mọi câu chỉ
  về nhà quảng cáo và cho `ads_lookup`. Câu nhà quảng cáo có lọc theo thuộc tính creative vẫn đọc `ad_facts`.

## Thiết kế tool

| Tool | Trả về | Dùng khi |
|---|---|---|
| `data_info` | Lượt crawl gần nhất, phạm vi, danh mục thước đo/chiều nhóm/bộ lọc, những gì dữ liệu không có | Hỏi dữ liệu mới đến đâu, hỏi được những gì |
| `ads_stats` | Số đếm, phân bố, xếp hạng, chuỗi theo ngày/tuần/tháng; mỗi dòng có tỷ lệ % | Mọi câu "bao nhiêu", "top", "phân bố", "tỷ lệ", "so sánh vùng" |
| `ads_lookup` | Thông tin nhà quảng cáo theo tên; danh sách creative kèm link | Câu có tên riêng, "cho xem vài quảng cáo" |

`ads_stats` ghép từ 3 phần: **measure** (đếm gì) × **group_by** (nhóm theo gì, tối đa 2 chiều) × **filters**
(lọc gì). Mô hình chỉ chọn trong danh sách cố định; code ghép SQL viết sẵn, giá trị luôn truyền bằng tham số.
Khoảng 40 kiểu câu hỏi chỉ là tổ hợp của 5 thước đo, 19 chiều nhóm và 22 bộ lọc, nên có câu hỏi mới thường
chỉ cần thêm một mục vào danh mục, không cần thêm tool.

Một số câu dễ hiểu sai được giữ, kèm ghi chú trong kết quả:

- "Đang chạy ngày X": chỉ là con số tối đa, vì nguồn chỉ có mốc ghi nhận đầu và cuối.
- Khoảng ngày ngoài tháng 10: chỉ gồm creative còn chạy trong tháng 10.

Không làm phép cộng lượt hiển thị, vì mỗi bản ghi có kỳ thống kê khác nhau. Câu "ai nhiều lượt hiển thị
nhất" được trả lời bằng số creative đạt ít nhất 100.000 lượt.

## Câu hỏi cho mentor

- Câu hỏi về ngày ngoài tháng 10: trả số kèm ghi chú (cách đang làm) hay từ chối hẳn?
- Có dự định nạp thêm tháng khác không? Nếu có, nên partition theo kỳ crawl.
- Giao diện: tự viết app chat riêng hay tiếp tục cấu hình LibreChat?
- Câu toàn phạm vi mất 8–33 giây trên PostgreSQL. Có cần nhanh hơn không? Nếu có: thêm bảng nhỏ cho nhà quảng cáo,
  hay cân nhắc database lưu theo cột (DuckDB, ClickHouse)?
