# Tiến độ tuần 3

Cập nhật ngày 19/11/2026. Báo cáo tóm tắt cho mentor: [report.md](report.md).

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
- [x] Chạy `check_facts.py`: 16/11 được 42/43 phép khớp `agg_*` (số nhà quảng cáo theo từng vùng vượt giới hạn
      50 giây của tool). Chạy lại 18/11: 43/43 khớp, trung vị 5,2 giây, chậm nhất 22,8 giây.
- [x] Build lại container `ads-mcp`; agent test cập nhật tự động. Agent `DAC Ads` của tài khoản chính
      phải chọn lại 3 tool trong Agent Builder.
- [x] Thử 40 câu trên LibreChat: đúng tool 35/35, khớp database, không số bịa, trung vị 12 giây/câu
      ([librechat-test.md](librechat-test.md)).
- [x] Đo lại câu chậm nhất (số nhà quảng cáo theo từng vùng) và thử cách tăng tốc. Quyết định giữ nguyên
      `ad_facts`, không thu nhỏ bảng ([tool-design.md](tool-design.md), mục 4).
- [ ] Nếu cần nhanh hơn: chỉnh cấu hình PostgreSQL (`shared_buffers`; cần tài khoản admin), hoặc đếm sẵn
      vài câu nóng làm bộ nhớ đệm phía sau `ads_stats` (hỏi mentor).
- [x] Đo thêm phương án partition phụ theo `first_shown` (gợi ý của mentor) trên DE. Câu "creative mới" nhanh hơn
      3–10 lần (từ 0,8–2,5 giây còn 0,1–0,9 giây). Các câu khác, gồm cả các câu chậm nhất, không đổi. Không áp dụng
      ([tool-design.md](tool-design.md), mục 3; [bench_subpartition.py](../../scripts/bench_subpartition.py)).
- [ ] Tạo tài khoản PostgreSQL chỉ có quyền `SELECT` cho MCP (cần tài khoản admin).
- [x] Bỏ bước tính `agg_*` khỏi crawler: `--load-snapshot` chỉ dựng `ad_facts`; `agg_*` chỉ còn tính khi chạy
      `--refresh-aggregates` để đối chiếu.
- [x] Viết [tool-design.md](tool-design.md): thiết kế 3 tool, bảng đo trước/sau, lý do chọn partition.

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
- [x] Script thử tự động cho app [test_chat_app.py](../../scripts/test_chat_app.py): dùng lại bộ câu và cách chấm
      của `test_librechat.py`, gọi thẳng `chat_app/llm.py` và MCP; `--save-chats` lưu từng câu thành cuộc chat để
      xem trên app.

### Báo cáo

- [x] Chạy lại bộ câu hỏi (32 câu cũ + 8 câu mới) trên app chat ngày 19/11: đúng tool 35/35, khớp database
      46/46 lần gọi, 1 số chép sai (Q03), trung vị 11 giây/câu ([chat-app-test.md](chat-app-test.md)).
- [x] Cập nhật README, CLAUDE.md và viết [báo cáo tuần 3](report.md).

## Thiết kế và số đo

Thiết kế 3 tool, bảng `ad_facts`, lý do partition theo vùng, số đo trước/sau và các phương án đã
cân nhắc: [tool-design.md](tool-design.md).

## Câu hỏi cho mentor

- Câu hỏi về ngày ngoài tháng 10: trả số kèm ghi chú (cách đang làm) hay từ chối hẳn?
- Có dự định nạp thêm tháng khác không? Nếu có, nên partition theo kỳ crawl.
- Giao diện: tự viết app chat riêng hay tiếp tục cấu hình LibreChat?
- Câu toàn phạm vi mất khoảng 9–23 giây trên PostgreSQL. Có cần nhanh hơn không? Nếu có: thêm bảng nhỏ cho nhà quảng cáo,
  hay cân nhắc database lưu theo cột (DuckDB, ClickHouse)?
