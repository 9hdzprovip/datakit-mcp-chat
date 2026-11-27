# Script thuyết trình Demo lần 1

Lê Đức Chính, 27/11/2026. Thời lượng: khoảng 6,5 phút nói + 3 phút video demo.

Ghi chú: *(in nghiêng trong ngoặc)* là hướng dẫn, không đọc. **Chuyển:** là câu nối, đọc trước khi bấm sang slide sau.

---

## Slide 1. Trang bìa (~15 giây)

Em chào anh chị. Em là Lê Đức Chính, thực tập vị trí Ad Tech Developer. Hôm nay em xin trình bày Demo lần 1 của đề
tài: chatbot hỏi đáp dữ liệu quảng cáo bằng LLM tool calling và MCP.

## Slide 2. Nội dung (~15 giây)

Phần trình bày của em gồm sáu phần: giới thiệu đề tài, kết quả chính, kiến trúc hệ thống, dữ liệu cùng database và
MCP, kết quả kiểm thử, và cuối cùng là video demo cùng những vấn đề em đã xử lý.

**Chuyển:** Trước hết, em xin nói về bối cảnh của đề tài.

## Slide 3. Bối cảnh (~35 giây)

Hiện nay nhu cầu phổ biến là hỏi dữ liệu của một hệ thống bằng ngôn ngữ tự nhiên và nhận lại số liệu, insight.

Thách thức là nếu để AI tự truy cập database, hoặc mỗi ứng dụng tự tích hợp riêng, thì dễ sai, khó kiểm soát và
không dùng lại được.

Giải pháp em chọn là MCP, một giao thức chung giữa AI và hệ thống. Hệ thống chỉ mở ra những tool đã được kiểm soát,
còn AI chỉ được gọi tool. Cách này an toàn, nhất quán, và ứng dụng nào cũng dùng lại được.

**Chuyển:** Từ bối cảnh đó, em đặt ra mục đích và phạm vi của đề tài như sau.

## Slide 4. Mục đích và phạm vi (~30 giây)

Mục đích là người dùng làm việc với dữ liệu chỉ bằng cách chat với AI: hỏi tự nhiên và nhận số liệu thật.

Dữ liệu minh họa em dùng là bộ dữ liệu quảng cáo công khai của Google trên BigQuery, với phạm vi ba nước Đức, Pháp,
Tây Ban Nha trong tháng 10/2026.

Em đặt ra bốn tiêu chí: số liệu đúng và kiểm chứng được, chỉ đọc an toàn, trả lời đủ nhanh để chat, và tool dùng lại
được cho nhiều ứng dụng. Các phần sau đều nhằm chứng minh bốn tiêu chí này.

**Chuyển:** Sau 4 tuần, đây là những kết quả chính em đạt được.

## Slide 5. Kết quả chính (~35 giây)

Hệ thống đã chạy end-to-end trên dữ liệu thật. Người dùng hỏi bằng tiếng Việt hoặc tiếng Anh trên LibreChat, và câu
trả lời luôn kèm số liệu thật cùng phạm vi dữ liệu.

Cụ thể, em đã nạp 45,5 triệu bản ghi vùng. Em chỉ quét BigQuery đúng một lần, khoảng 73,8 GB, nên việc chat không tốn
thêm chi phí. MCP server có 3 tool chỉ đọc. Trong bộ 40 câu hỏi thử, cả 40 câu đều được xử lý đúng, với thời gian trả
lời trung vị khoảng 12 giây mỗi câu.

**Chuyển:** Để đạt được những kết quả này, em thiết kế kiến trúc hệ thống như sau.

## Slide 6. Kiến trúc (~45 giây)

*(Chỉ vào sơ đồ từ trái sang phải.)*

Hệ thống của em chia làm hai nửa. Nửa thứ nhất là nạp dữ liệu: crawler chạy truy vấn trên BigQuery đúng một lần, tải
kết quả về thành file Parquet trên máy, rồi nạp vào PostgreSQL local. Nửa thứ hai là hỏi đáp: LibreChat gọi MCP
server, và MCP server chỉ đọc PostgreSQL.

Thiết kế này có ba điểm chính. Thứ nhất, em tách chi phí BigQuery khỏi việc chat: nguồn chỉ quét một lần, sau này nạp
lại database chỉ cần đọc file Parquet. Thứ hai, mỗi phần làm một việc: crawler lo dữ liệu, MCP server lo truy vấn an
toàn, LibreChat lo giao diện và gọi mô hình. Thứ ba, đổi mô hình rất dễ, vì chỉ cần sửa cấu hình LibreChat mà không
phải sửa tool.

**Chuyển:** Tiếp theo, em xin đi vào phần dữ liệu đã nạp.

## Slide 7. Dữ liệu đã nạp (~30 giây)

Sau khi nạp, database có khoảng 1,17 triệu nhà quảng cáo, 37,4 triệu creative và 45,5 triệu bản ghi vùng. Mỗi bản ghi
vùng là một creative chạy ở một nước.

Phạm vi là những quảng cáo đang chạy ít nhất một ngày trong tháng 10 ở ba vùng. Việc nạp mất khoảng 1,5 giờ, cộng thêm
22 phút để dựng bảng ad_facts.

Em đã đối chiếu với nguồn: số nhà quảng cáo, số creative và số bản ghi vùng ở từng nước đều khớp với BigQuery, không
có dữ liệu mâu thuẫn và không có dòng lỗi ngày.

**Chuyển:** Dữ liệu này được tổ chức thành 5 bảng trong PostgreSQL.

## Slide 8. Database (~30 giây)

Ba bảng gốc là advertisers (nhà quảng cáo), creatives (mẫu quảng cáo) và creative_regions (creative chạy ở vùng nào,
từ ngày nào đến ngày nào, và khoảng số lượt hiển thị). Bảng crawl_log ghi nhật ký mỗi lần nạp, thành công hay thất bại.

Bảng thứ năm là ad_facts, một bảng phẳng dành riêng cho các tool. Em sẽ giải thích bảng này kỹ hơn ngay sau đây.

**Chuyển:** Trước đó, em xin giới thiệu 3 tool mà MCP server cung cấp.

## Slide 9. 3 tool chỉ đọc (~35 giây)

Tool thứ nhất là data_info. Tool này cho biết phạm vi dữ liệu, lần nạp gần nhất và những gì không hỏi được, ví dụ chi
phí hay click.

Tool thứ hai là ads_stats, dùng để đếm, lấy top, tính tỷ lệ, hoặc thống kê theo ngày, theo tuần. Tool này kết hợp 5
measure, 19 chiều nhóm và 22 bộ lọc. Ví dụ: "Top 5 nhà quảng cáo ở Đức?"

Tool thứ ba là ads_lookup, dùng để tra cứu nhà quảng cáo và danh sách creative kèm link xem. Ví dụ: "3 quảng cáo video
mới nhất của Booking ở Pháp."

**Chuyển:** Cả ba tool đều đọc từ bảng phẳng ad_facts. Đây là lý do em thiết kế bảng này.

## Slide 10. Bảng phẳng ad_facts và an toàn truy vấn (~45 giây)

Mỗi dòng trong ad_facts là một creative ở một vùng, và các thuộc tính đã được chép sẵn vào dòng đó nên tool không
phải JOIN ba bảng gốc. Kết quả là câu Q01, đếm nhà quảng cáo trên cả ba vùng, giảm từ 73,5 giây xuống 16,2 giây, tức
nhanh hơn khoảng 4,5 lần.

Bảng được partition theo vùng. Em cũng đã đo thử partition thêm theo ngày, nhưng cách đó không giúp được vì 93% quảng
cáo bắt đầu trước tháng 10.

Về an toàn, kết nối của MCP server chỉ đọc, và mỗi truy vấn tự ngắt sau 50 giây. Đánh đổi là ad_facts tốn thêm khoảng
7 GB, hay 11 GB tính cả index. Em chấp nhận đánh đổi này để có tốc độ đủ nhanh cho việc chat.

**Chuyển:** Vậy khi người dùng đặt một câu hỏi, hệ thống xử lý như thế nào?

## Slide 11. Một câu hỏi được xử lý thế nào (~35 giây)

*(Chỉ theo các mũi tên.)*

Người dùng gửi câu hỏi lên LibreChat, LibreChat gửi câu hỏi kèm danh sách tool cho mô hình. Điểm quan trọng là mô hình
không chạy SQL, nó chỉ đề xuất lời gọi tool. Sau đó LibreChat gọi MCP server qua HTTP, MCP server truy vấn database,
rồi kết quả được gửi lại cho mô hình để diễn giải.

Câu trả lời luôn kèm phạm vi dữ liệu và ô "Ran" cùng tên tool, để người dùng xem tool đã chạy gì và kiểm chứng được
con số.

**Chuyển:** Bây giờ em xin đi sâu vào bên trong ads_stats, tool được dùng nhiều nhất.

## Slide 12. Bên trong ads_stats (~35 giây)

Ý đầu tiên là danh mục cố định. Mô hình chỉ chọn measure, group_by, filters và limit trong danh mục có sẵn. Mô hình
không tự đặt tên cột hay tên bảng.

Ý thứ hai là SQL được dựng từ mẫu viết sẵn. Giá trị người dùng được truyền bằng tham số, nên không thể truy vấn ra
ngoài các mẫu em đã kiểm tra.

*(Chỉ vào khung Ví dụ.)* Cụ thể, measure là đếm gì, ví dụ đếm creative hay đếm nhà quảng cáo. Group_by là nhóm theo gì,
ví dụ theo vùng, theo định dạng, hay theo tuần. Filters là lọc gì, ví dụ lọc theo vùng, theo nước đăng ký, hay theo
ngày. Ví dụ câu "Top 5 nhà quảng cáo ở Đức" tương ứng với measure là creative, group_by là nhà quảng cáo, filters là
vùng Đức, và limit là 5.

**Chuyển:** Để chứng minh hệ thống trả lời đúng, em đã kiểm thử ở nhiều tầng.

## Slide 13. Kết quả kiểm thử (~40 giây)

Em kiểm thử ở bốn tầng.

- 66/66 unit test đều đạt, kiểm tra logic dựng truy vấn và kiểm tra tham số, không cần database.
- 40/40 câu hỏi trên LibreChat được xử lý đúng: 35 câu gọi đúng tool, 5 câu ngoài phạm vi dữ liệu thì mô hình nói rõ
  giới hạn.
- 46/46 lần gọi tool cho kết quả khớp với truy vấn trực tiếp trên database.
- Không có con số nào trong câu trả lời bị sai lệch so với kết quả tool, nghĩa là mô hình không bịa số.

Thời gian trả lời trung vị là 12 giây: câu hỏi một vùng mất từ 1 đến 17 giây, câu hỏi cả ba vùng mất từ 9 đến 23 giây.

**Chuyển:** Sau đây em xin mời anh chị xem video demo trên LibreChat, khoảng 3 phút.

## Slide 14. Video demo (~3 phút)

*(Bấm play. Nếu cần nói đè lên video, dùng các câu ngắn sau theo thứ tự câu hỏi trong video.)*

1. Đầu tiên em hỏi dữ liệu cập nhật đến khi nào. Mô hình gọi data_info và trả về phạm vi cùng giới hạn của dữ liệu.
2. Tiếp theo là top 5 nhà quảng cáo ở Đức, rồi em hỏi tiếp "Còn ở Pháp thì sao?". Mô hình vẫn giữ đúng điều kiện của
   câu trước.
3. Câu số creative chạy ở cả ba vùng là câu mà bộ tool ở tuần 2 chưa trả lời được.
4. Với câu hỏi mơ hồ, mô hình hỏi lại thay vì tự đoán.
5. Ở câu này, ads_lookup trả về link, và em mở link để xem quảng cáo thật.
6. Cuối cùng, khi em hỏi về chi phí hoặc yêu cầu xóa bảng, hệ thống từ chối đúng, vì không có dữ liệu chi phí và tool
   chỉ có quyền đọc.

**Chuyển (sau khi video kết thúc):** Trong quá trình làm, em đã gặp một số vấn đề chính và giải quyết như sau.

## Slide 15. Vấn đề và cách giải quyết (~45 giây)

Vấn đề thứ nhất là BigQuery Sandbox chỉ cho lưu 10 GB, nên em không lưu được kết quả lọc, trong khi mỗi lần truy vấn
nguồn phải quét khoảng 73 GB. Em giải quyết bằng cách đọc thẳng kết quả quét về file Parquet trên máy rồi nạp database
từ file đó. Nhờ vậy em chỉ quét nguồn một lần, và nạp lại không tốn tiền.

Vấn đề thứ hai là ở tuần 2, em có 7 tool cứng nhưng chỉ trả lời được 15 câu, và truy vấn JOIN bảng gốc chậm. Em thay
bằng 3 tool kết hợp measure, group_by và filters, đọc từ bảng phẳng. Bây giờ hệ thống trả lời được cả những câu mới, và
Q01 giảm từ 73,5 giây xuống 16,2 giây.

Vấn đề thứ ba là với câu hỏi mơ hồ hoặc câu nối tiếp, mô hình dễ đổi nghĩa câu hỏi cho vừa với tool. Em đã cho tool hỗ
trợ thêm cách hỏi, làm thông báo lỗi chỉ rõ cách gọi đúng, và hướng dẫn mô hình giữ ngữ cảnh. Bây giờ mô hình giữ đúng
điều kiện của câu trước, và nếu chưa rõ thì hỏi lại người dùng.

## Slide 16. Cảm ơn (~10 giây)

Phần trình bày của em đến đây là hết. Em cảm ơn anh chị đã lắng nghe, và rất mong nhận được góp ý của anh chị ạ.

---

## Mẹo khi tập

- Nếu bị lố giờ, có hai chỗ dễ cắt: slide 8 chỉ đọc tên 5 bảng; slide 12 bỏ câu ví dụ "Top 5 nhà quảng cáo ở Đức".
- Không nên cắt slide 6 (kiến trúc) và slide 10 (ad_facts), vì đây là chỗ mentor dễ hỏi nhất.
- Đọc câu nối trước khi bấm sang slide mới, để người nghe biết slide sau sẽ nói về gì.
