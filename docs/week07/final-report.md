# Báo cáo cuối kỳ: chat app hỏi đáp dữ liệu bằng LLM tool calling và MCP

Lê Đức Chính, ngày 18/12/2026. Bản LaTeX (kèm hình): [final-report.tex](final-report.tex).

## Tóm tắt

Đề tài xây dựng một hệ thống hỏi đáp dữ liệu bằng ngôn ngữ tự nhiên, trong đó mô hình ngôn ngữ lớn (LLM) không trực
tiếp sinh truy vấn SQL mà chỉ gọi các công cụ (tool) được định nghĩa và kiểm soát trước thông qua giao thức Model
Context Protocol (MCP). Hệ thống được triển khai cục bộ gồm ba thành phần: giao diện LibreChat, các MCP server và cơ sở
dữ liệu PostgreSQL. Dữ liệu được nạp từ BigQuery công khai.

So với đợt trình diễn giữa kỳ (27/11/2026), đề tài có ba kết quả chính. Thứ nhất, chatbot dữ liệu quảng cáo được bổ
sung cơ chế xử lý kết quả lớn: phân trang có bộ đệm, xuất toàn bộ kết quả ra tệp CSV, tự động chia truy vấn theo vùng
và trả lời theo từng phần khi truy vấn vượt ngưỡng thời gian. Thứ hai, phần dùng chung được tổng quát hóa thành
**datakit**, một lõi xử lý (engine) độc lập với bộ dữ liệu: mỗi bộ dữ liệu chỉ được mô tả bằng một tệp YAML, từ đó
engine sinh ra công cụ MCP và truy vấn SQL. Engine đã được áp dụng cho ba bộ dữ liệu BigQuery khác nhau. Thứ ba, nhằm
dựng chatbot cho bộ dữ liệu mới mà không phải làm lại từ đầu, đề tài xây dựng một bộ công cụ hỗ trợ cho trợ
lý lập trình Claude Code (skill, agent, rule, hook) bao phủ các công đoạn của dự án; nhờ đó bộ dữ liệu thứ ba được
dựng hoàn chỉnh với ít thao tác thủ công nhất: người dùng chỉ khởi chạy quy trình và duyệt mô hình dữ liệu.

## 1. Đặt vấn đề

Nhu cầu đặt ra là truy vấn dữ liệu của một hệ thống bằng ngôn ngữ tự nhiên và nhận lại số liệu chính xác. Hai cách làm
phổ biến đều có hạn chế. Nếu để mô hình tự sinh SQL và chạy trực tiếp trên cơ sở dữ liệu, kết quả khó kiểm soát: truy
vấn có thể sai ngữ nghĩa, tốn tài nguyên hoặc thay đổi dữ liệu. Nếu mỗi ứng dụng tự tích hợp riêng với nguồn dữ liệu,
phần tích hợp không dùng lại được.

Đề tài chọn hướng tiếp cận sau. Mô hình **không viết SQL**; nó chỉ chọn tham số từ các danh mục cố định của công cụ
MCP. Mã nguồn của công cụ kiểm tra tham số, dựng truy vấn từ các mẫu đã viết sẵn và thực thi với quyền chỉ đọc. Mọi
phép tính được thực hiện trong SQL thay vì để mô hình tự tính, nhờ đó từng con số có thể kiểm chứng bằng truy vấn viết
tay độc lập. Ngoài tính đúng đắn, hệ thống cần đáp ứng bốn yêu cầu: thời gian phản hồi phù hợp với hội thoại; dùng lại
được cho các ứng dụng AI khác (nhờ chuẩn MCP); dùng lại được cho các bộ dữ liệu khác (nhờ datakit, mục 4); và dựng
được chatbot cho bộ dữ liệu mới với ít thao tác thủ công nhất (nhờ bộ công cụ hỗ trợ cho Claude Code, mục 5).

## 2. Kiến trúc hệ thống

```text
BigQuery (dữ liệu công khai)
   │  ads: quét 1 lần (73,8 GB)        3 bộ dữ liệu khác: đọc bảng miễn phí (0 byte)
   ▼
Crawler Python / datakit ──► tệp Parquet cục bộ ──► PostgreSQL cục bộ
                                                       ads: advertisers, creatives, creative_regions, ad_facts
                                                       ds_thelook, ds_political_ads, ds_sf_bikeshare
                                                          ▲  chỉ đọc (role ads_reader)
LibreChat (DeepSeek) ──MCP/HTTP──► dac-ads (4 tool)  ─────┤
                                 ► 3 server datakit (5 tool chung) ─┘
```

Chỉ thành phần nạp dữ liệu truy cập BigQuery; các MCP server truy cập cơ sở dữ liệu cục bộ với quyền chỉ đọc. Kiến
trúc tuân theo hai nguyên tắc:

- **Tách chi phí BigQuery khỏi hội thoại.** Dữ liệu nguồn chỉ được đọc một lần và lưu thành tệp Parquet cục bộ; việc
  nạp lại cơ sở dữ liệu chỉ đọc từ tệp này. Do đó các câu hỏi trong hội thoại không phát sinh chi phí truy vấn
  BigQuery.
- **Phân tách trách nhiệm.** Thành phần nạp dữ liệu đảm nhận chất lượng dữ liệu, MCP server đảm nhận truy vấn an toàn,
  LibreChat đảm nhận giao diện và việc gọi mô hình. Thay đổi mô hình ngôn ngữ chỉ cần sửa cấu hình LibreChat, không
  ảnh hưởng tới công cụ.

Trong một lượt hỏi đáp, mô hình chỉ đề xuất lời gọi công cụ; LibreChat gọi MCP server, MCP server thực thi truy vấn có
tham số trên PostgreSQL và trả kết quả dạng JSON để mô hình diễn giải.

## 3. Chatbot dữ liệu quảng cáo

### 3.1. Dữ liệu

| Hạng mục | Nội dung |
|---|---|
| Nguồn | Google Ads Transparency Center (BigQuery công khai), ~73 GB mỗi lần quét, không phân vùng (partition) |
| Phạm vi | 3 vùng DE, FR, ES; các quảng cáo có thời gian hiển thị giao với tháng 10/2026 |
| Đã nạp | 1,17 triệu nhà quảng cáo, 37,4 triệu creative, 45,5 triệu bản ghi vùng; cơ sở dữ liệu 17 GB |

### 3.2. Thiết kế công cụ

MCP server `dac-ads` cung cấp bốn công cụ chỉ đọc. Công cụ được phân chia theo kiểu kết quả trả về, không theo từng câu
hỏi cụ thể, nhờ đó một số ít công cụ có thể biểu diễn nhiều loại câu hỏi.

| Công cụ | Chức năng | Ví dụ câu hỏi |
|---|---|---|
| `data_info` | Phạm vi dữ liệu, lần nạp gần nhất, danh sách thông tin không có trong nguồn | "Dữ liệu cập nhật đến khi nào?" |
| `ads_stats` | Thống kê (đếm, xếp hạng, tỷ lệ, chuỗi thời gian) ghép từ 5 thước đo × 19 chiều nhóm × 22 bộ lọc | "Top 5 nhà quảng cáo ở Đức?" |
| `ads_export` | Cùng tham số với `ads_stats`, xuất toàn bộ kết quả ra tệp CSV và trả về đường dẫn tải (tối đa 1 triệu dòng) | "Xuất tất cả nhà quảng cáo ở Đức" |
| `ads_lookup` | Tra cứu nhà quảng cáo và danh sách creative kèm đường dẫn tới quảng cáo gốc | "3 quảng cáo video mới nhất của Booking ở Pháp" |

Với `ads_stats`, mô hình chỉ chọn tên trong danh mục. Mã nguồn kiểm tra từng tham số, ghép SQL từ các mẫu viết sẵn và
truyền giá trị của người dùng dưới dạng tham số truy vấn. Mọi công cụ đọc từ bảng phẳng `ad_facts` (mỗi dòng là một
creative tại một vùng, đã gắn sẵn thuộc tính của creative và nhà quảng cáo), nên không cần phép nối giữa các bảng gốc.

### 3.3. Kết quả dài: phân trang và xuất tệp CSV

Kết quả có thể rất dài (danh sách nhà quảng cáo tại Đức gồm 818.952 dòng), nên hệ thống tách hai nhu cầu. Để đọc trong
hội thoại, kết quả được phân trang 50 dòng có bộ đệm, với số dòng bỏ qua tối đa 1.000. Để lấy toàn bộ, công cụ
`ads_export` nhận cùng tham số với `ads_stats`, ghi kết quả ra tệp CSV bằng lệnh `COPY` (tối đa 1 triệu dòng) và chỉ
trả đường dẫn tải cho mô hình; toàn bộ danh sách tại Đức được xuất thành tệp 44 MB trong khoảng 16 giây. Khi kết quả
vượt quá một trang, mô hình trả trang đầu và để người dùng chọn xem tiếp, xuất CSV hoặc thu hẹp bộ lọc.

### 3.4. Truy vấn nặng: chia nhỏ theo ba tầng

Mỗi truy vấn có ngưỡng 50 giây, vì LibreChat ngắt lời gọi công cụ sau 60 giây. Truy vấn vượt ngưỡng được xử lý theo ba
tầng: tự chia theo vùng (DE, FR, ES) rồi ghép kết quả; nếu vẫn chậm, trả lời theo từng phần, người dùng yêu cầu "tiếp"
hoặc "tất cả"; nếu một phần vẫn vượt ngưỡng, hệ thống gợi ý cách thu hẹp câu hỏi.

## 4. datakit: engine dùng chung cho mọi bộ dữ liệu

Chatbot dữ liệu quảng cáo được viết riêng cho một bộ dữ liệu, nên mỗi bộ dữ liệu mới đòi hỏi viết lại công cụ, truy
vấn và hướng dẫn cho mô hình từ đầu. datakit tách phần dùng chung thành một lõi xử lý (engine) không chứa thông tin
riêng của bất kỳ bộ dữ liệu nào; tính độc lập này được kiểm soát bằng một bài kiểm thử tự động. Mỗi bộ dữ liệu chỉ cần
được mô tả trong tệp `model.yaml`, gồm thực thể (bảng và khóa), quan hệ, thước đo và chiều nhóm; engine đọc tệp này để
sinh công cụ MCP, hướng dẫn cho mô hình và truy vấn SQL.

Engine cung cấp năm công cụ chung: `describe` (mô tả dữ liệu), `query` (thống kê), `export` (xuất CSV), `records` (xem
bản ghi) và `values` (tra giá trị của một chiều). Khi truy vấn cần nối nhiều bảng, trình biên dịch loại trùng trước
khi tổng hợp, để một bản ghi không bị đếm nhiều lần. Engine đã được áp dụng cho ba bộ dữ liệu BigQuery; việc tải dữ
liệu dùng API đọc bảng miễn phí nên không phát sinh byte truy vấn nào.

| Bộ dữ liệu | Nội dung | Đặc điểm cần xử lý |
|---|---|---|
| `thelook_ecommerce` | thương mại điện tử, 7 bảng, 125 nghìn đơn hàng | nối nhiều bảng, giá trị tiền, đếm trùng |
| `google_political_ads` | quảng cáo chính trị, 4 bảng, 1,64 triệu quảng cáo | khóa gồm nhiều cột; nhiều loại tiền tệ không được cộng lẫn |
| `san_francisco_bikeshare` | xe đạp công cộng, 1,95 triệu chuyến | hai giai đoạn ghi dữ liệu khác nhau; dựng hoàn toàn bằng skill `/dataset-onboard` |

## 5. Bộ công cụ hỗ trợ cho Claude Code

### 5.1. Khái niệm

**Claude Code** là trợ lý lập trình dựa trên AI, hoạt động trong terminal hoặc VS Code, có thể đọc mã nguồn, sửa tệp
và chạy lệnh theo yêu cầu. Mặc định, Claude Code không nắm được quy trình riêng của dự án, chẳng hạn thứ tự các bước,
lệnh nào phát sinh chi phí, dữ liệu nào không được đưa vào kho mã. Bộ công cụ hỗ trợ là tập các tệp trong thư mục
`.claude/` của kho mã, quy định cách Claude Code làm việc theo quy trình đó. Bộ công cụ gồm bốn loại thành phần:

| Loại | Định nghĩa | Tương tự | Ví dụ trong dự án |
|---|---|---|---|
| **Skill** | Tệp mô tả một quy trình nhiều bước, được gọi bằng lệnh `/tên`; Claude thực hiện tuần tự và dừng lại ở các điểm cần con người quyết định | Sổ tay quy trình | `/dataset-onboard thelook`: dựng chatbot cho một bộ dữ liệu từ đầu đến cuối |
| **Agent** | Một phiên Claude độc lập với hướng dẫn và quyền hạn riêng (được đọc tệp nào, chạy lệnh nào); nhận nhiệm vụ và trả về báo cáo. Do chạy tách biệt, agent không bị ảnh hưởng bởi ngữ cảnh của phiên chính | Người kiểm tra chéo | `reconcile-writer` viết truy vấn đối chiếu mà không được đọc mã nguồn của engine, nên lỗi của engine không lan sang truy vấn đối chiếu |
| **Rule** | Quy tắc viết bằng ngôn ngữ tự nhiên kèm lý do, được nạp vào ngữ cảnh (2 rule luôn được nạp, 3 rule chỉ nạp khi sửa tệp liên quan); lý do giúp Claude áp dụng cho cả tình huống chưa gặp | Nội quy | "Truy vấn tính phí phải chạy thử (dry run) trước, báo dung lượng quét và chỉ thực hiện khi người dùng đồng ý" |
| **Hook** | Chương trình chạy tự động trước hoặc sau mỗi lệnh Claude định thực hiện; có thể chặn lệnh hoặc yêu cầu người dùng phê duyệt, không phụ thuộc việc Claude có tuân theo quy tắc hay không | Khóa cửa (rule chỉ là biển báo) | Lệnh có `--execute` (truy vấn tính phí) cần phê duyệt; chặn đưa tệp `.env` vào git |

Rule và hook bổ sung cho nhau: rule giải thích lý do và bao quát cả những trường hợp không kiểm tra tự động được; hook
bảo đảm các trường hợp kiểm tra tự động được không bao giờ bị bỏ sót.

### 5.2. Bài toán và mục tiêu

**Bài toán:** datakit giúp không phải viết lại mã nguồn cho từng bộ dữ liệu, nhưng dựng chatbot cho một bộ dữ liệu mới
vẫn gồm nhiều bước thủ công (khảo sát nguồn, viết mô hình dữ liệu, nạp dữ liệu, đối chiếu số liệu, triển khai, đánh
giá). Làm tay từng bước dễ bỏ sót bước hoặc chạy nhầm lệnh tốn phí BigQuery.

**Mục tiêu:** dựng chatbot cho bộ dữ liệu mới với ít thao tác thủ công nhất, không phải làm lại từ đầu. Claude Code
thực hiện các bước theo quy trình; người dùng chỉ khởi chạy và duyệt tại các điểm cần con người quyết định (mô hình dữ
liệu, chi phí). Lệnh tốn phí luôn cần phê duyệt, và số liệu được kiểm tra bởi các agent độc lập.

### 5.3. Phương pháp xây dựng

Nguyên tắc xây dựng là **thực hiện thủ công trước, chỉ đóng gói những gì lặp lại, và mọi thành phần đều phải được dùng
trong thực tế**.

1. Dựng bộ dữ liệu thứ nhất (`thelook`) thủ công, ghi lại các bước và các điểm cần con người quyết định; từ đó viết
   skill `/dataset-onboard`.
2. Dùng skill để dựng bộ dữ liệu thứ hai (`political_ads`). Các tình huống skill chưa lường trước được bổ sung vào
   skill; các bước dễ sai được kiểm tra bởi agent độc lập; quy định về chi phí và dữ liệu cá nhân được viết thành rule;
   các quy định có hậu quả lớn được cưỡng chế bằng hook.
3. Mở rộng bộ công cụ cho mọi công đoạn của dự án: thu thập dữ liệu, thêm công cụ MCP,
   tinh chỉnh LibreChat, triển khai cục bộ.
4. Đánh giá: dựng bộ dữ liệu thứ ba (`sf_bikeshare`) trong một phiên Claude Code mới, với ít thao tác thủ công nhất.

### 5.4. Thành phần

| Loại | Số | Danh sách |
|---|---|---|
| Skill | 8 | Cho bộ dữ liệu: `dataset-onboard` (dựng chatbot), `datakit-extend` (bổ sung chức năng cho engine), `dataset-discover` (tìm câu hỏi chưa trả lời được), `dataset-eval` (đánh giá). Cho các công đoạn khác: `crawl-data`, `mcp-tool`, `librechat-tune`, `local-deploy` |
| Agent | 8 | Kiểm tra từng bước dựng: `model-reviewer` (rà soát mô hình), `data-auditor` (rà soát dữ liệu đã nạp), `reconcile-writer` (truy vấn đối chiếu), `eval-analyst` (phân tích câu trả lời sai). Soạn bộ câu hỏi độc lập: `user-questions` (soạn đề), `eval-writer` (viết đáp án SQL). Vận hành: `mcp-tester` (gọi thử công cụ), `stack-doctor` (chẩn đoán sự cố) |
| Rule | 5 | Chi phí BigQuery, dữ liệu cá nhân, tính độc lập của engine, tính trung thực của đánh giá, triển khai Docker cục bộ |
| Hook | 1 | `guard.py`: yêu cầu phê duyệt truy vấn tính phí và lệnh xóa volume; chặn đưa `.env` vào git; yêu cầu phê duyệt khi sửa mã chatbot quảng cáo; tự chạy kiểm thử sau khi sửa engine |

Quy trình `/dataset-onboard`: khảo sát nguồn → viết `model.yaml` (người dùng duyệt) → tải và nạp → kiểm tra dữ liệu →
đối chiếu với truy vấn viết tay → triển khai → đánh giá (người dùng duyệt) → tìm câu hỏi chưa trả lời được → mở rộng.
Skill lưu lại trạng thái từng bước nên có thể tạm dừng và tiếp tục ở phiên khác.

### 5.5. Ứng dụng trong dự án

- Dựng chatbot cho ba bộ dữ liệu; mở rộng engine theo nhu cầu phát sinh thực tế (khóa gồm nhiều cột, giờ trong ngày và
  thứ trong tuần, xếp hạng khi nhóm theo hai chiều, trung vị).
- Kiểm tra công cụ MCP sau mỗi lần sửa đổi (agent `mcp-tester`) và triển khai lại bằng skill `local-deploy`.
- Xây dựng bộ câu hỏi đánh giá độc lập cho chatbot quảng cáo (một agent soạn đề, một agent viết đáp án SQL).

### 5.6. Quá trình cải tiến

Bộ công cụ không hoàn chỉnh ngay từ phiên bản đầu. Mỗi lần sử dụng thực tế làm lộ ra một số lỗi; các cải tiến được rút
ra từ những lỗi này có thể gộp thành bốn hướng:

- **Đúc kết kinh nghiệm vào quy trình:** mỗi tình huống quy trình chưa lường trước khi dựng một bộ dữ liệu mới (khóa
  gồm nhiều cột, mẫu khảo sát lệch, ví dụ của bộ dữ liệu cũ lẫn vào hướng dẫn chung) được bổ sung thành bài học trong
  skill, để lần sau không phải hướng dẫn lại bằng tay.
- **Tách người kiểm tra khỏi người thực hiện:** phiên làm việc chính tự kiểm tra thường bỏ sót lỗi của chính nó, và
  câu hỏi kiểm thử do người viết công cụ soạn dễ thiên lệch theo công cụ. Việc kiểm tra vì vậy được giao cho các agent
  độc lập: agent soát lỗi theo danh mục, agent soạn đề không biết công cụ làm được gì, agent viết đáp án không đọc mã
  nguồn.
- **Kiểm chứng trên dữ liệu thật:** mô tả dữ liệu suy ra từ mẫu khảo sát, cũng như phát hiện của agent, đều có thể
  sai. Mọi kết luận như vậy được xác nhận lại bằng SQL trên dữ liệu đã nạp trước khi dùng hoặc sửa theo.
- **Chuyển kiểm tra thủ công thành kiểm thử tự động:** những lỗi có thể phát hiện tự động (hook chặn nhầm hoặc bỏ sót lệnh, thiếu
  tệp cấu hình khi thêm bộ dữ liệu) được bổ sung kiểm thử hồi quy chạy trong CI, nhằm tránh tái diễn.

### 5.7. Kết quả

- **Giảm thao tác thủ công:** bộ dữ liệu thứ ba được dựng trong một phiên làm việc mới; người dùng chỉ khởi chạy quy
  trình và duyệt mô hình dữ liệu, không phát sinh chi phí truy vấn BigQuery.
- **Phát hiện lỗi sớm hơn:** các agent kiểm tra độc lập phát hiện được những lỗi mà kiểm thử thông thường bỏ sót, gồm
  lỗi của engine, lỗi dữ liệu và nguy cơ lộ thông tin cá nhân.
- **Mở rộng phạm vi trả lời:** quy trình tìm câu hỏi chưa trả lời được giúp chatbot trả lời trực tiếp thêm 3 đến 4 câu
  trên mỗi 30 câu hỏi ở cả ba bộ dữ liệu.
- **Đánh giá khách quan hơn:** bộ câu hỏi độc lập phát hiện được những thiếu sót mà bộ câu hỏi cũ không bắt được.

## 6. Kết luận và hướng phát triển

Đề tài đã xây dựng được một hệ thống hỏi đáp dữ liệu hoạt động đầy đủ trên môi trường cục bộ, trong đó mô hình ngôn ngữ
chỉ tương tác với dữ liệu thông qua các công cụ được kiểm soát. Thiết kế này cho phép kiểm chứng từng con số bằng truy
vấn độc lập, ngăn mọi thao tác ghi lên dữ liệu và tách biệt chi phí nguồn khỏi hoạt động hội thoại. Việc tổng quát hóa
thành datakit cho thấy cùng một engine có thể phục vụ các bộ dữ liệu có cấu trúc khác nhau mà chỉ cần thay tệp mô tả.
Bộ công cụ hỗ trợ cho Claude Code giúp quy trình dựng chatbot lặp lại được và giảm thao tác thủ công.

Các hướng phát triển tiếp theo gồm:

- **Hiệu năng:** một số truy vấn thống kê trên toàn bộ dữ liệu lớn vẫn vượt ngưỡng thời gian. Hướng giải quyết là tăng
  tài nguyên cho PostgreSQL hoặc chuyển sang cơ sở dữ liệu lưu trữ theo cột.
- **Engine:** mở rộng các dạng câu hỏi được hỗ trợ, như so sánh giữa hai cột của cùng một bản ghi, tổng hợp nhiều tầng
  và phân tích theo nhóm thời điểm (cohort).
- **Triển khai thực tế:** thu thập kịch bản từ người dùng thật và nhật ký sử dụng; đóng gói cài đặt. Đường dẫn tải tệp
  CSV hiện chỉ truy cập được trên máy chạy hệ thống; triển khai cho nhiều người dùng cần một kho lưu trữ tệp dùng chung.
