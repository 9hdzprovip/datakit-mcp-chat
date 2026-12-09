---
name: mcp-tool
description: Thêm hoặc sửa một tool MCP (server ads trong mcp_server/, hoặc tool chung của datakit) từ thiết kế tới chạy thật trên LibreChat — tham số, SQL, test, đo thời gian, hướng dẫn cho mô hình, deploy, kiểm. Dùng khi người dùng muốn "thêm tool", "tool trả sai/chậm", "mô hình gọi tool sai", hoặc gõ /mcp-tool <mô tả>.
---

# Thêm/sửa tool MCP

Hai server, cùng nguyên tắc:

| | Server ads (`dac-ads`) | datakit (mọi dataset) |
|---|---|---|
| Code | `mcp_server/ads/` (catalog, params, queries, db, tools, instructions); `ads_server.py` chỉ đăng ký | `datakit/` (compiler, tools, instructions) |
| Test | `tests/test_ads_server.py`, patch `mcp_server.ads.db.run` | `tests/test_datakit_*.py` |
| Luật thêm | hook hỏi duyệt khi sửa `mcp_server/` | rule `datakit-core`; đổi lõi thì theo skill `datakit-extend` |

## 1. Viết ra trước khi code (→ DỪNG HỎI nếu thêm tool mới)

- Câu hỏi nào của người dùng hiện KHÔNG trả lời được / trả lời sai? Lấy từ eval hoặc hội thoại thật, ghi 2–3 ví dụ.
- Sửa tham số của tool có sẵn được không? Ưu tiên vậy: thêm tool làm mô hình dễ chọn nhầm (ads 3 tool, datakit 4).
- Tham số chỉ nhận giá trị trong danh mục (Literal/enum), không nhận SQL hay tên cột tự do; giá trị đi qua tham số
  SQL (`%s`), không ghép chuỗi.
- Kết quả: có trang (`offset`, `has_more`), có `notes` giải thích cách đọc số (không cộng các nhóm chồng nhau...),
  lỗi nói rõ cách sửa ("chọn một trong [...]").

## 2. Test trước, rồi code

- Unit test cho: tham số hợp lệ → SQL đúng hình dạng; tham số sai → lỗi rõ; chống injection; phân trang.
  Không cần DB (patch `run`), CI chạy được.
- `.\.venv\Scripts\python.exe -m unittest discover -s tests`

## 3. Đo trên dữ liệu thật

- Ads: `scripts/check_facts.py` (so với bảng tổng hợp), `scripts/bench_split.py` (câu nặng, chọn `AUTO_SPLIT`);
  câu > 50 s → thêm vào `KNOWN_HEAVY` để trả kế hoạch chia phần thay vì chạy.
- datakit: `python -m datakit reconcile <tên>` cho MỌI dataset (SQL tay độc lập, có giới hạn thời gian).
- Ghi thời gian trước/sau.

## 4. Hướng dẫn cho mô hình

Sửa mô tả tool / `instructions.py` ở mức tổng quát (cách dùng tham số, cách đọc kết quả). KHÔNG thêm câu dành cho
một câu test (rule `eval-integrity`).

## 5. Deploy và kiểm tool

- Skill `local-deploy` (build service, restart LibreChat, 4 phép kiểm).
- Giao agent `mcp-tester` (truyền server + tool vừa sửa): nó gọi thật các trường hợp thường/biên/sai và báo lỗi,
  thời gian, lời báo lỗi có dùng được không.

## 6. Đo chất lượng trả lời

Ads: `scripts/test_librechat.py --set main` rồi `--set holdout`; datakit: skill `dataset-eval`. Báo điểm trước/sau;
câu holdout đã dùng để sửa thì chuyển sang main.

## 7. Ghi lại

`docs/<tuần>/progress.md`: nhu cầu, thiết kế, test, số đo trước/sau.
