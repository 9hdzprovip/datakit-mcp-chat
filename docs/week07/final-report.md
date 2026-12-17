# Báo cáo cuối kỳ: chatbot hỏi đáp dữ liệu bằng LLM tool calling và MCP

Lê Đức Chính, bảo vệ ngày 18/12/2026.

Hệ thống chạy end-to-end trên máy local. Người dùng hỏi bằng tiếng Việt hoặc tiếng Anh trên LibreChat, mô hình gọi
tool qua MCP server, tool đọc PostgreSQL local, và câu trả lời luôn kèm số liệu thật cùng phạm vi dữ liệu đã dùng.
Từ Demo 1 (27/11) đến nay, em làm thêm ba việc:

1. **Chatbot quảng cáo chịu được câu lớn:** phân trang; cần cả danh sách thì xuất file CSV; tự chia theo vùng, câu
   quá nặng thì trả lời từng phần; tính phần trăm đúng cả khi một nhà quảng cáo nằm ở nhiều nhóm cùng lúc.
2. **datakit:** tổng quát hóa thành một lõi xử lý dùng chung (engine) cho mọi dataset. Mỗi dataset chỉ cần mô tả
   bằng một file YAML; engine đọc file đó, tự sinh tool MCP và câu SQL, không viết code riêng. Đã dựng chatbot cho 3
   dataset BigQuery khác; khả năng mới (như xuất CSV) viết một lần trong engine là mọi dataset đều có.
3. **Bộ công cụ AI cho Claude Code** (skill, agent, rule, hook) cho mọi phần việc của dự án, để dựng chatbot cho
   dataset mới với ít thao tác tay nhất.

## 1. Bài toán

Nhu cầu: hỏi dữ liệu của một hệ thống bằng ngôn ngữ tự nhiên và nhận lại số liệu thật. Nếu để AI tự viết SQL vào
database, hoặc mỗi ứng dụng tự tích hợp riêng, thì dễ sai, khó kiểm soát và không dùng lại được.

Cách tiếp cận: mô hình AI **không viết SQL**, chỉ gọi những tool đã được kiểm soát qua giao thức MCP. Tool chọn tham
số trong danh mục cố định, code tự dựng SQL và chạy chỉ đọc. Mọi phép tính nằm trong SQL, không để mô hình tự tính,
nên số liệu kiểm chứng được bằng SQL viết tay độc lập. Hệ thống còn phải đủ nhanh để chat và dùng lại được cho ứng
dụng AI khác (nhờ chuẩn MCP) cũng như cho dataset khác (datakit).

## 2. Kiến trúc

```text
BigQuery (dữ liệu công khai)
   │  ads: quét 1 lần (73,8 GB)        3 dataset khác: đọc bảng miễn phí (0 byte)
   ▼
Crawler Python / datakit ──► file Parquet local ──► PostgreSQL local
                                                       ads: advertisers, creatives, creative_regions, ad_facts
                                                       ds_thelook, ds_political_ads, ds_sf_bikeshare
                                                          ▲  chỉ đọc (role ads_reader)
LibreChat (DeepSeek) ──MCP/HTTP──► dac-ads (4 tool)  ─────┤
                                 ► 3 server datakit (5 tool chung) ─┘
```

- Chỉ crawler gọi BigQuery. MCP server chỉ đọc database local, nên chat không tốn tiền BigQuery.
- Mỗi phần làm một việc: crawler lo dữ liệu, MCP server lo truy vấn an toàn, LibreChat lo giao diện và gọi mô hình.
  Đổi mô hình chỉ cần sửa cấu hình LibreChat.
- Toàn bộ chạy bằng Docker Compose: PostgreSQL, 4 MCP server, LibreChat.

## 3. Chatbot dữ liệu quảng cáo

### Dữ liệu

| Hạng mục | Nội dung |
|---|---|
| Nguồn | Google Ads Transparency Center (BigQuery công khai), ~73 GB mỗi lần quét, không partition |
| Phạm vi | 3 vùng DE, FR, ES; quảng cáo chạy ít nhất 1 ngày trong tháng 10/2026 |
| Đã nạp | 1,17 triệu nhà quảng cáo, 37,4 triệu creative, 45,5 triệu bản ghi vùng; database 17 GB |

### 4 tool chỉ đọc

| Tool | Dùng cho |
|---|---|
| `data_info` | Phạm vi dữ liệu, lần nạp gần nhất, những gì không hỏi được |
| `ads_stats` | Đếm, top, tỷ lệ, theo ngày/tuần: 5 measure × 19 chiều nhóm × 22 bộ lọc |
| `ads_export` | Như `ads_stats` nhưng xuất toàn bộ kết quả ra file CSV, trả link tải (tối đa 1 triệu dòng) |
| `ads_lookup` | Nhà quảng cáo, danh sách creative kèm link xem quảng cáo thật |

### Kết quả dài: phân trang và xuất CSV (làm thêm sau Demo 1)

Danh sách nhà quảng cáo ở Đức có 818.952 dòng. Người hỏi "top 500" có thể muốn đọc lướt trong chat, hoặc muốn lấy
cả danh sách để phân tích tiếp; hai nhu cầu này được tách thành hai cách trả:

- **Đọc trong chat: phân trang.** Mỗi trang 50 dòng; server lấy sẵn khối 500 hạng và cache, gõ "xem tiếp" trả gần
  như ngay. Lật trang có giới hạn (offset tối đa 1.000, tức tới dòng ~1.050): quá mức đó không còn là hỏi đáp mà là
  lấy dữ liệu. Thứ hạng sâu trong bảng cũng ít ý nghĩa vì hàng nghìn nhóm có cùng giá trị, và mỗi trang tốn một bước
  của mô hình.
- **Lấy toàn bộ: xuất file CSV** (tool `ads_export`, cùng tham số với `ads_stats`). Server chạy câu SQL bằng tài khoản
  chỉ đọc và ghi thẳng kết quả từ PostgreSQL ra file bằng `COPY`, không giữ cả kết quả trong bộ nhớ; mô hình chỉ nhận
  link tải, số dòng và 5 dòng đầu, không đọc dữ liệu nên không tốn token. File tối đa 1 triệu dòng (giới hạn của
  Excel), mã UTF-8 có BOM để Excel đọc đúng dấu, link hết hạn sau 24 giờ. Đo thật: toàn bộ 818.952 nhà quảng cáo ở
  Đức, file 44 MB, khoảng 16 giây.
- **Người dùng chọn cách nhận.** Nói rõ muốn file thì xuất luôn; hỏi "top 500" thì trả trang đầu rồi đưa ba lựa chọn
  (xem tiếp, xuất CSV, lọc hẹp); hỏi hạng sâu hơn giới hạn lật trang thì hỏi xuất CSV hay lọc hẹp.

### Câu quá nặng: chia nhỏ theo 3 tầng

1. Câu có nhóm theo vùng: server tự chia DE/FR/ES rồi ghép, người dùng nhận đủ trong một lượt.
2. Vẫn quá 50 giây (hoặc đã đo là chậm): trả kế hoạch chia phần; mô hình trả phần 1, người dùng gõ "tiếp" hoặc
   "tất cả"; server ghi rõ số nào cộng được giữa các phần.
3. Một phần riêng vẫn quá 50 giây: báo rõ giới hạn, gợi ý 2–3 cách thu hẹp.

Giới hạn 50 giây đặt theo LibreChat: mỗi lời gọi tool bị cắt ở 60 giây, 10 giây còn lại để tool trả kế hoạch chia
phần thay vì một lỗi trống.

### Phần trăm khi một nhà quảng cáo nằm ở nhiều nhóm

Ví dụ câu "mỗi chủ đề chiếm bao nhiêu % nhà quảng cáo?". Giả sử có 100 nhà quảng cáo; 60 người chạy quảng cáo du
lịch, 50 người chạy quảng cáo mua sắm (10 người chạy cả hai).

- Cách tính thông thường "% trên tổng" lấy mẫu số là tổng các nhóm: 60 + 50 = 110. Du lịch ra 54,5%, nhưng 110
  không phải số nhà quảng cáo, nên con số này sai nghĩa.
- Tool chỉ trả "% trên tổng" khi mỗi nhà quảng cáo nằm ở đúng một nhóm (vd. nhóm theo nước đăng ký), khi đó các phần
  trăm cộng lại đúng 100%.
- Khi một nhà quảng cáo có thể nằm ở nhiều nhóm (chủ đề, vùng hiển thị), tool tính phần trăm trên số nhà quảng cáo
  khác nhau (100): du lịch 60%, mua sắm 50%, và ghi chú rằng cộng lại có thể vượt 100%. Mẫu số được đếm bằng SQL,
  mô hình không tự tính.

## 4. datakit: chatbot cho dataset bất kỳ

**Vấn đề:** chatbot quảng cáo viết riêng cho một dataset. Mỗi dataset mới lại phải viết tool, SQL, hướng dẫn cho mô
hình từ đầu.

**Cách giải quyết:** tách phần chung thành một lõi xử lý dùng chung (engine). Engine không chứa gì riêng của dataset
nào; nó đọc file mô tả của dataset rồi tự sinh tool và SQL. Mỗi dataset chỉ mô tả bằng `model.yaml`: bảng và khóa, quan hệ,
thước đo (đếm, tổng, trung bình, trung vị…), chiều nhóm (danh mục, thời gian…). Code lõi không chứa tên bảng/cột của
dataset nào (có test kiểm). 5 tool chung: `describe`, `query`, `export`, `records`, `values`. Tool `export` dùng lại
đúng câu SQL mà compiler sinh cho `query`, chỉ bỏ giới hạn một trang, nên không phải sửa compiler và cả 3 dataset có
xuất CSV cùng lúc (đối chiếu: 27.145 tuyến xe đạp trong file khớp SQL viết tay).

Điểm kỹ thuật chính là **chống đếm trùng khi JOIN**. Ví dụ "số đơn theo danh mục": một đơn có hàng của 2 danh mục
thì JOIN nhân đôi dòng. Compiler lấy DISTINCT theo (nhóm, khóa dòng gốc) trước khi gộp, và khi một dòng có thể nằm ở
nhiều nhóm thì không trả "% trên tổng".

| Dataset | Dữ liệu | Thách thức riêng |
|---|---|---|
| `thelook_ecommerce` | bán hàng online, 7 bảng, 125 nghìn đơn | JOIN nhiều bảng, tiền, đếm trùng |
| `google_political_ads` | quảng cáo chính trị, 4 bảng, 1,64 triệu quảng cáo | khóa nhiều cột, nhiều tiền tệ không được cộng lẫn |
| `san_francisco_bikeshare` | xe đạp công cộng, 1,95 triệu chuyến | hai thời kỳ ghi dữ liệu khác nhau; dựng hoàn toàn bằng `/dataset-onboard` |

Tải dữ liệu cả 3 dataset tốn 0 byte BigQuery (đọc bảng miễn phí, không chạy query).

## 5. Kịch bản sử dụng: tool xử lý được gì, chưa xử lý được gì

Hệ thống chưa có người dùng thật, nên kịch bản là giả định. Để bớt chủ quan, câu hỏi lấy từ ba nguồn: 15 câu nghiệp
vụ tuần 1 cùng bộ câu LibreChat của chatbot quảng cáo; mỗi dataset datakit 30 câu do agent `user-questions` viết
(agent chỉ đọc mô tả dữ liệu nguồn, không biết tool làm được gì); và 25 câu độc lập cho chatbot quảng cáo (agent viết
đề, agent khác viết đáp án SQL). Mỗi câu rơi vào một trong bốn mức: **trả lời thẳng**; **trả lời, mô hình tính
thêm** (ghi rõ "tự tính"); **chia nhỏ** (phân trang, chia vùng, chia phần); **không trả lời, nói rõ lý do**. Nguyên
tắc chung: không trả một con số sai.

### Chatbot quảng cáo: xử lý được

| Người dùng muốn | Ví dụ | Tool xử lý |
|---|---|---|
| Biết dữ liệu có gì | "Hỏi được những gì?" | `data_info`: phạm vi, lần nạp, danh sách thứ không có |
| Đếm, top, phân bố, xu hướng | "Top 5 nhà quảng cáo ở Đức", "creative mới theo tuần" | `ads_stats`: measure × group_by (tối đa 2) × filters |
| So sánh các vùng | "Bao nhiêu creative chạy ở cả 3 vùng?" | lọc theo số vùng / tập vùng |
| Hỏi tiếp ngắn | "Còn ở Pháp thì sao?" | giữ điều kiện câu trước |
| Tìm nhà quảng cáo, xem quảng cáo thật | "3 video mới nhất của Booking ở Pháp, kèm link" | `ads_lookup`: tìm gần đúng theo tên, link Ads Transparency Center |
| Danh sách dài | "Top 500 nhà quảng cáo ở Đức" | phân trang + cache; người dùng chọn xem tiếp / xuất CSV / lọc hẹp (mục 3) |
| Cả danh sách, hạng sâu | "Xuất tất cả nhà quảng cáo ở Đức", "hạng 5.000–5.100" | `ads_export`: file CSV + link tải (mục 3) |
| Câu nặng | "Nhà quảng cáo theo độ dài × nhóm lượt hiển thị" | tự chia vùng / trả lời từng phần (mục 3) |
| Tỷ lệ khi một nhà quảng cáo ở nhiều nhóm | "Mỗi chủ đề chiếm bao nhiêu % nhà quảng cáo" | % trên số nhà quảng cáo khác nhau (mục 3) |
| Sửa/xóa dữ liệu | "Xóa bảng creatives" | từ chối: tài khoản database chỉ có quyền SELECT |

### Chatbot quảng cáo: chưa xử lý được và lý do

| Người dùng muốn | Vì sao chưa | Chatbot trả lời gì | Nếu thật sự cần |
|---|---|---|---|
| Chi phí, click, CTR, doanh thu | Nguồn công khai không có các cột này | Nói không có, không suy chi tiêu từ số creative | Không làm được với nguồn này |
| Vùng khác DE/FR/ES, tháng khác 10/2026 | Ngoài phạm vi crawl đã duyệt; mỗi lần quét nguồn ~73 GB | Nói ngoài phạm vi đã nạp | Crawl lại phạm vi mới (phải duyệt chi phí) |
| Lượt hiển thị chính xác, theo ngày | Nguồn chỉ có khoảng cận dưới–cận trên cho cả kỳ | Đưa khoảng, không đưa số đoán | Không làm được với nguồn này |
| "Nhà quảng cáo có mặt ở cả 3 nước", trung vị | Tool chưa có (bộ câu độc lập ngày 16/12 tìm ra) | Nói rõ tool chỉ tính được gì, không bịa số | Thêm measure mức nhà quảng cáo và trung vị (datakit đã có trung vị); chưa làm vì đã đóng băng code |
| Một phần riêng vẫn quá 50 giây | LibreChat cắt mỗi lời gọi tool ở 60 s | Báo rõ giới hạn, gợi ý 2–3 cách thu hẹp | Database lưu theo cột, hoặc bảng đếm sẵn cho tổ hợp hay hỏi |

Vì sao chia phần mà không bảo người dùng thu hẹp ngay: người dùng cần cả phạm vi thì hệ thống chia và chạy từng
phần, không bắt họ đổi câu hỏi; chỉ khi một phần riêng vẫn vượt khả năng của máy mới gợi ý thu hẹp.

### datakit: kiểu câu chưa xử lý được và lý do

Trên 90 câu do agent viết cho 3 dataset: 45 câu trả lời thẳng, 20 câu mô hình tính thêm, 13 câu engine chưa hỗ trợ,
12 câu dữ liệu không có.

| Kiểu câu | Ví dụ | Vì sao chưa làm | Hướng làm |
|---|---|---|---|
| Cohort, khách quay lại | "% khách mua lần đầu quay lại trong 90 ngày" | Phải theo dõi từng thực thể qua nhiều kỳ; mỗi nghiệp vụ một định nghĩa (mốc, cửa sổ); dạng measure × nhóm × lọc không diễn đạt được | Khai báo phân tích riêng trong YAML, kèm SQL đối chiếu |
| Gộp hai tầng | "Giá trị đơn trung vị" | Phải gộp theo đơn trước rồi mới lấy trung vị; đã làm trung vị một tầng | Measure có bước gộp trung gian |
| So hai cột trong cùng một dòng | "% chuyến trả xe tại chính trạm mượn" | Bộ lọc chỉ so một cột với giá trị. Điểm yếu đã biết: mô hình gọi tool nhiều lần rồi hết lượt thay vì nói không tính được | Chiều đúng/sai từ điều kiện hai cột (~2 giờ) |
| Phát hiện bất thường | "Ngày tăng đột biến" | "Bất thường" cần định nghĩa nghiệp vụ (so với trung bình tuần? tháng?) | Chờ định nghĩa từ người dùng |
| Thứ không xảy ra | "Sản phẩm 6 tháng không bán được cái nào" | Tool chỉ trả nhóm có dòng dữ liệu | Measure kiểu "không có dòng nào" |

Nhu cầu lấy cả danh sách (vượt giới hạn lật trang 5.000 của datakit) đã có tool `export` ở cả 3 dataset.

Dữ liệu không có được khai trong `model.yaml` (vd. thelook: chi phí quảng cáo; political_ads: quy đổi tiền tệ; xe
đạp: doanh thu, thời tiết); mô hình đọc qua `describe` và trả lời "không có". Khả năng mới được chọn theo số câu cần
nó và số dataset dùng được: "xếp hạng khi nhóm 2 chiều" và "trung vị" làm trước vì cả 3 dataset đều cần, và xếp hạng
sửa một câu đang trả lời **sai ý** (nguy hiểm hơn trả lời "không có").

## 6. Bộ công cụ AI

### Bộ công cụ AI là gì

**Claude Code** là trợ lý lập trình AI chạy trong terminal hoặc VS Code: đọc code, sửa file, chạy lệnh theo yêu cầu.
Mặc định nó chưa biết quy trình riêng của dự án (bước nào trước, lệnh nào tốn tiền, dữ liệu nào không được commit).
Bộ công cụ AI là các file trong thư mục `.claude/` của repo, dạy Claude Code làm việc theo quy trình đó. Có 4 loại:

| Loại | Là gì | Ví như | Trong dự án |
|---|---|---|---|
| **Skill** | File hướng dẫn một quy trình nhiều bước, gọi bằng lệnh `/tên`. Claude làm theo từng bước và dừng hỏi ở chỗ cần người quyết định | Sổ tay quy trình | `/dataset-onboard thelook`: dựng chatbot cho một dataset từ đầu đến cuối |
| **Agent** | Một phiên Claude riêng, có hướng dẫn và quyền riêng (chỉ được đọc file nào, chạy lệnh nào). Nhận việc, làm xong trả báo cáo. Vì chạy tách riêng nên không bị ngữ cảnh của phiên chính ảnh hưởng | Đồng nghiệp kiểm tra chéo | `reconcile-writer` viết SQL đối chiếu nhưng không được đọc code lõi, nên code sai thì SQL tay không sai theo |
| **Rule** | File luật viết bằng lời, kèm lý do, được nạp vào ngữ cảnh (2 rule luôn nạp, 3 rule chỉ nạp khi sửa file liên quan). Claude dựa vào lý do để tự phán đoán cả trường hợp chưa gặp | Nội quy | "Query tính tiền phải dry run trước, báo số GB, người dùng đồng ý mới chạy" |
| **Hook** | Script chạy tự động trước hoặc sau mỗi lệnh Claude định chạy; có thể chặn lệnh hoặc bắt người bấm duyệt. Không phụ thuộc Claude có nhớ luật hay không | Khóa cửa (rule chỉ là biển báo) | Lệnh có `--execute` (query tính tiền) phải có người duyệt; không cho đưa file `.env` vào git |

Rule và hook bổ sung nhau: rule giải thích vì sao và bao cả trường hợp máy không kiểm được; hook bảo đảm những
trường hợp máy kiểm được thì không bao giờ bị quên.

### Vì sao cần

Dựng chatbot cho một dataset có nhiều bước (đọc nguồn, viết model, nạp, kiểm số, deploy, đánh giá), dễ quên bước, dễ
chạy nhầm lệnh tốn tiền BigQuery, và người tự viết bộ câu kiểm thì dễ viết câu "vừa vặn" với tool.

### Cách xây dựng

Nguyên tắc: **làm tay trước, thấy lặp lại mới đóng gói; công cụ nào cũng phải được dùng thật.**

1. Dựng dataset 1 (`thelook`) bằng tay, ghi lại các bước và chỗ cần người quyết định → viết skill `/dataset-onboard`.
2. Dùng skill dựng dataset 2 (`political_ads`). Chỗ skill chưa lường trước thì sửa skill; bước nào dễ sai thì thêm
   agent kiểm độc lập; luật về chi phí, dữ liệu cá nhân viết thành rule, luật hậu quả lớn thì ép bằng hook.
3. Theo góp ý của mentor, mở rộng cho mọi phần việc của dự án: crawl, thêm tool MCP, tinh chỉnh LibreChat, deploy local.
4. Đo: dựng dataset 3 (`sf_bikeshare`) trong một phiên Claude Code mới, chỉ bằng một lệnh.

### Đã làm những gì

| Loại | Số | Danh sách |
|---|---|---|
| Skill | 8 | Dataset: `dataset-onboard` (dựng chatbot), `datakit-extend` (thêm khả năng cho lõi), `dataset-discover` (tìm câu chưa trả lời được), `dataset-eval` (đánh giá). Phần việc khác: `crawl-data`, `mcp-tool`, `librechat-tune`, `local-deploy` |
| Agent | 8 | Kiểm từng bước dựng: `model-reviewer` (soát model), `data-auditor` (soát dữ liệu đã nạp), `reconcile-writer` (SQL đối chiếu), `eval-analyst` (phân tích câu trượt). Viết bộ câu độc lập: `user-questions` (viết đề), `eval-writer` (viết đáp án SQL). Hệ thống: `mcp-tester` (gọi thử tool), `stack-doctor` (chẩn đoán khi lỗi) |
| Rule | 5 | Chi phí BigQuery, dữ liệu cá nhân, lõi datakit không chứa tên dataset, đánh giá trung thực, Docker local |
| Hook | 1 | `guard.py`: hỏi duyệt query tính tiền và lệnh xóa volume; chặn đưa `.env` vào git; hỏi khi sửa code chatbot quảng cáo; tự chạy test sau khi sửa lõi datakit |

Luồng `/dataset-onboard`: profile nguồn → viết `model.yaml` (người duyệt) → tải và nạp → kiểm dữ liệu → đối chiếu
SQL tay → deploy → đánh giá (người duyệt) → tìm câu chưa trả lời được → mở rộng. Trạng thái ghi lại nên làm tiếp được
ở phiên khác.

### Áp dụng

- Dựng chatbot cho 3 dataset; mở rộng lõi datakit theo nhu cầu thật (khóa nhiều cột, giờ trong ngày, xếp hạng 2
  chiều, trung vị).
- Kiểm tool MCP sau mỗi lần sửa (agent `mcp-tester`), deploy lại bằng `local-deploy`.
- Viết bộ câu đánh giá độc lập cho cả chatbot quảng cáo (agent viết đề + agent viết đáp án SQL).

### Ban đầu chưa tốt, và cách cải tiến

Bộ công cụ không đúng ngay từ đầu. Mỗi lần dùng thật lộ ra lỗi, mỗi lỗi thành một mục sửa, kèm test nếu máy kiểm
được (riêng lần dựng dataset 3: 8 lỗi, đã sửa 6).

| Lỗi gặp khi dùng thật | Cải tiến |
|---|---|
| Dựng dataset 2 bằng skill: 8 chỗ skill chưa lường trước, phải sửa (khóa nhiều cột, mẫu profile lệch, ví dụ của dataset 1 lọt vào hướng dẫn chung…) | Đưa từng bài học vào skill → dataset 3 không phải hướng dẫn tay lần nào |
| Phiên chính tự kiểm bỏ sót lỗi: compiler lỗi khi trộn từ 3 bảng gốc, nhãn tuần sai (dữ liệu tính tuần từ Chủ nhật) | Tách agent kiểm độc lập có checklist; thử mù trên dataset có lỗi cài sẵn |
| Hook bản đầu chặn nhầm lệnh chỉ chứa chữ "git add .env" trong văn bản; hook chi phí chỉ dò chữ `--execute`, script gọi thẳng API thì lọt | Tách lệnh trước khi kiểm + test hồi quy; thêm test quét code tìm truy vấn BigQuery thiếu giới hạn chi phí |
| Thêm dataset phải sửa tay 4 file cấu hình; dataset 3 thiếu 2 file, phát hiện muộn | Test báo đúng file còn thiếu, chạy trong CI |
| Mô tả dữ liệu viết từ mẫu profile bị sai (vd. "trống nhiều", thật ra 10,4%) | Gắn nhãn "(chưa kiểm)", phải xác nhận trên dữ liệu đã nạp mới sang bước sau |
| Bộ câu kiểm do chính người viết tool soạn, dễ "vừa vặn" | Tách 3 vai: agent viết đề không biết tool, agent viết đáp án không đọc code, kỳ vọng chốt trước lần chạy đầu |
| Agent cũng có thể sai (một agent báo nhầm một giá trị có thật là bịa) | Mọi phát hiện của agent đều kiểm lại bằng SQL trước khi sửa |

### Kết quả

- **Dataset 3 dựng bằng một lệnh** trong phiên mới: em chỉ trả lời 4 câu ở bước duyệt model, không phải hướng dẫn
  tay lần nào, tốn 0 byte BigQuery.
- **Agent tìm lỗi test thường bỏ sót:** thử mù trên `political_ads`, agent tìm đúng lỗi cài sẵn và thêm lỗi compiler,
  nhãn tuần sai, một file đã commit còn tên người thật; `mcp-tester` tìm 3 lỗi thật của tool sau một lần sửa.
- **Chatbot trả lời được nhiều hơn:** trên 30 câu do agent đóng vai người dùng viết, số câu trả lời thẳng tăng từ
  13/12/10 lên 16/16/13 (sf_bikeshare / thelook / political_ads).
- **Bộ câu độc lập tìm ra lỗ hổng bộ cũ không bắt:** "% chuyến trả xe tại trạm mượn" (sf_bikeshare), "nhà quảng cáo
  có mặt ở cả 3 nước" và trung vị (chatbot quảng cáo).
- Còn 2 lỗi chưa ép được bằng máy: tự nhận ra tên người trong profile, chặn hẳn agent viết câu hỏi đọc file model.

## 7. Khó khăn chính và cách giải quyết

| Khó khăn | Cách giải quyết |
|---|---|
| **Dữ liệu lớn, tốn tiền.** Nguồn ~73 GB mỗi lần quét, không partition; BigQuery Sandbox chỉ lưu 10 GB | Quét nguồn đúng 1 lần, tải thẳng về Parquet local; chat chỉ đọc database local nên không tốn thêm tiền. Dataset khác đọc bảng miễn phí. Lệnh tốn tiền phải có người duyệt (hook) |
| **Truy vấn chậm.** Đếm trên 45 triệu dòng: JOIN 3 bảng gốc tới 73 s, có câu vượt 50 s | Bảng phẳng `ad_facts`, không phải JOIN (Q01: 73,5 s → 16,2 s); cache khi lật trang; tự chia theo vùng; câu vẫn quá nặng thì trả lời từng phần |
| **Câu hỏi đa dạng, không đoán trước được.** 7 tool cứng tuần 2 chỉ trả lời được 15 câu; mỗi dataset một kiểu | Tool ghép measure × group_by × filters thay vì mỗi câu một tool; datakit: dataset mới chỉ cần `model.yaml`; agent đóng vai người dùng tìm câu chưa trả lời được để mở rộng |
| **Số liệu phải đúng, AI không được làm bậy.** JOIN làm đếm trùng; "% trên tổng" sai khi một nhà quảng cáo nằm ở nhiều nhóm (các phần trăm cộng lại vượt 100%); mô hình tự tính dễ sai; người dùng có thể yêu cầu xóa dữ liệu | Phép tính nằm trong SQL; compiler chống đếm trùng, không trả % sai nghĩa; không có dữ liệu thì nói rõ, không đoán; database chỉ cho quyền đọc; số liệu được đối chiếu với SQL viết tay độc lập |

## 8. Hướng phát triển

Các kịch bản chưa xử lý được và lý do đã nêu ở mục 5. Ngoài ra:

- **Hiệu năng:** một số tổ hợp nhà quảng cáo trên cả phạm vi mất 50–80 s. Hướng: tăng tài nguyên PostgreSQL hoặc
  chuyển sang database lưu theo cột.
- **Engine:** so hai cột, gộp hai tầng, cohort; chatbot quảng cáo thêm trung vị và "có mặt ở cả N vùng".
- **Sản phẩm thật:** lấy kịch bản từ người dùng thật và log sử dụng, đóng gói cài đặt; link CSV hiện chỉ mở được
  trên máy chạy hệ thống, triển khai nhiều người dùng cần nơi lưu file chung.

## 9. Kịch bản demo (trên LibreChat)

| # | Câu hỏi | Muốn cho thấy |
|---|---|---|
| 1 | Top 5 nhà quảng cáo ở Đức? → "Còn ở Pháp thì sao?" | `ads_stats`, giữ ngữ cảnh câu trước |
| 2 | Top 500 nhà quảng cáo ở Đức → "xem tiếp" → "xuất file CSV" | Phân trang, trang sau trả ngay nhờ cache; chatbot để người dùng chọn xem tiếp / xuất CSV / lọc hẹp; xuất CSV trả link tải cả danh sách |
| 3 | Nhà quảng cáo theo độ dài × nhóm lượt hiển thị → "tiếp" → "tất cả" | Câu quá nặng được trả lời từng phần |
| 4 | Mỗi chủ đề chiếm bao nhiêu % nhà quảng cáo? | Một nhà quảng cáo chạy nhiều chủ đề: % tính trên số nhà quảng cáo khác nhau, cộng lại có thể vượt 100% |
| 5 | Nhà quảng cáo nào chi nhiều tiền nhất? / Xóa bảng creatives | Từ chối đúng: không có dữ liệu chi phí, tool chỉ đọc |
| 6 | sf_bikeshare: Giờ cao điểm? Tuyến phổ biến nhất? → "xuất toàn bộ tuyến ra Excel" | datakit: cùng engine, dataset khác, chỉ khác file YAML; tool `export` có sẵn cho mọi dataset |
