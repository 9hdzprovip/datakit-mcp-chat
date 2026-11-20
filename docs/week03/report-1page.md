# Báo cáo tuần 3: tool MCP linh hoạt và app chat

Lê Đức Chinh, ngày 20/11/2026. Bản đầy đủ: [report.md](report.md), [tool-design.md](tool-design.md).

## 1. Thiết kế tool

Tuần 2 có 7 tool, mỗi tool bám một câu trong Q01–Q15. Tuần 3 thay bằng 3 tool, chia theo **kiểu kết quả** chứ
không theo câu hỏi. Mỗi tool trả về JSON, luôn kèm `note` ghi phạm vi dữ liệu và cách đọc số.

| Tool | Đầu vào | Đầu ra | Câu hỏi ví dụ |
|---|---|---|---|
| `data_info` | Không có | 5 lượt crawl gần nhất, lần dựng `ad_facts`, danh mục `measure`/`group_by`/`filters`, những gì dữ liệu không có | "Dữ liệu cập nhật đến khi nào?" |
| `ads_stats` | `measure`, `group_by`, `filters`, `sort` (giảm/tăng), `limit` (1–50, mặc định 10) | Bảng kết quả: mỗi dòng là một nhóm, kèm con số và tỷ lệ %; tổng của mọi nhóm; tổng số nhóm (ví dụ bên dưới) | "Top 5 chủ đề ở Đức?" |
| `ads_lookup` | `what=advertisers` + `name` (tìm gần đúng) | Mỗi nhà quảng cáo khớp tên: mã, tên pháp lý, nước đăng ký, trạng thái xác minh, số creative ở DE/FR/ES | "Zalando đăng ký ở đâu?" |
| | `what=creatives` + `filters`, `sort` (mới nhất, lâu nhất, nhiều lượt hiển thị nhất…), `limit` | Mỗi creative ở một vùng: nhà quảng cáo, định dạng, chủ đề, ngày đầu/cuối, khoảng lượt hiển thị, link xem quảng cáo | "Cho xem 5 quảng cáo video của Booking ở Pháp" |

Ba tham số chính của `ads_stats` (bộ `filters` dùng chung với `ads_lookup`). Mô hình chỉ chọn giá trị trong danh
sách có sẵn, không viết SQL:

| Tham số | Ý nghĩa | Số lựa chọn | Mỗi lần gọi | Ví dụ |
|---|---|---|---|---|
| `measure` | Đếm cái gì | 5 | chọn 1 | số creative, số nhà quảng cáo, thời gian chạy trung bình |
| `group_by` | Chia nhóm theo gì | 19 | chọn 0–2 | vùng, nhà quảng cáo, định dạng, chủ đề, theo tuần |
| `filters` | Lọc theo điều kiện gì | 22 | ghép tùy ý (AND) | vùng, tên nhà quảng cáo, khoảng ngày, lượt hiển thị tối thiểu |

**Ví dụ:** câu "Top 5 chủ đề nhiều creative nhất ở Đức" (Hình 4).

Đầu vào: `measure=creatives, group_by=[topic], filters={region:[DE]}, limit=5`. Đầu ra (số thật):

| `topic` ← nhóm (`group_by`) | `creatives` ← con số (`measure`) | `share_percent` ← tỷ lệ trên `total` |
|---|---|---|
| Travel & Tourism | 6.155.251 | 28,54 |
| Business & Industrial | 2.610.051 | 12,10 |
| Home & Garden | 1.534.953 | 7,12 |
| Apparel | 1.417.690 | 6,57 |
| Hobbies, Games & Leisure | 1.240.358 | 5,75 |

Kèm theo bảng: `total` = 21.565.327 (tổng creative ở Đức của **cả 57 chủ đề**, không chỉ 5 dòng trên),
`n_groups` = 57 (số chủ đề, để mô hình nói đúng "top 5 trong 57"), `note` (phạm vi dữ liệu, lưu ý khi đọc số) và
`elapsed_ms` (thời gian truy vấn). Nhờ có sẵn `total` và `share_percent`, mô hình không phải tự cộng hay tự chia.

Code ghép SQL từ các mục viết sẵn và truyền giá trị người dùng bằng tham số. Tham số sai thì tool trả lỗi kèm danh
sách giá trị hợp lệ để mô hình gọi lại. Kết nối chỉ đọc, mỗi truy vấn tự ngắt sau 50 giây. Câu hỏi kiểu mới thường
chỉ cần thêm một mục vào danh mục, không phải thêm tool hay bảng `agg_*`.

## 2. Bảng phẳng `ad_facts` cho `ads_stats`

Truy vấn trên bảng gốc chậm vì phải JOIN `creative_regions` với `creatives` (9,8 GB) và đếm ID khác nhau trên
toàn phạm vi. Vì vậy em gộp thành một bảng phẳng:

- Mỗi dòng là một creative ở một vùng (45,5 triệu dòng), chép sẵn thuộc tính của creative và nhà quảng cáo nên
  không cần JOIN.
- Thêm 2 cột tính sẵn lúc dựng bảng:
  - `region_set`: các vùng creative đó chạy (ví dụ `DE+FR`). Câu "chỉ chạy ở Đức" chỉ cần lọc
    `region_set = 'DE'`, không phải gom từng creative trên 45 triệu dòng.
  - `is_primary`: TRUE ở đúng một dòng của mỗi creative. Creative chạy ở 2 vùng có 2 dòng, nên đếm thẳng sẽ
    bị trùng. Đếm `COUNT(*) WHERE is_primary` cho đúng số creative mà nhanh hơn `COUNT(DISTINCT creative_id)`.
- Chia partition theo vùng (DE, FR, ES), vì gần như mọi câu hỏi đều lọc hoặc nhóm theo vùng. Đã đo thử
  partition theo ngày: không giúp các câu chậm, vì 93% quảng cáo bắt đầu trước tháng 10.
- Bảng dựng lại toàn bộ sau mỗi lần nạp dữ liệu (khoảng 22 phút, 11 GB kèm index).

| | Trước (JOIN bảng gốc) | Sau (`ad_facts`) |
|---|---|---|
| Q06: creative DE theo định dạng | 17,6 s | 5,2 s |
| Q01: số nhà quảng cáo, cả 3 vùng | 73,5 s | 16,2 s |

Số của `ads_stats` khớp các bảng `agg_*` tuần 2 ở 43/43 phép so. Thử 40 câu hỏi qua chat: chọn đúng tool 35/35,
kết quả tool khớp database 46/46 lần gọi.

## 3. App chat đổi model giữa chừng

App viết bằng Streamlit (cổng 8501), chạy song song LibreChat, gọi các model có API kiểu OpenAI (DeepSeek,
OpenRouter) và MCP `dac-ads` qua HTTP.

- Nút chọn model nằm ngay dưới ô nhập. Lịch sử chat dùng chung cho mọi model, nên đổi model giữa cuộc chat vẫn
  giữ ngữ cảnh: DeepSeek trả lời "Top 3 ở Đức", đổi sang Nemotron hỏi tiếp "Còn ở Pháp thì sao?" thì Nemotron
  gọi đúng tool cho FR.
- Mỗi câu trả lời ghi tên model, thời gian và có ô xem các tool đã gọi.
- Có lịch sử chat, dự án (ví dụ dự án "Thị trường Đức" tự lọc vùng DE) và trang hướng dẫn sử dụng.

---

## Phụ lục: ảnh kết quả

| | |
|---|---|
| ![Chọn model](img/model_picker.png) | ![Câu trả lời của Nemotron](img/final.png) |
| **Hình 1.** Chọn model ngay dưới ô nhập | **Hình 2.** Top 3 nhà quảng cáo ở ES do Nemotron trả lời, có ghi tên model, số lần tra cứu và thời gian |
| ![Câu hỏi tuần 2 chưa trả lời được](img/opened.png) | ![Dự án Thị trường Đức](img/project_answer.png) |
| **Hình 3.** Creative chạy ở cả 3 nước (tuần 2 chưa trả lời được) | **Hình 4.** Dự án "Thị trường Đức" tự lọc vùng DE |
