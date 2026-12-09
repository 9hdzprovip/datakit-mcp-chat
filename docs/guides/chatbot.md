# Hướng dẫn dùng chatbot hỏi đáp số liệu trên LibreChat

Chatbot trả lời câu hỏi bằng tiếng Việt (hoặc tiếng Anh) về một bộ dữ liệu: "doanh thu theo tháng năm 2025",
"top 10 nhà quảng cáo ở Đức", "trạm xe nào đông nhất"... Mô hình AI không tự viết SQL; nó chỉ chọn thước đo, cách
nhóm và bộ lọc có sẵn, server MCP tự dựng câu truy vấn chỉ đọc trên PostgreSQL local. Mọi con số trong câu trả lời
lấy từ kết quả tool.

## 1. Có những chatbot nào

Mỗi bộ dữ liệu là một MCP server trong LibreChat:

| MCP server | Dữ liệu | Hỏi được gì (ví dụ) | Trang mô tả |
|---|---|---|---|
| `dac-ads` | Quảng cáo trên Google (Ads Transparency Center), DE/FR/ES, tháng 10/2026 | "Top 10 nhà quảng cáo ở DE?", "Phân bố định dạng quảng cáo ở FR?" | [README](../../README.md) |
| `thelook` | Cửa hàng thời trang online TheLook (dữ liệu giả lập) | "Doanh thu theo tháng năm 2025", "Lợi nhuận gộp hàng nam so với hàng nữ" | [datasets/thelook](../../datasets/thelook/README.md) |
| `political_ads` | Quảng cáo chính trị trên Google (báo cáo minh bạch), từ 2018 | "Top 10 nhà quảng cáo chi nhiều nhất ở Mỹ", "Chi tiêu ở Brazil theo tháng 2022" | [datasets/political_ads](../../datasets/political_ads/README.md) |
| `sf_bikeshare` | Xe đạp công cộng San Francisco, 2013–2018 | "Số chuyến theo năm", "Top 10 trạm xuất phát" | [datasets/sf_bikeshare](../../datasets/sf_bikeshare/README.md) |

Đọc trang mô tả của dataset trước khi hỏi: mỗi bộ có những thứ KHÔNG có (vd. political_ads không quy đổi tiền tệ,
sf_bikeshare không có khu vực của chuyến đi).

## 2. Lần đầu: tạo agent

1. Mở http://localhost:3080, đăng nhập (lần đầu thì đăng ký tài khoản).
2. Mở thanh bên phải → **Agents** → **Create New Agent**.
3. Đặt tên (vd. "Xe đạp SF"), chọn mô hình: **DeepSeek → `deepseek-flash`** (rẻ, nhanh, đã chấm điểm với mọi
   dataset). Mô hình phải hỗ trợ tool calling; các mô hình trong danh sách đều hỗ trợ.
4. **Add Tools / MCP Servers** → chọn đúng MỘT server của dataset muốn hỏi (vd. `sf_bikeshare`), tích đủ 4 tool
   `describe`, `query`, `records`, `values` (server `dac-ads` có 3 tool `data_info`, `ads_stats`, `ads_lookup`).
5. **Save**, rồi chọn agent đó ở ô chọn mô hình phía trên khung chat.

Mỗi agent một dataset: gắn nhiều server vào một agent thì mô hình dễ chọn nhầm dataset.

## 3. Cách hỏi

| Muốn biết | Ví dụ câu hỏi |
|---|---|
| Dữ liệu có gì, đến ngày nào | "Bạn trả lời được những gì?", "Dữ liệu có đến ngày nào?" |
| Tổng, trung bình | "Tổng doanh thu của shop là bao nhiêu?" |
| Top N, phân bố, tỷ lệ | "Top 5 danh mục doanh thu cao nhất", "Tỷ lệ chuyến của nam và nữ" |
| Theo thời gian | "Số chuyến theo tháng trong năm 2017", "Chi tiêu theo quý năm 2024" |
| Lọc theo tên | "Năm 2015 có bao nhiêu chuyến từ trạm Steuart at Market?" (không cần gõ đúng tên; chatbot tự tra) |
| So sánh | "Lợi nhuận gộp của hàng nam so với hàng nữ" |
| Giờ, thứ trong tuần | "Giờ cao điểm là mấy giờ?", "Cuối tuần có bao nhiêu chuyến?" (thelook, sf_bikeshare) |
| Xem vài dòng cụ thể | "Cho tôi xem 5 đơn hàng gần nhất bị hoàn" |

Mẹo:
- Nói rõ khoảng thời gian ("năm 2024", "từ tháng 3 đến tháng 6/2025"). "Gần đây", "tháng này" được tính theo ngày cuối
  của dữ liệu, không theo hôm nay.
- Hỏi tiếp ngắn được: "còn năm 2016?", "ở Oakland thì sao?" — chatbot giữ điều kiện của câu trước.
- Kết quả dài được chia trang: gõ **"xem tiếp"** để xem trang sau.
- Với `dac-ads`, câu quá nặng được chia phần: chatbot trả lời phần 1, gõ **"tiếp"** (phần sau) hoặc **"tất cả"**.
- Cuối mỗi câu trả lời có dòng ghi thước đo, bộ lọc, khoảng thời gian đã dùng: đọc dòng này để biết số được tính thế nào.
- Chatbot tự tính thêm (cộng, chia) thì ghi "tự tính"; mọi số khác lấy thẳng từ dữ liệu.

## 4. Khi câu trả lời lạ

| Hiện tượng | Lý do thường gặp | Làm gì |
|---|---|---|
| "Dữ liệu không có ..." | Đúng là không có (xem mục "Không có" ở trang dataset) | Hỏi thứ gần nhất có trong dữ liệu |
| Số khác với nguồn khác | Định nghĩa khác (vd. doanh thu thelook bỏ đơn hủy/hoàn) | Đọc dòng "measure/bộ lọc" cuối câu trả lời và trang dataset |
| Có nhóm "không xác định"/null | Dòng không có giá trị ở cột đó (vd. giới tính trước 2017) | Bình thường; hỏi lại kèm "bỏ nhóm không xác định" nếu cần |
| Báo quá giờ | Câu quá nặng | Thu hẹp thời gian/khu vực, hoặc làm theo gợi ý chia phần |
| "Không gọi được tool", không thấy server | Container MCP chưa chạy | Báo người quản trị (xem [cài đặt](install.md), mục lỗi thường gặp) |
| Chatbot hỏi lại | Câu mơ hồ | Chọn một trong các phương án nó đưa ra |

## 5. Giới hạn chung

- Chỉ đọc: không sửa/xóa được dữ liệu, không xuất file.
- Không trả lời ngoài dữ liệu đã nạp (không tra web, không dự báo).
- Không có thông tin cá nhân (tên, email, địa chỉ, tọa độ người dùng): các cột này không được nạp.
- Dữ liệu là bản chụp tại ngày nạp; nguồn cập nhật sau đó không tự vào.
