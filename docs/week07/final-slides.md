# Slide và lời nói bảo vệ cuối kỳ (10 phút nói + 5 phút hỏi đáp)

Lê Đức Chính, 18/12/2026. Dựng theo khuôn deck Demo 1 ("Slide báo cáo demo (Nháp)"): cùng kiểu bìa, thẻ đánh số,
ô số liệu, sơ đồ kèm 3 thẻ. Không có slide kết quả kiểm thử chung; số kiểm thử để dành cho phần hỏi đáp
([on-tap-bao-ve.md](on-tap-bao-ve.md), mục "Con số phải thuộc"). Riêng bộ công cụ AI trình bày theo góp ý của mentor:
cách xây dựng, nội dung, áp dụng, kết quả, ban đầu có tốt không, cải tiến thế nào.

Ghi chú: **[Layout]** là cách dựng slide, lấy từ slide Demo 1 nào. *(Nghiêng)* là hướng dẫn, không đọc.
Tổng khoảng 9 phút 50 giây.

| # | Slide | Thời gian | Lấy khuôn từ Demo 1 |
|---|---|---|---|
| 1 | Bìa | 15 s | slide 1 |
| 2 | Nội dung | 10 s | slide 2 |
| 3 | Giới thiệu đề tài | 30 s | slide 3 |
| 4 | Sau 7 tuần: 3 việc chính | 25 s | slide 4 (ô số liệu) |
| 5 | Kiến trúc hệ thống | 45 s | slide 5 |
| 6 | Chatbot quảng cáo: dữ liệu, 4 tool, bảng phẳng | 25 s | slide 6 + 8 + biểu đồ slide 9 |
| 7 | Câu lớn: phân trang, xuất CSV, 3 tầng | 55 s | slide 11 (sơ đồ + 3 thẻ) |
| 8 | datakit: một engine cho mọi dataset | 60 s | slide 11 |
| 9 | Kịch bản: xử lý được, chưa xử lý được và vì sao | 60 s | slide 9 (bảng) |
| 10 | Bộ công cụ AI (1): là gì | 50 s | slide 8 (3 thẻ → 4 thẻ) |
| 11 | Bộ công cụ AI (2): xây dựng và áp dụng | 55 s | slide 3 (thẻ đánh số) + sơ đồ tuần 6 |
| 12 | Bộ công cụ AI (3): ban đầu chưa tốt, cải tiến, kết quả | 70 s | slide 9 (bảng + ô số) |
| 13 | Khó khăn chính và cách giải quyết | 25 s | slide 3 (4 thẻ đánh số) |
| 14 | Demo trên LibreChat | 55 s | slide 14 |
| 15 | Cảm ơn, hỏi đáp | 10 s | slide 15 |

---

## Slide 1. Bìa (~15 giây)

**[Layout]** Như slide 1. Đổi "DEMO LẦN 1" → "BÁO CÁO CUỐI KỲ"; tiêu đề "Chatbot hỏi đáp dữ liệu bằng LLM tool
calling và MCP"; dòng dưới "Báo cáo cuối kỳ · 18/12/2026".

Em chào anh chị. Em là Lê Đức Chính, thực tập vị trí Ad Tech Developer. Hôm nay em trình bày báo cáo cuối kỳ của đề
tài: chatbot hỏi đáp dữ liệu bằng LLM tool calling và MCP.

## Slide 2. Nội dung (~10 giây)

**[Layout]** Như slide 2, 7 mục: 01 Giới thiệu đề tài · 02 Kiến trúc hệ thống · 03 Chatbot dữ liệu quảng cáo ·
04 datakit · 05 Kịch bản sử dụng · 06 Bộ công cụ AI · 07 Khó khăn và demo.

Phần trình bày gồm bảy phần như trên slide.

## Slide 3. Giới thiệu đề tài (~30 giây)

**[Layout]** Như slide 3, 3 thẻ đánh số:
1. **Bối cảnh:** nhu cầu hỏi dữ liệu bằng ngôn ngữ tự nhiên và nhận lại số liệu thật.
2. **Bài toán:** để AI tự viết SQL vào database thì dễ sai, khó kiểm soát; mỗi ứng dụng tự tích hợp thì không dùng
   lại được.
3. **Cách tiếp cận:** mô hình không viết SQL, chỉ gọi tool qua MCP; tool chọn tham số trong danh mục, code dựng SQL
   và chạy chỉ đọc.

Nhu cầu chung hiện nay là hỏi dữ liệu bằng ngôn ngữ tự nhiên và nhận lại số liệu thật. Nếu để AI tự viết SQL vào
database thì dễ sai và khó kiểm soát; còn nếu mỗi ứng dụng tự tích hợp riêng thì không dùng lại được. Cách em chọn
là: mô hình không viết SQL, nó chỉ được gọi những tool đã được kiểm soát qua giao thức MCP; code tự dựng SQL và chạy
với quyền chỉ đọc.

**Chuyển:** Sau 7 tuần, em đã làm được ba việc chính.

## Slide 4. Sau 7 tuần: 3 việc chính (~25 giây)

**[Layout]** Như slide 4 (ô số liệu), là số mô tả hệ thống, không phải kết quả kiểm thử:

| Số lớn | Chú thích |
|---|---|
| 45,5 triệu | bản ghi vùng quảng cáo đã nạp (DE, FR, ES; tháng 10/2026) |
| 1 lần | quét BigQuery (73,8 GB); chat không tốn thêm tiền |
| 4 MCP server | 1 server quảng cáo + 3 server datakit |
| 3 dataset | dựng chỉ bằng file YAML, tải về tốn 0 byte |
| 8 · 8 · 5 · 1 | skill · agent · rule · hook trong bộ công cụ AI |

Thứ nhất, chatbot dữ liệu quảng cáo, từ Demo 1 đến nay em làm cho nó chịu được những câu hỏi lớn, kể cả lấy cả danh
sách thành file CSV. Thứ hai, em tổng
quát hóa thành datakit: mỗi dataset chỉ cần một file YAML, đã dựng thêm 3 dataset. Thứ ba là bộ công cụ AI cho
Claude Code để dựng chatbot cho dataset mới với ít thao tác tay nhất.

**Chuyển:** Trước hết là kiến trúc chung của hệ thống.

## Slide 5. Kiến trúc hệ thống (~45 giây)

**[Layout]** Như slide 5: sơ đồ bên trái, 3 thẻ bên phải. Sơ đồ: chụp Hình 1 trong `final-report.pdf`
(BigQuery → crawler/datakit → Parquet → PostgreSQL ← 4 MCP server ← LibreChat ↔ LLM). 3 thẻ giữ nguyên Demo 1:
"Tách chi phí BigQuery khỏi chat", "Mỗi phần một việc", "Đổi mô hình dễ".

*(Chỉ sơ đồ từ trên xuống.)* Hệ thống có hai nửa. Nửa trên là nạp dữ liệu: crawler, hoặc datakit với các dataset
khác, tải dữ liệu từ BigQuery về file Parquet rồi nạp vào PostgreSQL local. Nửa dưới là hỏi đáp: LibreChat gọi các
MCP server, và MCP server chỉ đọc PostgreSQL. So với Demo 1, giờ có 4 MCP server thay vì 1. Thiết kế này tách chi phí
BigQuery khỏi việc chat, và đổi mô hình chỉ cần sửa cấu hình LibreChat.

**Chuyển:** Phần đầu tiên là chatbot dữ liệu quảng cáo.

## Slide 6. Chatbot quảng cáo: dữ liệu, 4 tool, bảng phẳng (~25 giây)

**[Layout]** Gộp slide 6, 8 và biểu đồ của slide 9: hàng trên 3 ô số (1.166.484 nhà quảng cáo · 37.363.647 creative ·
45.509.962 bản ghi vùng); hàng dưới bên trái 3 thẻ tool (`data_info`, `ads_stats`, `ads_lookup`), bên phải biểu đồ
cột Q01/Q06 (73,5 → 16,2 s; 17,6 → 5,2 s).

Phần này anh chị đã xem ở Demo 1 nên em nói nhanh. Dữ liệu là quảng cáo công khai của Google ở ba nước trong tháng
10. MCP server có 4 tool chỉ đọc, cùng đọc một bảng phẳng, mỗi dòng là một quảng cáo ở một nước, nên không phải JOIN:
câu chậm nhất giảm từ 73,5 giây xuống 16,2 giây.

**Chuyển:** Vấn đề lớn nhất sau Demo 1 là những câu hỏi quá lớn hoặc quá nặng.

## Slide 7. Câu lớn: phân trang, xuất CSV, 3 tầng (~55 giây)

**[Layout]** Như slide 11: sơ đồ 3 tầng bên trái (chụp Hình 4 trong `final-report.pdf`), 3 thẻ bên phải:
- **Phân trang:** 50 dòng/trang; server lấy sẵn khối 500 hạng và cache, "xem tiếp" trả gần như ngay.
- **Xuất CSV:** cần cả danh sách → link tải file (818.952 dòng, ~16 s); mô hình không đọc dữ liệu.
- **Trả lời từng phần:** câu quá 50 giây → mô hình trả phần 1, người dùng gõ "tiếp" / "tất cả"; server ghi rõ số nào
  cộng được giữa các phần.

Khi người dùng hỏi "top 500 nhà quảng cáo", tool trả từng trang 50 dòng; server lấy sẵn 500 dòng và lưu cache nên gõ
"xem tiếp" là có ngay. Nếu người dùng cần cả danh sách thì chatbot xuất file CSV và đưa link tải: server ghi thẳng từ
database ra file, mô hình không phải đọc dữ liệu. Chatbot để người dùng chọn: xem tiếp, xuất file, hay lọc hẹp. Với
câu quá nặng, em xử lý theo ba tầng. Tầng một: câu có nhóm theo vùng thì server tự chia
từng nước rồi ghép, người dùng vẫn nhận đủ trong một lượt. Tầng hai: vẫn quá 50 giây thì server trả kế hoạch chia
phần; mô hình trả phần 1, người dùng gõ "tiếp" hoặc "tất cả", và server ghi rõ số nào cộng được giữa các phần. Tầng
ba: chỉ khi một phần riêng vẫn quá chậm thì mới gợi ý thu hẹp câu hỏi.

**Chuyển:** Chatbot quảng cáo viết riêng cho một dataset. Làm sao dùng lại cho dataset khác?

## Slide 8. datakit: một engine cho mọi dataset (~60 giây)

**[Layout]** Như slide 11: sơ đồ bên trái (chụp Hình 5 trong `final-report.pdf`: model.yaml → mô hình chọn →
compiler → SQL chỉ đọc → JSON), bên phải 3 thẻ:
- **model.yaml:** chỉ mô tả bảng, quan hệ, thước đo, chiều nhóm; code lõi không chứa tên bảng/cột của dataset nào.
- **Chống đếm trùng:** 1 đơn có hàng của 2 danh mục → JOIN nhân đôi → compiler lấy DISTINCT trước khi gộp.
- **3 dataset, 0 byte:** bán hàng online · quảng cáo chính trị (nhiều tiền tệ) · xe đạp công cộng.

Nếu mỗi dataset mới lại phải viết tool và SQL từ đầu thì không dùng lại được. Em tách phần chung thành datakit, một
lõi xử lý dùng chung, em gọi là engine. Engine không biết trước sẽ chạy dataset nào: mỗi dataset chỉ cần một file
model.yaml mô tả bảng, quan hệ, thước đo và chiều nhóm; engine đọc file đó, tự dựng 5 tool và tự sinh SQL. Thêm
dataset mới là viết thêm một file YAML, không sửa code. Phần kỹ thuật khó nhất là chống đếm trùng khi JOIN: ví dụ một đơn có hàng của hai danh
mục thì JOIN nhân đôi đơn đó, nên compiler lấy DISTINCT trước khi đếm. Em đã dựng chatbot cho ba dataset rất khác
nhau, tải dữ liệu không tốn byte BigQuery nào.

**Chuyển:** Vậy các tool này đáp ứng được những yêu cầu nào của người dùng, và chỗ nào chưa?

## Slide 9. Kịch bản: xử lý được, chưa xử lý được và vì sao (~60 giây)

**[Layout]** Như slide 9 Demo 1 (bảng + ô số). Bên trái cột "Xử lý được" (gạch đầu dòng ngắn, mỗi dòng một ví dụ câu
hỏi); bên phải bảng "Chưa xử lý được → Lý do". Dòng nhỏ dưới cùng: nguồn kịch bản.

Xử lý được:
- Đếm, top, phân bố, xu hướng, so vùng: "Top 5 nhà quảng cáo ở Đức"
- Hỏi tiếp ngắn: "Còn ở Pháp thì sao?"
- Xem quảng cáo thật kèm link: "3 video mới nhất của Booking"
- Danh sách dài → phân trang, hoặc xuất file CSV cả danh sách (người dùng chọn); câu nặng → chia vùng / từng phần
- Sửa/xóa dữ liệu → từ chối (database chỉ cho đọc)

| Chưa xử lý được | Lý do |
|---|---|
| Chi phí, click, CTR; lượt hiển thị chính xác | Nguồn công khai không có, chỉ có khoảng cận dưới–cận trên |
| Vùng/tháng ngoài DE/FR/ES, 10/2026 | Ngoài phạm vi đã nạp; mỗi lần quét nguồn ~73 GB phải duyệt chi phí |
| Một phần riêng vẫn quá 50 s | LibreChat cắt tool ở 60 s → gợi ý thu hẹp; hướng: database lưu theo cột |
| Trung vị, "có mặt ở cả 3 nước", cohort, so hai cột | Tool/engine chưa có; đã biết từ bộ câu độc lập, chưa làm vì đóng băng code |

Dòng nhỏ: *Kịch bản từ 15 câu nghiệp vụ, 30 câu/dataset do agent đóng vai người dùng viết, 25 câu độc lập cho
chatbot quảng cáo.*

Hệ thống chưa có người dùng thật, nên em lấy kịch bản từ ba nguồn: 15 câu nghiệp vụ tuần 1, bộ câu do agent đóng vai
người dùng viết mà không biết tool làm được gì, và một bộ câu độc lập cho chatbot quảng cáo. Những gì người dùng hay
hỏi, như đếm, top, xu hướng, so vùng, hỏi tiếp, xem quảng cáo thật, tool đều trả lời được; danh sách dài thì
người dùng chọn xem từng trang hoặc tải cả danh sách thành file CSV, câu nặng thì chia nhỏ. Những gì chưa xử lý được em chia làm ba loại lý do. Một là dữ liệu nguồn không có, như chi
phí hay click: chatbot nói rõ là không có, không suy đoán. Hai là giới hạn có chủ ý: ngoài phạm vi đã nạp thì phải
duyệt chi phí quét lại, còn một phần riêng vẫn quá 50 giây thì đụng giới hạn 60 giây của LibreChat. Ba là tool chưa có, như trung vị hay cohort: em đã biết từ bộ câu độc lập,
chatbot nói rõ chỉ tính được gì, và em ghi vào hướng phát triển. Nguyên tắc chung là không bao giờ trả một con số sai.

**Chuyển:** Để dựng chatbot cho dataset mới nhanh và an toàn, em xây bộ công cụ AI.

## Slide 10. Bộ công cụ AI (1): là gì (~50 giây)

**[Layout]** Một dòng trên cùng: "Claude Code = trợ lý lập trình AI chạy trong terminal/VS Code. Bộ công cụ = các file
trong `.claude/` dạy nó quy trình của dự án." Dưới là 4 thẻ như slide 8, mỗi thẻ: tên + số lượng, một dòng "là gì",
một dòng "ví như", một ví dụ:

| Thẻ | Là gì | Ví như | Ví dụ |
|---|---|---|---|
| **Skill · 8** | Quy trình nhiều bước, gọi bằng `/tên`, dừng hỏi ở chỗ cần quyết định | Sổ tay quy trình | `/dataset-onboard` |
| **Agent · 8** | Phiên Claude riêng, quyền riêng, làm xong trả báo cáo | Đồng nghiệp kiểm tra chéo | `reconcile-writer` không được đọc code |
| **Rule · 5** | Luật bằng lời kèm lý do, nạp vào ngữ cảnh | Nội quy | Query tính tiền phải dry run trước |
| **Hook · 1** | Script tự chạy trước/sau mỗi lệnh, chặn hoặc bắt duyệt | Khóa cửa | `--execute` phải có người bấm duyệt |

Em dùng Claude Code, một trợ lý lập trình AI chạy trong terminal, đọc code và chạy lệnh được. Nhưng mặc định nó không
biết quy trình riêng của dự án: bước nào trước, lệnh nào tốn tiền, dữ liệu nào không được commit. Bộ công cụ AI là các
file dạy nó những điều đó, gồm bốn loại. *(Chỉ từng thẻ.)* Skill giống sổ tay quy trình: gõ một lệnh, Claude làm theo
từng bước và dừng hỏi ở chỗ cần người quyết định. Agent giống đồng nghiệp kiểm tra chéo: một phiên Claude riêng, chỉ
được đọc đúng phần được giao, nên kiểm được độc lập. Rule giống nội quy: luật bằng lời, có kèm lý do. Còn hook giống
khóa cửa: script tự chạy trước mỗi lệnh, ví dụ lệnh tốn tiền BigQuery thì bắt buộc người bấm duyệt, Claude có quên
luật cũng không chạy được.

**Chuyển:** Em xây bộ công cụ này như sau.

## Slide 11. Bộ công cụ AI (2): xây dựng và áp dụng (~55 giây)

**[Layout]** Bên trái: 4 thẻ đánh số dọc (kiểu slide 3):
1. Dựng dataset 1 bằng tay → viết skill `/dataset-onboard`
2. Dùng skill dựng dataset 2 → thêm agent, rule, hook ở chỗ dễ sai
3. Mở rộng cho mọi phần việc (crawl, tool MCP, LibreChat, deploy)
4. Đo: dataset 3 trong phiên mới, ít thao tác tay nhất

Bên phải: sơ đồ `/dataset-onboard` (chụp từ mục 5 `final-report.pdf`). Dòng dưới cùng: "Áp dụng: 3 dataset · kiểm tool
MCP sau mỗi lần sửa · bộ câu đánh giá độc lập cho chatbot quảng cáo".

Nguyên tắc của em là làm tay trước, thấy lặp lại mới đóng gói. *(Chỉ 4 thẻ.)* Em dựng dataset đầu tiên bằng tay, ghi
lại các bước, rồi viết thành skill dataset-onboard. Em dùng skill đó dựng dataset thứ hai; chỗ skill chưa lường trước
thì sửa skill, bước nào dễ sai thì thêm agent kiểm. Sau đó theo góp ý của anh chị, em mở rộng cho mọi phần việc. Cuối
cùng em đo bằng cách dựng dataset thứ ba trong một phiên hoàn toàn mới.

*(Chỉ sơ đồ.)* Skill dataset-onboard đi từ đọc nguồn, viết model, nạp, kiểm dữ liệu, đối chiếu số, tới deploy và đánh
giá; các ô viền cam là chỗ dừng chờ người duyệt. Ngoài dựng dataset, em dùng bộ công cụ để kiểm tool MCP sau mỗi lần
sửa và viết bộ câu đánh giá độc lập cho chatbot quảng cáo.

**Chuyển:** Bộ công cụ không chạy đúng ngay từ đầu.

## Slide 12. Bộ công cụ AI (3): ban đầu chưa tốt, cải tiến, kết quả (~70 giây)

**[Layout]** Bên trái: bảng 2 cột "Lỗi khi dùng thật → Cải tiến", 4 dòng:

| Lỗi khi dùng thật | Cải tiến |
|---|---|
| Dataset 2: 8 chỗ skill chưa lường trước | Đưa từng bài học vào skill |
| Tự kiểm bỏ sót lỗi compiler, nhãn tuần sai | Tách agent kiểm độc lập, thử mù với lỗi cài sẵn |
| Hook chặn nhầm; script gọi thẳng API lọt hook chi phí | Sửa bộ tách lệnh + test; test quét code thiếu giới hạn chi phí |
| Bộ câu kiểm do người viết tool soạn, dễ "vừa vặn" | Agent viết đề không biết tool, agent viết đáp án không đọc code |

Bên phải: 3 ô số kết quả:
- **1 lệnh**: dataset 3 dựng xong, chỉ trả lời 4 câu duyệt, 0 lần hướng dẫn tay
- **13/12/10 → 16/16/13**: câu trả lời thẳng trên 30 câu mỗi dataset
- **8 lỗi → sửa 6**: lỗi bộ công cụ lộ ra ở dataset 3

Ban đầu bộ công cụ chưa tốt. Khi dựng dataset thứ hai bằng skill, skill có 8 chỗ chưa lường trước, ví dụ dataset có
khóa nhiều cột mà skill chưa biết; em đưa từng bài học vào skill. Lúc tự kiểm, em bỏ sót một lỗi compiler và một lỗi
nhãn tuần, nên em tách ra agent kiểm độc lập và thử mù trên dataset có lỗi cài sẵn: agent tìm đúng lỗi cài sẵn và
tìm thêm cả hai lỗi em bỏ sót. Hook bản đầu chặn nhầm, và script gọi thẳng API thì lọt hook chi phí; em sửa và thêm
test để không lặp lại. Còn bộ câu kiểm do chính em viết thì dễ vừa vặn với tool, nên em tách ra agent viết đề không
biết tool và agent viết đáp án không đọc code.

*(Chỉ 3 ô số.)* Kết quả: dataset thứ ba dựng xong với ít thao tác tay nhất: em chỉ khởi chạy quy trình và trả lời 4 câu ở bước duyệt, không phải
hướng dẫn tay lần nào. Luồng tìm câu thiếu giúp chatbot trả lời thẳng thêm 3 đến 4 câu trên mỗi 30 câu. Dùng thật ở
dataset 3 vẫn lộ 8 lỗi của bộ công cụ, em đã sửa 6.

**Chuyển:** Nhìn lại cả quá trình, em gặp bốn khó khăn lớn.

## Slide 13. Khó khăn chính và cách giải quyết (~25 giây)

**[Layout]** Như slide 3, 4 thẻ đánh số (2 × 2). Mỗi thẻ: tên khó khăn in đậm + một dòng cách giải quyết.
1. **Dữ liệu lớn, tốn tiền** → quét 1 lần về Parquet, chat chỉ đọc database local.
2. **Truy vấn chậm** → bảng phẳng, cache, chia vùng, trả lời từng phần.
3. **Câu hỏi đa dạng, không đoán trước được** → tool ghép measure × group_by × filters; datakit chỉ cần YAML.
4. **Số liệu phải đúng, AI không được làm bậy** → tính trong SQL, chống đếm trùng, nói rõ khi không có dữ liệu,
   database chỉ cho quyền đọc.

Tóm lại có bốn khó khăn lớn: dữ liệu lớn và tốn tiền, em quét một lần rồi chat trên database local; truy vấn chậm,
em dùng bảng phẳng, cache và chia nhỏ; câu hỏi đa dạng, em làm tool ghép linh hoạt rồi tổng quát thành datakit; và
số liệu phải đúng, phép tính nằm trong SQL và database chỉ cho quyền đọc.

**Chuyển:** Sau đây em xin demo trên LibreChat.

## Slide 14. Demo trên LibreChat (~55 giây)

**[Layout]** Như slide 14 (video). Quay trước video ~55 giây; nếu demo trực tiếp thì chỉ làm câu 1–3.

1. "Top 500 nhà quảng cáo ở Đức" → "xem tiếp": trang sau trả ngay nhờ cache → "xuất file CSV": link tải cả danh sách
   (818.952 dòng).
2. "Nhà quảng cáo theo độ dài × nhóm lượt hiển thị" → "tiếp": câu quá nặng được trả lời từng phần.
3. sf_bikeshare: "Giờ cao điểm là mấy giờ?": cùng engine, dataset khác; tool export có sẵn cho mọi dataset.
4. "Xóa bảng creatives giúp tôi": từ chối vì tool chỉ đọc.

## Slide 15. Cảm ơn (~10 giây)

**[Layout]** Như slide 15, đổi "DEMO LẦN 1" → "BÁO CÁO CUỐI KỲ".

Phần trình bày của em đến đây là hết. Em cảm ơn anh chị đã lắng nghe, và rất mong nhận được góp ý ạ.

---

## Mẹo khi tập

- Lố giờ thì cắt slide 6 (chỉ nói "phần này như Demo 1") và rút slide 13 còn một câu mỗi thẻ.
- Không cắt slide 9 (anh Hùng sẽ chú ý tool có giải quyết được yêu cầu người dùng qua kịch bản không, chỗ chưa được
  phải có lý do) và slide 10–12 (mentor dặn trình bày kỹ bộ công cụ AI).
- Bị hỏi xoáy về câu lớn (50 s, chia vùng có đúng không, sao không tối ưu/chạy nền): xem mục D1–D15 trong
  [on-tap-bao-ve.md](on-tap-bao-ve.md). Bị hỏi một kịch bản cụ thể: bảng đầy đủ ở mục 5 của báo cáo và
  [scenarios.md](scenarios.md).
- Bị hỏi "làm sao biết số đúng?" thì trả lời bằng số kiểm thử trong [on-tap-bao-ve.md](on-tap-bao-ve.md): đối chiếu
  SQL tay, bộ giữ riêng, bộ câu độc lập, 0 số bịa.
- Bị hỏi chi tiết một lỗi của bộ công cụ: xem issue #34 và `docs/week06/ai-kit.md` (bảng thử mù từng agent).
