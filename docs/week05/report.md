# BÁO CÁO TUẦN 5

Chat app hỏi đáp dữ liệu quảng cáo bằng LLM tool calling và MCP

Lê Đức Chính | Ngày 04/12/2026

---

Tuần 5 đã hoàn thành: phân trang khi người dùng xin dữ liệu lớn và xử lý truy vấn chạy quá 50 giây.

## 1. Phân trang

- Mỗi lần tool trả tối đa 50 dòng (danh sách creative kèm link: 20 dòng để mô hình in được hết).
- Kết quả kèm thông tin trang: đang ở dòng nào, tổng bao nhiêu dòng, còn trang sau không.
- Mô hình báo "đang hiện X–Y trên tổng Z" và mời người dùng gõ "xem tiếp"; không tự gọi liền nhiều trang.
- Lần đầu server lấy sẵn khối 500 dòng và lưu cache, nên các trang sau trả ngay, không phải chạy lại truy vấn.

## 2. Truy vấn quá 50 giây

Mỗi truy vấn bị ngắt sau 50 giây. Hệ thống xử lý theo các tầng:

1. **Tự chia theo vùng:** câu hỏi nhóm theo vùng thì server tách thành từng vùng (DE, FR, ES) rồi nối kết quả,
   nhanh hơn và vẫn chính xác. Người dùng nhận kết quả đầy đủ trong một lượt.
2. **Trả lời từng phần:** câu vẫn quá 50 giây (hoặc thuộc nhóm câu đã đo là chậm) thì server chia sẵn thành các
   phần. Mô hình trả ngay phần 1, người dùng gõ "tiếp" để xem phần sau hoặc "tất cả" để xem các phần còn lại.
   Server ghi rõ số nào cộng được giữa các phần, số nào không, để mô hình không ghép sai.
3. **Gợi ý thu hẹp:** một phần riêng vẫn quá 50 giây thì báo rõ giới hạn và gợi ý 2–3 cách thu hẹp câu hỏi.

## 3. Kết quả kiểm thử

Chạy 4 câu test đặc biệt trên LibreChat (agent DeepSeek Flash, MCP `dac-ads`) ngày 04/12/2026. Mỗi ảnh gồm câu hỏi,
lời gọi tool (khung xám: cuối kết quả JSON tool trả về, dưới là `Parameters` = tham số mô hình truyền vào) và câu
trả lời. Bảng dài được lược bớt đoạn giữa (dấu ⋯). `elapsed_ms` nhỏ vì kết quả đã có trong cache từ lần chạy trước.

### Phân trang

![BIG1 trang 1](img/big1_page1.png)

**Hình 1.** BIG1 "top 500 nhà quảng cáo ở Đức": tool nhận `limit=50, offset=0`, trả khối `page` (`total` 818.952,
`has_more`, `next_offset` 50). Mô hình báo "1–50 trên tổng 818.952" và mời gõ "xem tiếp".

![BIG1 xem tiếp](img/big1_next.png)

**Hình 2.** Gõ "xem tiếp": mô hình gọi lại với `offset=50`, trả hạng 51–100.

![BIG2 creative kèm link](img/big2_creatives.png)

**Hình 3.** BIG2 "200 video mới nhất ở Pháp kèm link": `ads_lookup` trang 20 dòng, `has_more` = true; mô hình in đủ
20 link và mời "xem tiếp".

### Truy vấn quá 50 giây

![SLOW1 tự chia theo vùng](img/slow1_split_region.png)

**Hình 4.** SLOW1 "số nhà quảng cáo theo chủ đề × vùng": một lần gọi `group_by=[topic, region]`, server tự chia theo
vùng bên trong; kết quả 58 dòng nên cũng được phân trang (50 + "xem tiếp").

![SLOW2 phần 1](img/slow2_part1.png)

**Hình 5.** SLOW2 "nhà quảng cáo theo độ dài × nhóm lượt hiển thị": lời gọi đầu bị từ chối ngay vì đã đo là chậm
(82,8 giây), tool trả kế hoạch `parts` (DE, FR, ES), `merge_rule` (không cộng giữa các vùng) và `if_still_too_slow`.
Mô hình gọi ngay phần 1 (`region=DE`), trả lời phần 1/3 và mời gõ "tiếp" hoặc "tất cả".

![SLOW2 tiếp](img/slow2_next.png)

**Hình 6.** Gõ "tiếp": gọi phần 2 (`region=FR`), trả phần 2/3.

![SLOW2 tất cả](img/slow2_all.png)

**Hình 7.** Gõ "tất cả": gọi phần còn lại (`region=ES`), trả phần 3/3 kèm bảng so sánh 3 vùng, ghi rõ không cộng
giữa các ô và giữa các vùng.
