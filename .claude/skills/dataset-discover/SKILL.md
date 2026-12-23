---
name: dataset-discover
description: Tìm những câu hỏi thực tế mà chatbot datakit của một dataset CHƯA trả lời được, phân loại nguyên nhân (thiếu khai báo model / thiếu khả năng engine / dữ liệu không có) và đề xuất cách lấp — khả năng engine mới chỉ làm sau khi người dùng duyệt. Dùng sau bước 7 của /dataset-onboard, khi người dùng hỏi "chatbot còn thiếu gì", "dataset này cần tool gì", hoặc gõ /dataset-discover <tên>.
---

# Tìm lỗ hổng của chatbot một dataset

Đầu vào: `<tên>` (dataset đã nạp và có MCP server chạy). Mục tiêu: biết chatbot chưa trả lời được những câu nào người
dùng thật sẽ hỏi, vì sao, và lấp bằng cách CHUNG (engine dùng cho mọi dataset) hoặc khai báo trong `model.yaml`.
Không bao giờ viết code/SQL riêng cho một dataset.

## 1. Câu hỏi của người dùng (agent user-questions)

Nguồn câu hỏi, dùng cái có:
- **Câu tự sinh** (dataset mới, chưa có người dùng): giao agent `user-questions` ("viết 30 câu hỏi cho <tên>"). Agent
  chỉ đọc profile nguồn, không đọc model, để câu hỏi không chiều theo thứ chatbot đã làm được.
- **Câu thật** (đã chạy một thời gian): câu người dùng hỏi trong LibreChat mà chatbot trả lời "không có"/hỏi lại/
  bị chê. Chưa có công cụ trích tự động (để sau); có thể dán tay vào cùng định dạng file JSON.

Kết quả: `data/datakit/discover/<tên>_questions.json` (`id`, `q`, `kind`, `why`).

## 2. Dịch từng câu sang lời gọi tool (tự làm)

Đọc `datasets/<tên>/model.yaml` và `describe` của server. Với mỗi câu, viết lời gọi `query`/`records`/`values`/
`describe` mà một mô hình chat giỏi sẽ dùng, đúng nghĩa câu hỏi (không đổi câu cho vừa tool). Không dịch được thì
ghi lý do và xếp loại ngay ở bước 3. Ghi các lời gọi vào `data/datakit/discover/<tên>_cases.json`:

```json
[{"id": "D01", "q": "...", "tool": "query", "args": {"measures": ["..."], "group_by": ["..."]}}]
```

Rồi gọi thật (không tốn token mô hình):
```
.\.venv\Scripts\python.exe -m scripts.ops.mcp_smoke --server <tên> --cases data/datakit/discover/<tên>_cases.json --output data/datakit/discover/<tên>_calls.json
```
Đọc output từng lời gọi: có lỗi? số có trả lời đúng câu hỏi không (vd. hỏi "tăng bao nhiêu %" mà tool chỉ trả hai
con số để mô hình tự tính)?

## 3. Phân loại

| Loại | Nghĩa | Cách lấp |
|---|---|---|
| A. Trả lời được | Lời gọi chạy, số trả lời thẳng câu hỏi | — |
| A*. Được nhưng mô hình phải tự tính | Ghép/chia/trừ trên kết quả (vd. % tăng giữa hai kỳ) | Ghi lại; nhiều câu cùng kiểu → coi như loại C |
| B. Thiếu khai báo model | Dữ liệu đã nạp/có ở nguồn nhưng thiếu measure, dimension, grain, synonym | Sửa `model.yaml` (đổi định nghĩa đã duyệt → hỏi) |
| C. Thiếu khả năng engine | Kiểu phân tích 4 tool không biểu diễn được (so sánh hai kỳ, trung vị, xếp hạng trong nhóm...) | Đề xuất khả năng CHUNG → DỪNG HỎI |
| D. Dữ liệu không có | Nguồn không có thông tin đó | Thêm vào `not_available` nếu chưa có |

Xếp loại C chỉ khi đã chắc 4 tool hiện có không làm được (kể cả ghép 2 lời gọi). Gom loại C theo khả năng còn thiếu.

## 4. Báo cáo → DỪNG HỎI

Ghi `datasets/<tên>/discovery.md` (tiếng Việt, commit):
- Ngày, nguồn câu hỏi (tự sinh/thật), số câu theo loại A/A*/B/C/D.
- Bảng mọi câu: id, câu hỏi, loại, lời gọi (rút gọn), ghi chú.
- **Khả năng engine còn thiếu** (loại C), mỗi mục: tên chung (không nhắc tên bảng/cột), số câu cần nó + câu ví dụ,
  dataset khác nào cũng hưởng lợi, cú pháp đề xuất trong `model.yaml`/tham số tool, ước lượng công.
- Sửa model đề xuất (loại B), mục `not_available` thêm (loại D).

Số câu theo loại KHÔNG đếm tay: viết bảng từng câu (mục `## Từng câu`, cột `Loại`; câu hai loại ghi `C + D`, tính
vào loại đầu) rồi chạy `.\.venv\Scripts\python.exe -m scripts.ops.discovery_count <tên>` và chép số vào bảng tổng hợp.
Test `tests/test_repo/test_discovery_count.py` báo lỗi nếu hai bảng lệch. Số "trước → sau" ở mục sau khi lấp cũng đếm lại
bằng cách này.

Hỏi người dùng (AskUserQuestion): làm khả năng engine nào (multiSelect; ưu tiên cái nhiều câu cần và nhiều dataset
dùng), có sửa model như đề xuất không. KHÔNG sửa `datakit/` trước khi được duyệt.

## 5. Lấp lỗ hổng đã duyệt

- Loại B, D: sửa `datasets/<tên>/model.yaml`, `datakit check`, build lại service (`/local-deploy <tên>-mcp`).
- Loại C: skill `datakit-extend` cho từng khả năng (test trước, đối chiếu MỌI dataset).
- Chạy lại bước 2 với các câu liên quan: phải lên loại A. Cập nhật bảng trong `discovery.md` (giữ cột "trước").

## 6. Ghi lại

- `datasets/<tên>/status.md`: một dòng (ngày, A/A*/B/C/D trước → sau, khả năng đã thêm).
- `docs/<tuần>/progress.md`: một đoạn.
- Câu đã dùng để tìm và sửa lỗ hổng có thể chép vào bộ `main` của `questions.yaml` (kèm `answer_sql`), KHÔNG vào
  `holdout` (luật `.claude/rules/eval-integrity.md`).

## Không làm

- Không sửa lõi chỉ vì một câu lẻ: một câu loại C → ghi `not_available` hoặc "để sau" là đủ.
- Không thêm câu vào hướng dẫn cho mô hình để chữa riêng một câu hỏi.
- Không gửi câu hỏi/dữ liệu ra dịch vụ ngoài.
