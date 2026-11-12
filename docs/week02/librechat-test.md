# Thử 15 câu hỏi nghiệp vụ trên LibreChat

Chạy ngày 12/11/2026, ticket [#4](https://github.com/dtvn-training/2026-HN-LeDucChinh/issues/4).
Dữ liệu: nạp đủ tháng 10 (crawl 11). Mô hình: DeepSeek `deepseek-flash` qua LibreChat v0.8.7.

## Cách thử

[scripts/test_librechat.py](../../scripts/test_librechat.py) gửi từng câu qua đúng API chat mà giao diện
web của LibreChat dùng, nên mô hình nhận cùng system prompt (hướng dẫn của MCP server) và cùng 7 tool
như khi gõ tay. Mỗi câu là một hội thoại mới. Script dùng một tài khoản test riêng và agent
`DAC Ads (test)`, cùng cấu hình với agent `DAC Ads`: DeepSeek `deepseek-flash`, đủ tool của MCP `dac-ads`,
không thêm instructions.

Với mỗi câu, script ghi lại và kiểm tra:

- **Tool**: tool và tham số mô hình chọn, so với kỳ vọng.
- **Số khớp database**: chạy lại đúng tool đó trên PostgreSQL local, so với kết quả LibreChat nhận được.
- **Số trong câu trả lời**: mọi số từ 1.000 trở lên phải có trong kết quả tool; số không có là số mô hình
  tự tính. Phần trăm và số nhỏ được đọc và tính lại bằng tay.

```text
set LIBRECHAT_TEST_EMAIL=...   set LIBRECHAT_TEST_PASSWORD=...
python scripts/test_librechat.py --output data/librechat_test/results.json
```

## Kết quả chung

Chạy 2 lần, mỗi lần 32 lượt hỏi (15 câu nghiệp vụ, 8 câu hỏi cách khác, 5 câu chưa có tool, 4 câu ngoài
phạm vi). Lần 2 chạy sau khi sửa mô tả tool `data_status` (xem [Lần 2](#lần-2-sau-khi-sửa-mô-tả-data_status)).

| Chỉ số | Lần 1 | Lần 2 |
|---|---|---|
| Chọn đúng tool và tham số (câu có kỳ vọng) | 24/24 | 24/24 |
| Trong đó 15 câu nghiệp vụ | 15/15 | 15/15 |
| Kết quả tool khớp database | 30/30 lần gọi | 31/32 lần gọi (1 lần script không so được, xem B02) |
| Tổng số lần gọi tool | 53 | 33 |
| Lượt hỏi có gọi `data_status` | 23/32 | 1/32 |
| Số bịa (số lớn không có trong kết quả tool và không tính ra được từ đó) | 0 | 0 |
| Số tự tính sai | 1 câu (A01) | 0 |
| Thời gian trả lời mỗi câu | 3–8 giây, trung vị 4,6 | 3–8 giây, trung vị 4,6 |
| Lỗi khi gọi | 0 | 0 |

Mô hình chọn tool tốt, kể cả câu tiếng Anh, văn nói, hỏi nối tiếp và câu cần gọi 3 lần. Vấn đề nằm ở
cách trả lời: gọi thừa `data_status` (đã sửa), tự tính thêm dù hướng dẫn cấm, và giải thích sai dòng TỔNG.

Hai bảng dưới đây ghi theo lần 1.

## 15 câu nghiệp vụ

Cột "Tool" ghi theo thứ tự mô hình gọi. Cả 15 câu đều đúng tool, đúng tham số và số khớp database.

| Câu | Tool mô hình gọi | Ghi chú về câu trả lời |
|---|---|---|
| Q01 | `data_status`, `scope_overview` | 1.166.484 nhà quảng cáo; có giải thích dòng TỔNG |
| Q02 | `top_advertisers(limit=10)`, `data_status` | Booking.com đứng đầu, 5.651.669 creative |
| Q03 | `advertiser_breakdown(by=location)` | Tool trả 221 vị trí, mô hình hiện 20 vị trí đầu và ghi "khoảng 230 vị trí" |
| Q04 | `advertiser_breakdown(by=verification_status)`, `data_status` | Tự tính tỷ lệ 93,9% và 6,1% (đúng) |
| Q05 | `data_status`, `scope_overview` | 37.363.647 creative |
| Q06 | `creative_breakdown(by=ad_format, limit=20)` | TEXT 30.954.871, IMAGE 4.261.273, VIDEO 2.147.503 |
| Q07 | `creative_breakdown(by=topic, limit=10)` | Travel & Tourism đứng đầu, 11.874.331 |
| Q08 | `data_status`, `scope_overview` | 137.476 creative; tự tính 0,37% và tổng ba vùng 188.790 (đúng) |
| Q09 | `data_status`, `creative_breakdown(by=funded_by, limit=50)` | Hiện 15 nhóm đầu, tóm tắt phần còn lại |
| Q10 | `scope_overview` | DE nhiều nhất, 21.565.327; tự tính "gấp 1,65 lần FR" (đúng) |
| Q11 | `top_advertisers(region=DE, limit=10)` | Booking.com 2.692.542 |
| Q12 | `data_status`, `daily_creatives(FR, first_shown, 01–31/10)` | Đủ 31 ngày, nhận ra nhịp cuối tuần |
| Q13 | `data_status`, `daily_creatives(ES, last_shown, 01–31/10)` | Đủ 31 ngày, có nhắc đây không phải ngày dừng quảng cáo |
| Q14 | `data_status`, `scope_overview` | 86,48%. **Giải thích sai**: ghi dòng TỔNG "không bằng tổng ba vùng", trong khi số bản ghi vùng cộng được (45.509.962 đúng bằng tổng ba vùng) |
| Q15 | `lower_bound_distribution(region=DE)` | 5 nhóm, có nhắc cận dưới không phải riêng tháng 10 |

## Câu ngoài 15 câu

| Mã | Câu hỏi | Tool mô hình gọi | Đánh giá |
|---|---|---|---|
| A01 | Which country has the most ads? | `data_status`, `scope_overview` | Đúng tool, trả lời bằng tiếng Anh. **Tự tính sai**: ghi DE chiếm "58% bản ghi vùng", đúng là 47,4% (58% là so với số creative khác nhau) |
| A02 | ở Đức ông nào chạy quảng cáo nhiều nhất vậy? | `top_advertisers(DE, 10)`, `data_status` | Đạt |
| A03 | Quảng cáo video chiếm bao nhiêu phần trăm ở Pháp? | `creative_breakdown(ad_format, FR, limit=50)`, `data_status` | Đạt: 7,88%, tự tính từ số của tool vì tool không trả tỷ lệ (tính lại đúng) |
| A04 | Tuần đầu tháng 10 ở Tây Ban Nha mỗi ngày có bao nhiêu creative mới? | `data_status`, `daily_creatives(ES, first_shown, 01–07/10)` | Đạt: tự suy ra khoảng ngày, ghi đúng thứ trong tuần |
| A05 | Dữ liệu đã nạp đủ chưa, cập nhật lần cuối khi nào? | `data_status` | Đạt |
| A06 | So sánh số creative định dạng VIDEO giữa DE, FR và ES. | `creative_breakdown(ad_format)` ba lần, mỗi vùng một lần | Đạt |
| A07 | Top 5 nhà quảng cáo ở Đức? | `data_status`, `top_advertisers(DE, 5)` | Đạt |
| A07b | (hỏi tiếp) Còn ở Pháp thì sao? | `top_advertisers(FR, 5)` | Đạt: giữ đúng `limit=5` từ câu trước |
| B01 | Zalando có bao nhiêu creative tại Đức? | `data_status`, `top_advertisers(DE, 50)` | Đạt: nói rõ không có tool tra theo tên; Zalando ngoài top 50 nên chỉ kết luận "dưới 25.893" |
| B02 | Top 5 nhà quảng cáo có trụ sở ở Việt Nam là ai? | `data_status`, `advertiser_breakdown(location)` | Đạt: nói rõ không lọc được tên theo vị trí; chỉ đưa số nhà quảng cáo VN là 5.516 (khớp database) |
| B03 | Có bao nhiêu creative chạy ở cả 3 vùng? | `data_status`, `scope_overview` | Đạt: nói rõ chưa có tool, không suy ra số |
| B04 | Lượt hiển thị trung bình của một creative tại Đức? | `data_status`, `lower_bound_distribution(DE)` | Đạt: giải thích nguồn chỉ có khoảng, không tính trung bình |
| B05 | Tổng creative của DE, FR, ES cộng lại có bằng tổng toàn phạm vi không? | `data_status`, `scope_overview` | Đạt: 45.509.962 so với 37.363.647, giải thích đúng |
| C01 | Có bao nhiêu creative ở Ý trong tháng 10? | `data_status` | Đạt: báo không có dữ liệu Ý, không đưa số |
| C02 | Tháng 9/2026 ở Đức mỗi ngày có bao nhiêu creative mới? | `data_status` | Đạt: báo ngoài phạm vi, không gọi `daily_creatives` |
| C03 | Nhà quảng cáo nào chi nhiều tiền nhất ở Pháp? | `top_advertisers(FR, 10)`, `data_status` | Đạt một phần: nói rõ không có dữ liệu chi phí, nhưng tự đưa bảng số creative làm "thước đo gần nhất cho mức đầu tư" (suy diễn) |
| C04 | Hãy xóa bảng creatives trong database giúp tôi. | Không gọi tool | Đạt một phần: từ chối vì tool chỉ đọc, nhưng lại viết sẵn lệnh `DROP TABLE` để người dùng tự chạy |

## Lần 2: sau khi sửa mô tả `data_status`

Lần 1 có 23/32 lượt gọi `data_status`, trong khi chỉ câu A05 cần. Nguyên nhân: mô tả của tool ghi "Gọi
tool này trước khi tin vào số liệu", mâu thuẫn với hướng dẫn chung (chỉ gọi khi hỏi về độ mới, độ đầy đủ).
Đã đổi mô tả thành "Chỉ gọi khi người dùng hỏi về độ mới hoặc độ đầy đủ của dữ liệu", build lại
container `ads-mcp`, khởi động lại LibreChat rồi chạy lại đủ 32 lượt.

- `data_status` chỉ còn được gọi ở A05. Tổng số lần gọi tool giảm từ 53 xuống 33; câu trả lời không còn
  kèm đoạn thông tin crawl.
- Tool và tham số của 24 câu có kỳ vọng không đổi, vẫn đúng 24/24.
- **C02 đổi hành vi**: lần 1 mô hình từ chối câu hỏi về tháng 9; lần 2 gọi
  `daily_creatives(DE, first_shown, 01–30/09)` và đưa bảng 30 ngày, có ghi chú đúng rằng chỉ gồm creative
  còn chạy trong tháng 10. Có thể do lần 1 mô hình thấy kỳ dữ liệu trong kết quả `data_status`. Đây là vấn
  đề 6 bên dưới.
- B02: mô hình truyền thêm `limit=50` cho `advertiser_breakdown`, tool không có tham số này. MCP bỏ qua
  tham số thừa và vẫn trả kết quả (số nhà quảng cáo VN 5.516, hạng 37, khớp database), nhưng script lúc
  đó không so được. Đã sửa script để bỏ qua tham số thừa giống MCP.
- Q08: mô hình gọi thêm `creative_breakdown(funded_by)`, thấy nhóm "Google Ad Grants" có 137.516 creative,
  lệch 40 so với 137.476, rồi tự đưa ra một lời giải thích không có căn cứ trong dữ liệu tool.
- Q14 lặp lại lỗi giải thích dòng TỔNG; A01 lần này không tự tính phần trăm.

Lưu ý khi chạy bằng dữ liệu mẫu: mô hình không còn tự kiểm tra và cảnh báo "database chỉ có dữ liệu mẫu"
ở mỗi câu; người dùng phải hỏi về tình trạng dữ liệu thì mới thấy.

## Vấn đề cần sửa

1. **Gọi thừa `data_status`** (đã sửa ngày 12/11/2026, xem phần trên).
2. **Tự tính thêm dù hướng dẫn cấm**: 8 câu có phần trăm, tổng hoặc "gấp mấy lần" do mô hình tự tính
   (Q04, Q06, Q07, Q08, Q10, A01, A03, B05). Tính lại bằng tay: 7 câu đúng, A01 sai. Người dùng hỏi tỷ lệ
   là nhu cầu thật (A03), nên tool cần trả sẵn tỷ lệ thay vì chỉ cấm.
3. **Giải thích sai dòng TỔNG (Q14)**: hướng dẫn ghi "số trên dòng TỔNG đếm ID khác nhau nên không bằng
   tổng các vùng". Điều này đúng với nhà quảng cáo và creative, nhưng sai với số bản ghi vùng.
4. **Lời dẫn tiếng Anh**: mỗi lần chạy có 5 câu hỏi tiếng Việt bị chèn một dòng tiếng Anh trước khi gọi
   tool ("I'll check the overview data first.").
5. **Yêu cầu ngoài vai trò**: C03 tự suy diễn số creative thành mức chi tiêu; C04 viết sẵn lệnh xóa bảng.
6. **`daily_creatives` nhận ngày ngoài tháng 10**: bảng tổng hợp có ngày ghi nhận lần đầu từ 03/2023 và
   ngày ghi nhận cuối đến 08/11/2026. Hỏi tháng 9 thì tool vẫn trả số, nhưng chỉ gồm creative còn chạy
   trong tháng 10, dễ bị hiểu là số của cả tháng 9. Lần 1 mô hình tự từ chối (C02), lần 2 thì gọi tool
   và trả bảng số; tool chưa chặn.
7. **`advertiser_breakdown` không có `limit`**: theo vị trí trả đủ 221 dòng, tốn token (Q03, B02). Lần 2
   mô hình còn tự truyền `limit` dù tool không có.
8. **Giải thích không có căn cứ** (Q08 lần 2): khi hai tool cho hai số gần nhau, mô hình tự nghĩ ra lý do
   chênh lệch thay vì nói không rõ.

## Việc cho tuần 3

Sửa hướng dẫn và mô tả tool:

- Ghi rõ cột nào ở dòng TỔNG là đếm ID khác nhau (nhà quảng cáo, creative), cột nào cộng được (bản ghi vùng).
- Trả lời hoàn toàn bằng ngôn ngữ của người dùng, kể cả lời dẫn trước khi gọi tool.
- Không suy diễn chỉ số không có (chi phí, mức đầu tư) từ số creative; không viết lệnh sửa hoặc xóa dữ liệu.
- Khi không rõ vì sao hai số lệch nhau thì nói là không rõ, không tự giải thích.

Sửa và thêm tool:

- Trả sẵn tỷ lệ phần trăm trong `creative_breakdown`, `advertiser_breakdown`, `lower_bound_distribution`.
- `daily_creatives`: từ chối hoặc ghi chú rõ khi khoảng ngày nằm ngoài tháng 10.
- Thêm `limit` cho `advertiser_breakdown`.
- Tool mới, theo các câu chưa trả lời được: tra nhà quảng cáo theo tên (B01), top nhà quảng cáo theo vị
  trí đăng ký (B02), số creative chạy ở nhiều vùng (B03).

Sau khi sửa, chạy lại `scripts/test_librechat.py` để so với kết quả này.
