# Chatbot xe đạp công cộng San Francisco (`sf_bikeshare`)

Nguồn: `bigquery-public-data.san_francisco_bikeshare` (bản chụp 09/12/2026). MCP server `sf_bikeshare`, cổng máy 8003.
Cách dùng chung: [docs/guides/chatbot.md](../../docs/guides/chatbot.md). Quá trình dựng và quyết định: [status.md](status.md).

## Dữ liệu

| Bảng | Dòng | Là gì |
|---|---|---|
| Chuyến đi | 1.947.417 | Mỗi chuyến: lúc bắt đầu, thời lượng, tên trạm đi/đến, số hiệu xe, loại người dùng, giới tính |
| Trạm | 472 | Mạng lưới trạm HIỆN NAY (2026): tên, số chỗ để xe, có máy bán vé |
| Khu vực | 6 | Thành phố của trạm: San Francisco, Oakland, San Jose, Berkeley, Emeryville ("8D" không có trạm) |

**Hai thời kỳ:** Bay Area Bike Share 29/08/2013–31/08/2016 và Ford GoBike 28/06/2017–30/04/2018. **Không có chuyến
nào từ 01/09/2016 đến 27/06/2017**: năm 2016 thiếu 4 tháng cuối, năm 2017 chỉ có từ 28/06.

## Hỏi được

| Thước đo | Ý nghĩa |
|---|---|
| số chuyến | đếm chuyến đi |
| thời lượng trung bình (phút), tổng giờ | tính mọi chuyến, kể cả chuyến dài bất thường |
| số xe | số hiệu xe khác nhau đã dùng |
| số trạm, số chỗ để xe, chỗ trung bình/trạm | của mạng lưới hiện nay |

Nhóm/lọc theo: thời gian (ngày, tuần, tháng, quý, năm, **giờ trong ngày, thứ trong tuần** theo giờ địa phương), trạm đi, trạm đến, loại người dùng (Subscriber = thành viên,
Customer = khách lẻ), giới tính, chương trình vé giảm giá Bike Share for All, nhóm thời lượng (dưới 5 phút ... trên 1
ngày); với trạm hiện nay: tên trạm, khu vực, có máy bán vé.

Câu hỏi mẫu (đã chấm, 22/22 đạt ngày 09/12/2026):
- "Số chuyến đi theo từng năm"
- "Top 10 trạm xuất phát có nhiều chuyến nhất"
- "Năm 2015 khách lẻ chiếm bao nhiêu phần trăm số chuyến?"
- "Có bao nhiêu chuyến kết thúc ở ga tàu Caltrain San Francisco?"
- "Tổng số chỗ để xe ở mỗi thành phố"
- "Giờ cao điểm trong ngày là mấy giờ?", "Cuối tuần thì trạm nào đông nhất?"
- "Cho tôi xem 5 chuyến gần nhất xuất phát từ trạm Steuart at Market"

## Cần biết khi đọc số

- **Tên trạm đổi kiểu viết từ 2017**: "Steuart at Market" (2013–2016) thành "Steuart St at Market St". Hỏi một trạm qua
  nhiều năm thì chatbot tra và cộng mọi tên; xếp hạng trạm toàn kỳ có thể tách một trạm thành nhiều dòng.
- **Chuyến đi không gắn với thành phố**: mã trạm bị dùng lại giữa hai thời kỳ, bảng trạm là trạm hiện nay, nên không
  hỏi được "số chuyến ở Oakland"; lọc theo tên trạm thay thế.
- **Loại người dùng** nằm ở hai chiều: một cho 2013–2016, một cho từ 2017; câu hỏi phủ cả hai thời kỳ cần cả hai.
- **Chuyến ≥ 24 giờ** chỉ có ở 2013–2015 (296 chuyến): thời lượng trung bình năm 2014 cao hơn khoảng 2 phút vì vậy.
- **Số hiệu xe** của 2013–2016 được cấp lại từ 2017: đếm xe toàn kỳ thấp hơn thực tế; đếm từng thời kỳ.
- Giới tính chỉ có từ 2017 (trống ~10%); Bike Share for All chỉ từ 01/01/2018.
- 13 trạm hiện nay có 0 chỗ để xe (chưa hoạt động), vẫn được tính trong số trạm và chỗ trung bình.

## Không có

Khu vực của chuyến đi; tuổi, mã bưu chính, tọa độ (không nạp: thông tin cá nhân);
quãng đường; giá vé, doanh thu; số xe đang có ở trạm lúc này; thời tiết; dữ liệu sau 30/04/2018.
