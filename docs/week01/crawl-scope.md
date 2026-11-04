# Phạm vi crawl dự kiến

Bản nháp theo kế hoạch; còn chốt thời gian, dung lượng và xác nhận với mentor.

| Nội dung | Phạm vi v1 |
|---|---|
| Nguồn | `bigquery-public-data.google_ads_transparency_center.creative_stats` |
| Vùng hiển thị | DE, FR, ES theo `region_stats.region_code` |
| Thời gian | Chưa chốt ngày bắt đầu/kết thúc và điều kiện chọn creative |
| Đích | `advertisers`, `creatives`, `creative_regions`; log vào `crawl_log` |
| Trường lấy | ID/thông tin advertiser, thuộc tính creative, ngày/kỳ thống kê và hai cận theo vùng |
| Tạm hoãn | `removed_creative_stats`, thống kê surface, chi tiết đối tượng |
| Dung lượng | Chưa có dry run phạm vi v1; chưa ước lượng số dòng và dung lượng local |

## Cần làm trước khi chốt

1. Đã kiểm tra [mẫu 100 dòng](source-sample.json): chưa thấy trùng khóa, ngày đầu/cuối đúng dạng `YYYY-MM-DD`. Cần xác nhận trên phạm vi crawl, mẫu chưa chứng minh khóa toàn nguồn.
2. Chọn kỳ, xác định lọc theo ngày đầu xuất hiện hay khoảng hoạt động giao với kỳ chọn.
3. Dry run đúng SQL dự kiến, ghi bytes quét; ước lượng riêng số dòng xuất và dung lượng local.
4. Chốt `maximum_bytes_billed` trước khi chạy thật và xác nhận với mentor.

Kết quả local chỉ đại diện cho phần đã crawl. Chưa triển khai crawler ở tuần 1.
