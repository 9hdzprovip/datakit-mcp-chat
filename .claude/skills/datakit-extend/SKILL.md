---
name: datakit-extend
description: Thêm khả năng mới cho lõi datakit (compiler, load, tools, profile, spec) khi một dataset cần thứ engine chưa có, vd. khóa nhiều cột, kiểu tổng hợp mới, kiểu lọc mới. Dùng khi /dataset-onboard dừng vì "engine không hỗ trợ", hoặc người dùng gõ /datakit-extend <mô tả>.
---

# Mở rộng lõi datakit (tổng quát, không chắp vá)

Đầu vào: mô tả nhu cầu + dataset đang cần nó. Lõi `datakit/` dùng cho MỌI dataset: thay đổi phải đúng với mọi
dataset, không chỉ cái đang làm. Đọc `.claude/rules/datakit-core.md` trước.

## 1. Thiết kế (→ DỪNG HỎI nếu đổi hợp đồng)

- Viết ra: nhu cầu là gì ở dạng tổng quát (vd. "khóa chính nhiều cột", không phải "bảng weekly_spend cần
  advertiser_id + tuần"); những phần nào của lõi bị ảnh hưởng (spec → load → compiler → tools → instructions →
  profile); cú pháp mới trong `model.yaml` (phải tương thích ngược: model cũ không đổi gì vẫn chạy).
- Giới hạn đặt ra (vd. "quan hệ chỉ trỏ tới entity khóa một cột") → báo lỗi rõ ở `spec.py`, không im lặng sai.
- Nếu đổi nghĩa của thứ đang có (kết quả số của dataset cũ có thể khác) → hỏi người dùng trước khi làm.

## 2. Viết test trước, rồi code

- Unit test trong `tests/test_datakit_*.py` bằng model giả viết trong test (không dùng tên bảng/cột của dataset
  thật). Phủ: cú pháp mới hợp lệ, cú pháp sai báo lỗi gì, SQL sinh ra đúng hình dạng.
- Test phải chạy không cần DB/BigQuery/khóa API (CI chạy chúng).
- Code: comment và thông báo tiếng Việt; ví dụ trong docstring viết chung (`<entity>.<cột>`). Hook tự chạy test rò
  tên dataset sau mỗi lần sửa `datakit/*.py`; bị chặn thì sửa cho chung chung, đừng lách.

## 3. Kiểm trên MỌI dataset đã có

```
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe -m datakit check <tên>        # mỗi dataset trong datasets/
.\.venv\Scripts\python.exe -m datakit reconcile <tên>    # mỗi dataset đã nạp
```
Reconcile của dataset cũ phải giữ nguyên số câu khớp. Đổi `load.py` (DDL, khóa): dataset cũ có cần `load --replace`
không — nếu cần thì nói với người dùng, đừng tự nạp lại bảng lớn.

Thêm ít nhất 1 câu vào `reconcile.yaml` của dataset đang cần (SQL tay viết độc lập, có thể giao agent
`reconcile-writer`) để chứng minh khả năng mới cho số đúng trên dữ liệu thật.

## 4. Ghi lại

- `.claude/skills/dataset-onboard/model-guide.md`: cú pháp mới + một ví dụ chung.
- `datasets/<tên>/status.md`: khả năng mới dùng ở đâu.
- `docs/<tuần>/progress.md`: một đoạn (nhu cầu, thiết kế, test, kết quả reconcile mọi dataset).
- Container MCP đang chạy dùng code cũ: `docker compose --profile chat up -d --build <các service datakit>`.
