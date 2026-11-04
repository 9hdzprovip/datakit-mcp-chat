# Kết quả kiểm chứng tuần 1

Ngày 04/11/2026; DE/FR/ES, khoảng ngày đầu–cuối giao với 01–31/10/2026.
Nguồn được đọc một lần vào bảng tạm, 15 câu hỏi và kiểm tra khóa dùng cùng snapshot.

| Chỉ số | Kết quả |
|---|---:|
| Nhà quảng cáo khác nhau | 1.151.187 |
| Creative khác nhau | 35.698.569 |
| Bản ghi vùng | 43.509.957 |
| Creative tại DE | 20.215.697 |
| Creative tại FR | 12.719.259 |
| Creative tại ES | 10.575.001 |
| Thiếu ID / trùng khóa creative–region | 0 / 0 |
| Creative có nhiều advertiser | 0 |
| Advertiser có nhiều bộ tên/vị trí/trạng thái | 0 |
| Bản ghi thiếu cận dưới / thiếu cận trên | 6.052.368 / 6.052.368 |
| Cận âm / cận dưới lớn hơn cận trên | 0 / 0 |

Một creative có thể xuất hiện ở nhiều nước, nên không cộng các nước để tính tổng creative.
NULL ở hai cận được giữ nguyên, không thay bằng 0.

## Kết luận

- 15/15 SQL đã chạy lấy kết quả thật; 11/11 phép đối chiếu tổng và quan hệ bao hàm đạt.
- Khóa `(creative_id, region_code)` và quan hệ creative → advertiser phù hợp trong snapshot này. Kiểm tra lại sau mỗi crawl.
- Tổng bytes billed: 70.507.298.816 bytes (70,51 GB), dưới giới hạn 80 GB; bảng tạm đã xóa.
- Ngày lỗi ngoài phạm vi đã lọc chưa được đếm. Chưa nạp/đối chiếu PostgreSQL; đây là việc tuần 2.
- Phạm vi đầy đủ có 43,5 triệu dòng vùng; bắt đầu crawler bằng một mẫu nhỏ trước khi nạp toàn phạm vi.

## Bằng chứng

- Kết quả chi tiết lưu cục bộ trong `artifacts/week01/`, không commit: `source-verification.json` (xem nhanh) và `source-verification.full.json.gz` (đầy đủ).
- Bản nén giữ toàn bộ kết quả, gồm 109.424 nhóm đơn vị tài trợ ở Q09; tài liệu này là bản tóm tắt để review trong PR.
- [SQL kiểm tra chất lượng](../../sql/source_quality.sql) và [script kiểm chứng](../../scripts/verify_source.py).

Script mặc định chỉ dry run; `--execute` mới chạy thật. Báo cáo cũ được bảo vệ khỏi ghi đè.
Các kiểm tra trên xác nhận số liệu nhất quán trong BigQuery; khi có dữ liệu local cần đối chiếu lại.
