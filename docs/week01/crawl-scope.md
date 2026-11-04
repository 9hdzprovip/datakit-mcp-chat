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
| Số dòng / dung lượng local | Chưa đo; bytes quét không phải dung lượng tải về |

## Căn cứ chọn tháng 10

Tháng gần nhất đã kết thúc, thuận tiện khảo sát theo tháng và thử refresh sau đó.
Trong preview 1.000 creative có 4.067 bản ghi vùng; 229 bản ghi DE/FR/ES có khoảng ngày giao tháng 10.
Đây là mẫu không ngẫu nhiên, không dùng để suy ra tổng số dòng sẽ crawl.

Dry run tháng 9 và tháng 10, với DE hoặc DE/FR/ES, đều cho cùng bytes quét.
Bảng hiện không có phân vùng theo thời gian hoặc khoảng số; không chia từng nước/tháng chỉ để kỳ vọng giảm bytes.

- SQL: [source_scope.sql](../../sql/source_scope.sql), tham số `regions`, `start_date`, `end_date`.
- Bằng chứng: [scope-estimate.json](scope-estimate.json). Chạy lại: `.\.venv\Scripts\python.exe scripts/estimate_scope.py`.
- Việc tiếp theo: kiểm tra khóa trên phạm vi này, triển khai crawler, đếm và ghi log ngày lỗi trước khi lọc/nạp.

Kết quả local chỉ đại diện cho phần đã crawl. Khoảng ngày giao tháng không chứng minh quảng cáo chạy mỗi ngày;
hai cận lượt hiển thị vẫn thuộc kỳ thống kê của nguồn, không tự trở thành số liệu riêng tháng 10.
Dry run đã kiểm tra SQL và ước lượng bytes; chưa chạy truy vấn lấy dữ liệu hoặc nạp PostgreSQL.
