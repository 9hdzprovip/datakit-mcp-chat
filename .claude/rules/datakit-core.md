---
paths:
  - "datakit/**"
  - "datasets/**"
  - "tests/test_datakit_*.py"
---

# Lõi datakit và dataset

- `datakit/` dùng chung cho mọi dataset: không chứa tên bảng/cột/measure/dimension hay giá trị của dataset nào,
  kể cả trong comment và ví dụ. Ví dụ viết chung chung (`<chiều thời gian>:month`). Mọi thứ riêng nằm trong
  `datasets/<tên>/`. Ép bằng máy: sửa `datakit/*.py` xong hook tự chạy `test_core_does_not_mention_thelook`.
- Dataset cần khả năng engine chưa có → làm theo skill `datakit-extend` (viết tổng quát + unit test + reconcile
  lại MỌI dataset), không chắp vá riêng cho một dataset.
- Việc datakit không đụng code ads (`mcp_server/`, `crawler/`, service `ads-mcp`). Hook bắt duyệt khi sửa ở đó.
- Mô hình chat không viết SQL: chỉ chọn measure/dimension/filter có trong `model.yaml`; giá trị đi qua tham số.
- Định nghĩa nghiệp vụ (measure có điều kiện, mốc thời gian, cộng/không cộng tiền tệ) là quyết định của người
  dùng: hỏi, rồi ghi vào `datasets/<tên>/status.md`.
