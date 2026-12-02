"""Phần lõi của MCP DAC Ads, tách theo việc (mcp_server/ads_server.py chỉ tạo server và đăng ký tool).

- catalog: phạm vi dữ liệu, giới hạn, thước đo, chiều nhóm, bộ lọc (Filters).
- params: kiểm tra và chuẩn hóa tham số mô hình gửi lên.
- queries: dựng câu SQL (hàm thuần, không đụng database): WHERE, thống kê, phân trang, chia theo vùng.
- db: chạy SQL chỉ đọc có giới hạn thời gian, cache kết quả, nhớ câu vừa quá giờ.
- tools: 4 tool data_info, ads_stats, ads_lookup, calculate.
- instructions: hướng dẫn gửi kèm cho mô hình.

Không dùng print() trong package này: khi chạy stdio, stdout là kênh giao thức.
"""
