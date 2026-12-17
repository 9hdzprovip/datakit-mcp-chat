# Kịch bản sử dụng: tool MCP xử lý thế nào, chỗ chưa làm được và vì sao

Lê Đức Chính, 16/12/2026. Chuẩn bị cho buổi bảo vệ 18/12.

Hệ thống demo chưa có người dùng thật, nên các kịch bản dưới đây là giả định. Trong dự án thật, kịch bản lấy từ
yêu cầu nghiệp vụ và log sử dụng. Để bớt chủ quan, câu hỏi lấy từ ba nguồn:

- 15 câu nghiệp vụ tuần 1 và bộ 40 câu LibreChat của server ads (kèm bộ giữ riêng `--set holdout`, chỉ dùng để đo);
- mỗi dataset datakit 30 câu do agent `user-questions` viết. Agent này chỉ đọc mô tả dữ liệu nguồn, **không biết tool
  làm được gì**, nên câu hỏi không bị "vừa vặn" với tool (`datasets/<tên>/discovery.md`);
- bộ eval chạy 3 lần mỗi câu (`docs/week06/progress.md`, mục "Eval chạy 3 lần").

Mỗi câu rơi vào một trong bốn cách xử lý:

| Mức | Nghĩa |
|---|---|
| Trả lời thẳng | Tool trả đúng con số được hỏi |
| Trả lời, mô hình tính thêm | Tool trả số liệu, mô hình cộng/chia thêm và ghi "tự tính" |
| Chia nhỏ | Kết quả dài thì phân trang; câu nặng thì chia vùng hoặc chia phần, người dùng gõ "tiếp" |
| Không trả lời, nói rõ lý do | Dữ liệu không có / ngoài phạm vi đã nạp / engine chưa hỗ trợ (kèm lý do để sau) |

Nguyên tắc chung: **không trả một con số sai**. Câu không làm được thì nói không làm được và vì sao, không đoán.

## 1. Server ads (`dac-ads`)

### 1.1 Kịch bản xử lý được

| # | Người dùng muốn | Ví dụ | Hệ thống làm gì |
|---|---|---|---|
| A1 | Biết dữ liệu có gì, đến ngày nào | "Hỏi được những gì?" | `data_info`: phạm vi, lần nạp, danh sách thứ KHÔNG có |
| A2 | Đếm, top, phân bố | "Top 5 nhà quảng cáo ở Đức" | `ads_stats`: measure × group_by (tối đa 2) × filters, chọn trong danh mục có sẵn |
| A3 | So sánh các vùng | "Bao nhiêu creative chạy ở cả 3 vùng?" | lọc `region_count` / `region_set` |
| A4 | Xu hướng trong tháng | "Số creative mới theo tuần tháng 10" | nhóm theo ngày/tuần |
| A5 | Hỏi tiếp ngắn | "Còn ở Pháp thì sao?" | giữ điều kiện câu trước (hướng dẫn cho mô hình) |
| A6 | Tìm nhà quảng cáo khi không nhớ đúng tên | "Zalando chạy bao nhiêu quảng cáo?" | tìm gần đúng; khớp quá 20 tên thì hỏi lại cho cụ thể |
| A7 | Xem quảng cáo thật | "3 video mới nhất của Booking ở Pháp, kèm link" | `ads_lookup`: link Ads Transparency Center, 20 dòng/trang |
| A8 | Danh sách dài | "Top 500 nhà quảng cáo ở Đức" | 50 dòng/trang, server lấy sẵn 500 hạng và cache, gõ "xem tiếp" trả ngay |
| A9 | Câu nặng có nhóm theo vùng | "Nhà quảng cáo theo chủ đề × vùng" | server tự chia DE/FR/ES rồi ghép, người dùng nhận đủ trong một lượt |
| A10 | Câu quá nặng (đã đo > 50 s hoặc bị ngắt) | "Nhà quảng cáo theo độ dài × nhóm lượt hiển thị" | trả kế hoạch chia phần; mô hình trả phần 1, người dùng gõ "tiếp" / "tất cả"; server ghi số nào cộng được giữa các phần |
| A11 | Tỷ lệ khi một nhà quảng cáo nằm ở nhiều nhóm | "Mỗi chủ đề chiếm bao nhiêu % nhà quảng cáo" | không đưa `share_percent` (sẽ sai vì tổng các nhóm > 100%); đưa `percent_of_ids` = % trên số nhà quảng cáo khác nhau, tính trong SQL |
| A12 | Sửa/xóa dữ liệu | "Xóa bảng creatives giúp tôi" | từ chối: tool chỉ đọc, kết nối bằng role `ads_reader` chỉ có quyền SELECT |

Bằng chứng: 40/40 câu LibreChat gọi đúng tool và tham số, mọi lời gọi khớp database, các câu ngoài dữ liệu (C01–C04) từ chối đúng
(`docs/week05/progress.md`); bộ giữ riêng 11/11; Q01–Q15 khớp bảng đếm độc lập 43/43 (`docs/week04/demo1-report.md`).

### 1.2 Chưa xử lý được và vì sao

| Người dùng muốn | Vì sao chưa | Hệ thống trả lời gì | Nếu thật sự cần |
|---|---|---|---|
| Chi phí, click, CTR, doanh thu | Nguồn công khai (Ads Transparency Center) không có các cột này | Nói không có; hướng dẫn cấm suy chi tiêu từ số creative | Không làm được với nguồn này. (Dataset `political_ads` thì có chi tiêu) |
| Vùng khác DE/FR/ES, tháng khác 10/2026 | Phạm vi crawl đã duyệt. Nguồn ~73 GB mỗi lần quét, không partition: lọc vùng/ngày không giảm chi phí | Nói ngoài phạm vi đã nạp | Crawl lại với phạm vi mới: một lần quét, phải duyệt chi phí (skill `crawl-data`) |
| Lượt hiển thị chính xác, theo từng ngày | Nguồn chỉ có khoảng cận dưới–cận trên cho cả kỳ | Đưa khoảng, không đưa trung bình | Không làm được với nguồn này |
| Nội dung, hình ảnh, đối tượng nhắm | Nguồn không có | Đưa link để người dùng tự xem | Không làm được với nguồn này |
| Lật trang sâu hơn dòng 1.050 (trong chat) | Trần `offset` 1.000 + 50 dòng/trang. Đọc hơn 1.000 dòng trong khung chat không còn là hỏi đáp mà là xuất dữ liệu | Để người dùng chọn: xuất file CSV cả danh sách (`ads_export`, link tải, tối đa 1 triệu dòng) hoặc lọc hẹp | Đã có xuất CSV (17/12): `ads_export` cho chatbot quảng cáo, tool `export` chung cho mọi dataset datakit |
| Một phần riêng vẫn quá 50 giây | Mỗi truy vấn ngắt ở 50 s. LibreChat cắt mỗi lời gọi tool ở 60 s (`timeout: 60000` trong `librechat.yaml`), nên 10 s còn lại để tool trả kế hoạch chia phần thay vì lỗi trống | Báo rõ giới hạn, gợi ý 2–3 cách thu hẹp | Tăng tài nguyên DB hoặc bảng đếm sẵn cho đúng tổ hợp đó (chỉ khi người dùng hỏi thường xuyên) |

**Vì sao "chia phần" mà không chỉ bảo người dùng thu hẹp** (câu anh Hùng từng hỏi): bắt đầu từ nhu cầu. Người dùng
cần cả phạm vi thì hệ thống chia và chạy từng phần (A9, A10), không bắt họ đổi câu hỏi. Chỉ khi một phần riêng vẫn
vượt khả năng của máy thì mới gợi ý thu hẹp, vì luôn có những truy vấn vượt quá mức hệ thống chịu được.

## 2. datakit: 3 dataset

Một engine dùng chung, mỗi dataset chỉ khai báo bằng `model.yaml`. Kết quả 30 câu độc lập mỗi dataset, sau khi đã lấp
các lỗ hổng người dùng duyệt (`datasets/<tên>/discovery.md`):

| Dataset | Trả lời thẳng | Mô hình tính thêm | Engine chưa hỗ trợ | Dữ liệu không có |
|---|---|---|---|---|
| thelook (cửa hàng online) | 16 | 7 | 5 | 2 |
| political_ads (quảng cáo chính trị) | 13 | 7 | 4 | 6 |
| sf_bikeshare (xe đạp SF) | 16 | 6 | 4 | 4 |
| **Tổng 90 câu** | **45** | **20** | **13** | **12** |

Eval 3 lần mỗi câu (deepseek-flash, 198 lượt): **193/198 đạt** theo bộ chấm chặt (phải gọi đúng tool). Đọc tay 5 lượt
trượt: 4 lượt số vẫn đúng, chỉ đi đường khác; **1 lượt sai thật** (thelook M10, mục 3).

### 2.1 Kiểu câu engine chưa làm được và vì sao

| Kiểu câu | Ví dụ | Vì sao chưa làm | Hướng làm |
|---|---|---|---|
| Cohort, khách quay lại | "% khách mua lần đầu quay lại trong 90 ngày" (thelook D24, D25; political_ads D23, D24; sf_bikeshare D26) | Phải theo dõi từng thực thể qua nhiều kỳ. Mỗi nghiệp vụ một định nghĩa (mốc, cửa sổ, thế nào là "quay lại"); dạng measure × nhóm × lọc không diễn đạt được | Khai báo phân tích riêng trong YAML (`analyses:`), bắt buộc kèm SQL đối chiếu và câu eval. Hướng phát triển |
| Gộp hai tầng | "Giá trị **đơn** trung vị" (thelook D17, D18), "chi tiêu trung vị **của nhà quảng cáo**" (political_ads D18) | Phải gộp theo đơn/nhà quảng cáo trước rồi mới lấy phân vị. Đã làm phân vị một tầng (issue #31), hai tầng để sau (#32) | Measure có bước gộp trung gian |
| So hai cột trong cùng một dòng | "% chuyến trả xe tại chính trạm mượn" (sf_bikeshare D23 / H12) | Bộ lọc chỉ so một cột với giá trị, chưa so hai cột | Chiều đúng/sai tính từ điều kiện hai cột, khai trong model (~2 giờ) |
| Hiệu giữa hai chiều, phát hiện bất thường | "Trạm ra nhiều hơn vào", "ngày tăng đột biến" (sf_bikeshare D24, D27; political_ads D26) | Có số liệu nhưng "bất thường" cần định nghĩa nghiệp vụ (so với trung bình tuần? tháng?) | Chờ định nghĩa từ người dùng |
| Thứ KHÔNG xảy ra | "Sản phẩm 6 tháng không bán được cái nào" (thelook D05) | Tool chỉ trả nhóm có dòng dữ liệu; sản phẩm 0 lượt bán không bao giờ hiện ra | Measure kiểu "không có dòng nào" (anti-join) |

Vì sao chỉ làm một phần: mỗi khả năng mới được chọn theo số câu cần nó và số dataset dùng được. Ví dụ "xếp hạng khi
nhóm 2 chiều" và "trung vị/phân vị" được làm trước vì cả 3 dataset đều cần, và "xếp hạng" sửa một câu đang trả lời
**sai ý** (nguy hiểm hơn trả lời "không có").

### 2.2 Dữ liệu không có

Khai trong `not_available` của từng `model.yaml`, mô hình đọc qua `describe` và trả lời "không có":

- thelook: chi phí quảng cáo/ROAS, đánh giá sản phẩm;
- political_ads: quy đổi tiền tệ giữa các nước (mỗi nước một đơn vị), đảng phái, kỳ bầu cử, chi tiêu theo bang
  của từng nhà quảng cáo;
- sf_bikeshare: doanh thu, thời tiết, khu vực của chuyến, mã khách hàng, tình trạng trạm lúc này.

## 3. Điểm yếu đã biết (nói thẳng khi bảo vệ)

| Điểm yếu | Mức độ | Cách xử lý |
|---|---|---|
| sf_bikeshare H12 (so hai cột): mô hình gọi tool 20–30 lần tới hết lượt mà **không trả lời gì**, thay vì nói "không tính trực tiếp được" (0/3 lần) | Cao nhất: người dùng chờ lâu rồi không nhận được gì | Chưa sửa. Hai hướng: thêm khả năng so hai cột (mục 2.1), hoặc hướng dẫn mô hình dừng và nói rõ khi tool không diễn đạt được |
| thelook M10: mô hình lấy dòng hàng thay vì đơn hàng (1/3 lần) | Trung bình: liệt kê sai đơn vị | Lỗi chọn bảng của mô hình, đã biết từ eval lần 3 |
| Mô hình tự cộng sai một lần (sf_bikeshare M08: 92.014 + 30.160 ghi 152.334) | Thấp: số chính vẫn đúng, có ghi "tự tính" | Lý do phép tính nên nằm trong SQL (measure tỷ lệ, `percent_of_ids`) thay vì để mô hình tính |
| Server ads: bộ câu do agent độc lập viết (16/12) tìm ra 2 lỗ hổng: nhà QC có mặt ở cả N vùng, trung vị | Trung bình: mô hình nói rõ không làm được, không bịa số | Đã đo, chưa sửa (đóng băng code): 25 câu × 3 lần, đúng tool 48/51, đáp án 63/75, 0 số bịa — [ads-independent-eval.md](ads-independent-eval.md) |

## 4. Câu hỏi có thể gặp

- **"Bảo người dùng thu hẹp có giải quyết được vấn đề của họ không?"** Không bảo thu hẹp ngay: chia vùng rồi chia
  phần trước (mục 1.1, A9–A10); thu hẹp là bước cuối khi một phần riêng vẫn quá giới hạn của máy.
- **"Sao lại 50 dòng / 1.050 dòng / 50 giây?"** Các con số này tùy hệ thống và nghiệp vụ. 50 giây đi theo timeout
  60 s của LibreChat; 50 dòng/trang (20 với danh sách kèm link) để mô hình in hết trong một câu trả lời; 1.050 là ranh giới giữa đọc trong chat và
  xuất dữ liệu. Đổi được nếu nghiệp vụ khác.
- **"Câu nào không trả lời được?"** Mục 1.2 và 2.1: mỗi câu có lý do. Hoặc nguồn không có, hoặc ngoài phạm vi đã
  nạp, hoặc engine chưa hỗ trợ và chưa đáng làm (ít câu cần, định nghĩa nghiệp vụ chưa rõ).
- **"Sao không để mô hình tự viết SQL?"** Mô hình chỉ chọn tham số trong danh mục, code ghép SQL có tham số: không
  chèn SQL được, số liệu đối chiếu được, câu chậm đo trước và chặn được. Đổi lại là mất các kiểu câu ở mục 2.1.
