# Chi phí BigQuery

Nguồn ads ~73 GB mỗi lần quét, không partition: lọc theo vùng/ngày KHÔNG giảm byte quét. Project là BigQuery
Sandbox (billing `bigquery-learning-513215`).

- Miễn phí: metadata (`get_table`, `list_tables`), dry run, `tabledata.list` (`python -m datakit profile|estimate|snapshot`
  với bảng không có `where`).
- Tính tiền: mọi query thật. Chỉ chạy sau khi đã dry run/`estimate`, báo người dùng số GB, và người dùng đồng ý
  rõ ràng trong cuộc trò chuyện này. Luôn đặt `maximum_bytes_billed` (datakit lấy từ `source.yaml`).
- Được duyệt một lần không có nghĩa là được duyệt mãi: mỗi lệnh tính tiền hỏi lại.
- Ép bằng máy: hook `.claude/hooks/guard.py` bắt người bấm duyệt mọi lệnh có `--execute` hoặc `bq query`
  (trừ `--dry_run`). Đừng tìm cách lách hook (đổi tên cờ, gọi API trực tiếp trong script).
