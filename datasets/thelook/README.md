# Chatbot cửa hàng thời trang TheLook (`thelook`)

Nguồn: `bigquery-public-data.thelook_ecommerce` — **dữ liệu giả lập** do Google sinh lại hằng ngày (bản chụp
04/12/2026). MCP server `thelook`, cổng máy 8001. Cách dùng chung: [docs/guides/chatbot.md](../../docs/guides/chatbot.md).
Quá trình dựng và quyết định: [status.md](status.md).

## Dữ liệu

| Bảng | Dòng | Là gì |
|---|---|---|
| Đơn hàng | 125.212 | Trạng thái, ngày đặt/gửi/giao/hoàn, 11/01/2019 – 04/12/2026 |
| Dòng hàng | 181.404 | Một sản phẩm trong một đơn, giá bán, trạng thái |
| Món hàng trong kho | 489.550 | Từng chiếc hàng, giá vốn, ngày nhập, ngày bán |
| Sản phẩm | 29.120 | Tên, thương hiệu, danh mục, nam/nữ, giá |
| Kho | 10 | Tên kho |
| Khách hàng | 100.000 | Tuổi, giới tính, thành phố, bang, nước, kênh biết đến shop |
| Sự kiện web | 2.425.507 | Xem trang, thêm giỏ, mua...; trình duyệt, kênh, bang |

## Hỏi được

Thước đo: số đơn, số dòng hàng, số khách, **doanh thu** (bỏ dòng hủy/hoàn), giá bán trung bình, giá vốn, **lợi nhuận
gộp**, số hàng hoàn, tuổi trung bình khách, số món nhập kho / còn tồn, giá trị tồn kho, số sự kiện web, số phiên,
số lượt mua trên web.

Nhóm/lọc theo: ngày đặt đơn (mặc định), ngày đăng ký, ngày nhập kho, ngày sự kiện (ngày đặt đơn và ngày sự kiện có cả
giờ trong ngày, thứ trong tuần, theo UTC); danh mục, thương hiệu, sản phẩm,
nam/nữ, kho; trạng thái đơn/dòng hàng; nước, bang, thành phố, giới tính, nhóm tuổi, kênh biết đến shop của khách;
loại sự kiện, trình duyệt, kênh và bang của lượt truy cập.

Câu hỏi mẫu:
- "Tổng doanh thu của shop là bao nhiêu?"
- "Top 5 danh mục có doanh thu cao nhất"
- "Doanh thu theo từng tháng trong năm 2025"
- "Lợi nhuận gộp của hàng nam so với hàng nữ"
- "Tỷ lệ hàng bị hoàn theo từng danh mục"
- "Mỗi kho hàng còn tồn bao nhiêu món?"

## Cần biết khi đọc số

- Đây là dữ liệu giả lập: xu hướng không phản ánh shop thật; số đổi nhẹ mỗi lần nạp lại.
- Doanh thu, giá vốn, lợi nhuận **bỏ dòng hàng bị hủy hoặc hoàn**; số dòng hàng thì tính cả.
- Mốc thời gian mặc định là **ngày đặt đơn**. Có ngày giao/gửi hàng ở tương lai (dữ liệu ghi trước).
- 46% sự kiện web không gắn với khách (chưa đăng nhập): nhóm theo thuộc tính khách sẽ có nhóm "không xác định".
- Thời gian lưu theo UTC.

## Không có

Tên, email, địa chỉ, tọa độ, IP của khách (không nạp); đường dẫn trang cụ thể; chi phí quảng cáo, chiến dịch marketing.
