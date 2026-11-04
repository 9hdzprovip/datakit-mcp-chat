# Phạm vi crawl v1

Đã chọn ngày 04/11/2026 theo yêu cầu tự chốt phạm vi khảo sát, không chờ xác nhận mentor.

| Nội dung | Phạm vi v1 |
|---|---|
| Nguồn | `bigquery-public-data.google_ads_transparency_center.creative_stats` |
| Vùng hiển thị | DE, FR, ES trong cùng một lượt crawl; có thể xem riêng DE khi khảo sát mẫu |
| Thời gian | 01–31/10/2026, bao gồm hai ngày biên |
| Cách chọn | Khoảng `first_shown`–`last_shown` tại vùng giao với tháng 10: `first_shown <= 2026-10-31` và `last_shown >= 2026-10-01` |
| Đích | `advertisers`, `creatives`, `creative_regions`; log vào `crawl_log` |
| Trường lấy | ID/thông tin advertiser, thuộc tính creative, ngày/kỳ thống kê và hai cận theo vùng |
| Tạm hoãn | `removed_creative_stats`, thống kê surface, chi tiết đối tượng |
| Bytes quét dự kiến | 73.352.840.341 bytes, khoảng 73,35 GB (68,31 GiB) theo dry run SQL lấy 19 cột |
| Giới hạn dự kiến | `maximum_bytes_billed = 80000000000`; dry run lại trước mỗi lần chạy thật, vượt giới hạn thì dừng |
| Số dòng vùng trong phạm vi | 43.509.957, tương ứng 35.698.569 creative và 1.151.187 advertiser; chưa đo dung lượng local |

## Căn cứ chọn tháng 10

Tháng gần nhất đã kết thúc, thuận tiện khảo sát theo tháng và thử refresh sau đó.
Trong preview 1.000 creative có 4.067 bản ghi vùng; 229 bản ghi DE/FR/ES có khoảng ngày giao tháng 10.
Đây là mẫu không ngẫu nhiên, không dùng để suy ra tổng số dòng sẽ crawl.

Dry run tháng 9 và tháng 10, với DE hoặc DE/FR/ES, đều cho cùng bytes quét.
Bảng hiện không có phân vùng theo thời gian hoặc khoảng số; không chia từng nước/tháng chỉ để kỳ vọng giảm bytes.

- SQL: [source_scope.sql](../../sql/source_scope.sql), tham số `regions`, `start_date`, `end_date`.
- Chi tiết dry run lưu cục bộ ở `artifacts/week01/scope-estimate.json`. Chạy lại: `.\.venv\Scripts\python.exe scripts/estimate_scope.py`.
- Đã kiểm tra khóa và chạy 15 câu SQL trên cùng snapshot: [kết quả kiểm chứng](verification-results.md).
- Việc tiếp theo: triển khai crawler pilot bằng mẫu nhỏ, đếm và ghi log ngày lỗi trước khi lọc/nạp; đối chiếu local trước khi nạp đầy đủ.

Kết quả local chỉ đại diện cho phần đã crawl. Khoảng ngày giao tháng không chứng minh quảng cáo chạy mỗi ngày;
hai cận lượt hiển thị vẫn thuộc kỳ thống kê của nguồn, không tự trở thành số liệu riêng tháng 10.
Đã chạy kiểm chứng bằng 14 cột cần cho câu hỏi/kiểm tra khóa, tổng bytes billed 70,51 GB gồm đọc nguồn và các phép kiểm tra;
chưa nạp PostgreSQL. Bytes này khác dry run 19 cột của crawler vì khác bộ cột và số phép truy vấn.
