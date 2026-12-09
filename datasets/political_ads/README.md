# Chatbot quảng cáo chính trị trên Google (`political_ads`)

Nguồn: `bigquery-public-data.google_political_ads` — báo cáo minh bạch quảng cáo chính trị của Google, cập nhật hằng
ngày (bản chụp 04/12/2026). MCP server `political_ads`, cổng máy 8002. Cách dùng chung:
[docs/guides/chatbot.md](../../docs/guides/chatbot.md). Quá trình dựng và quyết định: [status.md](status.md).

## Dữ liệu

| Bảng | Dòng | Là gì |
|---|---|---|
| Quảng cáo | 1.642.734 | Định dạng (video/hình/chữ), nước chạy, ngày chạy, nhắm tuổi/giới/vùng, KHOẢNG lượt hiển thị và chi tiêu |
| Nhà quảng cáo | 23.349 | Tên, nước |
| Chi tiêu theo tuần | 327.631 | Chi tiêu mỗi tuần của mỗi nhà quảng cáo, 27/05/2018 – 29/11/2026 |
| Chi tiêu theo vùng | 1.297 | Tổng chi tiêu từ trước tới nay theo nước / bang / khu vực |

## Hỏi được

Thước đo: số quảng cáo, số nhà quảng cáo, số ngày chạy trung bình; **chi tiêu theo từng tiền tệ** (USD cho Mỹ, INR Ấn
Độ, BRL Brazil, ARS, AUD, MXN, GBP, ILS, NZD, TWD, ZAR, CLP), theo tuần hoặc theo vùng; cận dưới/cận trên chi tiêu
của quảng cáo ở Mỹ.

Nhóm/lọc theo: nhà quảng cáo, nước của nhà quảng cáo/quảng cáo, định dạng, khoảng lượt hiển thị, nhắm tuổi/giới/vùng,
ngày bắt đầu/kết thúc chạy, tuần chi tiêu, nước/bang/khu vực.

Câu hỏi mẫu (lần chấm 09/12/2026: main 17/17, holdout 6/6):
- "Tổng chi tiêu cho quảng cáo chính trị ở Mỹ là bao nhiêu?"
- "Top 10 nhà quảng cáo chi nhiều tiền nhất ở Mỹ"
- "Chi tiêu quảng cáo ở Brazil theo tháng trong năm 2022"
- "Bang nào ở Mỹ có tổng chi quảng cáo chính trị cao nhất?"
- "Quảng cáo video, hình ảnh và chữ chiếm tỷ lệ bao nhiêu?"

## Cần biết khi đọc số

- **Mỗi nước một tiền tệ, không quy đổi, không cộng**: không có "tổng chi tiêu toàn thế giới".
- Chi tiêu và lượt hiển thị của **từng quảng cáo chỉ là khoảng** (vd. 100–200 USD): chatbot trả cận dưới và cận trên.
  Chi tiêu theo tuần là số làm tròn theo bậc của nguồn.
- Lọc chi tiêu theo thuộc tính quảng cáo (vd. định dạng video) nghĩa là "chi tiêu của nhà quảng cáo có ít nhất một
  quảng cáo như vậy", không phải chi tiêu cho riêng các quảng cáo đó; chatbot ghi chú khi gặp.
- Nguồn chỉ giữ quảng cáo kết thúc trong 7 năm gần nhất: số 2018–2019 thiếu.
- Nhóm theo tên nhà quảng cáo có thể tách một bên thành hai dòng (tên chỉ khác hoa/thường).
- Nhắm tuổi/giới trống nghĩa là không nhắm (hoặc không có thông tin, nhất là quảng cáo hình/chữ).

## Không có

Nội dung quảng cáo, từ khóa; lượt hiển thị và chi tiêu chính xác của từng quảng cáo; chi tiêu theo bang của từng nhà
quảng cáo; quảng cáo ở EU; đảng phái, ứng viên, cuộc bầu cử được ủng hộ.
