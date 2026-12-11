# Tiến độ tuần 6

Cập nhật ngày 09/12/2026. Kế hoạch: [plan.md](plan.md). Tuần trước: [week05/progress.md](../week05/progress.md).

Nhánh `feat/week06-datakit`. Code ads (`mcp_server/`, `crawler/`) không đổi.

## Spec dataset và validator (ngày 1)

- `datakit/spec.py`: đọc `datasets/<tên>/model.yaml` (entity, quan hệ, measure, dimension) và `source.yaml`
  (bảng nguồn). Gõ sai tên khóa, cột không tồn tại, sai kiểu (vd. `sum` trên cột chữ, so cột số với chữ), hai
  đường nối giữa cùng hai entity, khóa YAML bị lặp (PyYAML mặc định lặng lẽ giữ khóa sau) đều báo lỗi; gom hết
  lỗi rồi báo một lần bằng tiếng Việt.
- `datasets/thelook/`: 4 entity (users, orders, order_items, products), 7 measure, 14 dimension. Cột cá nhân của
  users (tên, email, địa chỉ, tọa độ) không khai báo nên không bao giờ được nạp.
- Quyết định nghiệp vụ (đề xuất, chờ duyệt lại nếu cần): doanh thu = tổng `sale_price`, bỏ dòng hàng `Cancelled` và
  `Returned`.

## Tải và nạp (ngày 2)

Lệnh (từ thư mục gốc repo):

```powershell
.\.venv\Scripts\python.exe -m datakit check thelook      # spec + so cột với BigQuery (metadata, miễn phí)
.\.venv\Scripts\python.exe -m datakit estimate thelook   # dry run
.\.venv\Scripts\python.exe -m datakit snapshot thelook   # → data/datakit/thelook/<UTC>/*.parquet + manifest.json
.\.venv\Scripts\python.exe -m datakit load thelook [--replace]   # → schema ds_thelook trong PostgreSQL
```

- **Tải miễn phí**: bảng không có `where` trong `source.yaml` được đọc thẳng bằng `tabledata.list` (không tạo query
  job, không dùng Storage Read API), nên snapshot thelook tính 0 byte. Bảng có `where` phải chạy query: cần
  `--execute`, luôn đặt `maximum_bytes_billed`.
- Snapshot ghi vào thư mục `.partial` rồi mới đổi tên; nếu bảng nguồn bị sửa trong lúc tải (`modified` đổi) thì
  dừng, không giữ bản lẫn cũ/mới.
- Nạp: COPY vào bảng tạm → kiểm tra khóa NULL/khóa có nhiều dòng khác nhau (dừng, không tự chọn) → UPSERT; cả lần
  nạp trong một transaction. `ds_thelook.load_log` ghi running → success/failed, số dòng, số khóa ngoại "mồ côi".
  Snapshot tải bằng model cũ (cột khác) thì từ chối nạp.

Kết quả 04/12 (snapshot `20261204T034702Z`, tải 62 giây, nạp 12,8 giây):

| Bảng | Dòng | Khóa ngoại mồ côi |
|---|---|---|
| users | 100.000 | — |
| orders | 125.212 | 0 (→ users) |
| order_items | 181.404 | 0 (→ orders), 0 (→ products) |
| products | 29.120 | — |

Đối chiếu PostgreSQL với Parquet (đọc bằng DuckDB, độc lập với đường nạp): số đơn theo trạng thái, số dòng hàng,
tổng `sale_price` (10.816.512,78), ngày nhỏ/lớn nhất, số NULL, số chuỗi rỗng, một đơn cụ thể — **khớp hết**. Nạp lại
lần 2 (upsert) cho cùng số dòng.

**Đặc điểm dữ liệu cần nhớ** (dữ liệu giả lập):

- `order_items.created_at` lệch so với `orders.created_at` từ -3,8 đến +95,8 giờ (phân vị 1%–99%); 6.445 dòng hàng
  (3,6%) rơi vào tháng khác với tháng đặt đơn. Model dùng ngày đặt đơn làm mốc thời gian cho mọi số liệu.
- Có ngày ở tương lai: 1.826 dòng hàng tạo sau thời điểm tải, ngày giao hàng tới 11/12/2026.

Test mới: `tests/test_datakit_spec.py` (40), `tests/test_datakit_load.py` (19); không cần database hay BigQuery.

## Đủ 7 bảng, compiler, MCP, LibreChat, đánh giá (ngày 2, làm tiếp không theo lịch)

**7 bảng.** Thêm `inventory_items` (giá vốn → lợi nhuận, tồn kho), `distribution_centers`, `events` (2,4 triệu lượt
web). Snapshot cả 7 bảng cùng lúc (dữ liệu sinh lại hằng ngày, tải khác ngày thì lệch nhau): 0 byte tính tiền, nạp
100–145 giây. Đi tới sản phẩm qua món hàng trong kho (bỏ lối tắt `order_items.product_id`; kiểm 0/181.404 dòng
lệch). Spec thêm: measure lấy cột của bảng cha (`column: inventory_items.cost`), measure `derived`
(`profit = revenue - cogs`), `null_strings` (nguồn ghi chữ "null": 927 khách, 22.563 lượt web).

**Compiler** (`datakit/compiler.py`): measure × group_by (≤ 2, thời gian theo grain) × filters → SQL. Join từ entity
gốc của measure theo cây quan hệ; đi xuống phía "nhiều" thì DISTINCT theo (nhóm, khóa dòng gốc) trước khi gộp —
mỗi dòng gốc tính một lần mỗi nhóm, có thể nằm nhiều nhóm → không trả share_percent, thêm ghi chú và
`<measure>_percent_of_total` (tổng thật lấy từ câu không nhóm). Khác kế hoạch: sum/avg qua fan-out không từ chối mà
tính trên các dòng gốc khác nhau (vd. tuổi trung bình của khách từng mua danh mục X). Nhóm mà mọi measure rỗng bị bỏ;
nhóm null (không liên kết) giữ lại kèm ghi chú.

**Đối chiếu** (`python -m datakit reconcile thelook`, `datasets/thelook/reconcile.yaml`): 12 câu, SQL tay viết độc lập
— **12/12 khớp**. Lỗi tìm ra nhờ chạy thật (unit test không bắt được): `ROUND(double precision, int)` không có trong
PostgreSQL; nhóm có doanh thu NULL (mọi dòng bị hủy) vẫn hiện. `COUNT(DISTINCT)` trên 2,4 triệu dòng 16 s → đếm sau
khi DISTINCT (hash) ~8 s (work_mem 4 MB), ~2 s (64 MB).

**MCP** (`datakit/tools.py`, `server.py`): 4 tool chung `describe`, `query`, `records`, `values`; tên
measure/dimension/grain trong schema sinh từ model.yaml; hướng dẫn = phần chung + phần sinh từ YAML. Chạy bằng
tài khoản chỉ đọc `ads_reader` (bước nạp tự cấp quyền), timeout 45 s, cache theo lần nạp, phiên UTC. Container
`thelook-mcp` (cổng máy 8001), LibreChat nhận server `thelook` (4 tool, 3.650 ký tự hướng dẫn).

**Đánh giá** (`python -m datakit eval thelook`, `datasets/thelook/questions.yaml`; main 15 câu, holdout 6 câu viết
trước lần chạy đầu; DeepSeek `deepseek-flash`):

| Bộ | Kết quả | Ghi chú |
|---|---|---|
| main | 15/15 | M10: `records(sort_by="order_date")` lỗi → sửa tool nhận cả tên dimension (không sửa prompt) |
| holdout | 5/6 → 6/6 | H05 nhóm theo kênh rồi đọc dòng Facebook: trả lời đúng (17.817 = SQL tay), bộ chấm quá chặt → sửa bộ chấm (nhóm theo chiều ≡ lọc một giá trị); sửa sau khi xem kết quả nên ghi cả hai điểm |

Số trong câu trả lời không thấy trong kết quả tool: đều là số tự tính có ghi "tự tính" (chênh lệch nam − nữ) hoặc
"100%" ở dòng tổng.

## Workflow cho dataset mới (skill `/dataset-onboard`)

- `python -m datakit profile <tên> --source <project.dataset>`: chỉ metadata + tabledata.list, mẫu rải trong bảng.
  Trên thelook tự tìm lại được mọi điểm đã phát hiện tay: cột cá nhân (tên cột và dạng giá trị email/IP), chuỗi
  "null", ngày tương lai, kiểu chưa hỗ trợ (GEOGRAPHY), 3 vòng nhiều đường nối (báo cả vòng để người chọn bỏ quan hệ
  nào). Không tự tìm được: độ lệch thời gian giữa hai bảng → để ở bước kiểm sau khi nạp.
- `.claude/skills/dataset-onboard/SKILL.md`: 8 bước (profile → nháp model + hỏi → ước chi phí → tải/nạp → kiểm dữ
  liệu → reconcile → LibreChat → eval), dừng hỏi ở: duyệt model/phạm vi, query tính tiền, kết quả eval.
  Trạng thái lưu ở `datasets/<tên>/status.md` để làm tiếp phiên sau. `model-guide.md`: cách chọn entity, quan hệ,
  measure, dimension, cột cá nhân.

Test: 236 unit test, trong đó 111 của datakit (spec 48, load 19, compiler 26, eval 11, profile 7); không cần database/BigQuery/API.

## Dataset 2: `google_political_ads` qua `/dataset-onboard`

Người dùng chọn dataset gần chủ đề quảng cáo thay cho `chicago_crime`. Chi tiết: `datasets/political_ads/status.md`.

- 4 bảng (quảng cáo 1,64 triệu dòng, nhà quảng cáo, chi tiêu theo tuần, chi tiêu theo vùng); snapshot 30 phút, 0 byte
  tính tiền; nạp 305 s; reconcile 10/10; LibreChat server `political_ads` (cổng 8002).
- Lõi thêm **khóa nhiều cột** (`key: [a, b]`) một cách tổng quát: spec, load (PK, kiểm trùng, ON CONFLICT), compiler
  (fan-out theo mọi cột khóa), tools (records).
- Tiền: mỗi tiền tệ một measure, không cộng; chi tiêu từng quảng cáo là khoảng → tổng cận dưới / cận trên.
- Eval lần 1 (deepseek-flash): main 13/15, holdout 5/6.
- 8 chỗ skill/công cụ phải sửa khi chạy thật (profile lấy mẫu lệch, tọa độ, khóa ngoại khác tên bảng, khóa nhiều
  cột, ví dụ thelook rò vào hướng dẫn chung, snapshot không báo tiến độ, giá trị giữ chỗ chỉ lộ sau khi nạp, cột lệch
  nhãn) → đã sửa hoặc đưa vào skill.

## Bộ công cụ AI (skills, agents, rules, hook)

Tổng quan và bằng chứng: `docs/week06/ai-kit.md`.

- Skills: `dataset-onboard` (cập nhật: gọi agent ở bước 2/5/6/8, bài học dataset 2), `datakit-extend`, `dataset-eval`.
- Agents: `model-reviewer`, `data-auditor`, `reconcile-writer`, `eval-analyst`, thử trên political_ads với đáp án đã
  biết (test mù). data-auditor và eval-analyst tìm đúng đáp án và tìm thêm: lỗi compiler khi trộn ≥ 3 entity gốc
  (**đã sửa** + test), grain tuần gắn nhãn sai với tuần bắt đầu Chủ nhật (M13 chấm đạt nhưng sai), khoảng chi
  "≥ 3 triệu USD" ghi max = 0, nguồn chỉ giữ 7 năm. Danh sách đủ: cuối `datasets/political_ads/status.md`.
- Rules: chi phí, cá nhân, lõi datakit, đánh giá trung thực. Hook `guard.py`: hỏi duyệt query tính tiền, chặn
  stage `.env`, hỏi khi sửa code ads/`.env`, tự chạy test rò tên sau khi sửa `datakit/*.py`. Đã chặn thật một lệnh
  trong lúc làm (báo nhầm → sửa bộ tách lệnh + test hồi quy).
- Lệnh mới: `python -m datakit sql <tên> "SELECT ..."` (phiên chỉ đọc), `reconcile --file` (chạy bản nháp); eval lưu
  cả output tool.

## Sửa sau eval lần 1 và eval lần 2 (political_ads)

Sửa tổng quát (theo `datakit-extend`, kèm test):

- **Grain tuần**: dimension khai báo `week_start: sunday` → nhãn tuần là Chủ nhật đầu tuần (trước đó
  `date_trunc('week')` luôn ra thứ Hai, tuần 29/11/2026 hiện thành 23/11). Spec báo lỗi nếu dùng `week_start` mà
  không có grain `week`.
- **Ghi chú lọc/nhóm đi xuống quan hệ một-nhiều**: lọc hoặc nhóm measure của entity "cha" theo chiều của entity "con"
  → tool ghi rõ "tính TOÀN BỘ mỗi <cha> có ít nhất một <con> thỏa điều kiện". Ghi chú "nhiều nhóm" chỉ hiện khi có nhóm.
- **Bộ chấm**: `answer_sql` (SQL tính đáp án lúc chấm, phiên chỉ đọc) — mọi số/ngày/chữ nó trả phải có trong câu trả
  lời (làm tròn 0,5%, có tỷ/triệu 1%; ngày nhiều cách viết). Bắt trường hợp gọi tool đúng mà trả lời sai (M13 lần 1).
  Sửa báo nhầm số: "3,106 tỷ" là số thập phân; số nằm trong nhãn khoảng ("450000-500000") tính là có trong output tool.
- `readonly_conninfo()` dùng chung cho lệnh `sql` và `answer_sql`.

Eval lần 2 (04/12, deepseek-flash):

| Bộ | Lần 1 | Lần 2 |
|---|---|---|
| main | 13/15 | 13/15 (M13 giờ đúng ngày; trượt M01, M03) |
| holdout | 5/6 | 4/6 (trượt H01, H06) |

Theo `answer_sql`, số/ngày trong cả 21 câu trả lời đều đúng. 4 câu trượt cùng một kiểu như lần 1: mô hình thêm bộ lọc
`ad_region` = nước của tiền tệ vào measure chi tiêu (thừa, đổi nghĩa thành "nhà quảng cáo có ít nhất một quảng cáo ở
nước đó"; số vẫn đúng vì mỗi tiền tệ gắn một nước). Ghi chú mới của tool chưa đủ để mô hình bỏ bộ lọc. H01, H06 đã xem
khi phân tích → dùng để sửa thì chuyển sang main, viết câu holdout mới.

Test: 262 unit test.

## Scope của measure + eval lần 3 (09/12)

**Nhu cầu** (4 câu trượt lần 2): người dùng nói "ở Mỹ" → mô hình lọc nước quảng cáo vào measure chi tiêu vốn chỉ thuộc
một nước: thừa, chậm (đi qua bảng 1,6 triệu dòng), đổi nghĩa. **Thiết kế** (skill `datakit-extend`): measure khai báo
`scope: {<chiều>: <giá trị>}`; compiler bỏ bộ lọc eq/in trùng scope cho measure đó và ghi chú; tool nói rõ phạm vi
trong mô tả measure; bộ chấm dùng cùng hàm `scope_redundant`; `reconcile` tự kiểm mỗi khai báo (không lọc = có lọc)
và có `--timeout` (mặc định 120 s/câu, quá giờ báo "QUÁ GIỜ" thay vì treo). Model cũ không đổi gì.

**Kiểm**: 268 unit test; thelook reconcile 12/12; political_ads 10/11 câu SQL tay (câu nặng "chi USD theo định dạng"
quá giờ, không liên quan) + 1 câu mới cho scope khớp; 36 phép kiểm scope: 3 lệch → **bắt được khai báo sai** (nhà
quảng cáo "GB, US" chi cả USD và GBP) → bỏ 3 khai báo đó. MCP: `spend_usd` lọc US 21,6 s → 0,1 s.

**Eval lần 3** (deepseek-flash; H01/H06 đã chuyển sang main, H07/H08 viết mới trước khi chạy):

| | Lần 2 | Lần 2 chấm lại bằng bộ chấm mới | Lần 3 |
|---|---|---|---|
| main | 13/15 | 15/15 | 17/17 |
| holdout | 4/6 | 6/6 | 6/6 |
| câu mô hình lọc nước vào measure chi tiêu (main+holdout) | 8 | | 2 |
| thời gian TB/câu (main / holdout) | 19,6 / 13,2 s | | 11,2 / 10,0 s |

Điểm tăng chủ yếu do bộ chấm (số trả lời lần 2 vốn đã đúng). Cải thiện thật: nhanh hơn ~40% (main), mô hình ít lọc
thừa hơn, và nghĩa câu trả lời được bảo đảm khi mô hình vẫn lọc. `answer_sql`: không thiếu giá trị nào ở cả 23 câu.

## Bộ công cụ AI cho mọi phần việc (09/12, theo yêu cầu mentor)

Bảng phần việc → skill/agent/rule ở `docs/week06/ai-kit.md`. Thêm: skills `crawl-data`, `mcp-tool`, `librechat-tune`,
`local-deploy`; agents `mcp-tester`, `stack-doctor`; rule `docker-local`; hook hỏi duyệt lệnh xóa volume Docker (test);
script `scripts/mcp_smoke.py` (gọi thật tool MCP qua HTTP, không tốn token). Đã dùng thật: `local-deploy` (build 2
service datakit, 4 phép kiểm đạt), `crawl-data` bước 1 (pilot 1.000 dòng, 0 byte), `mcp_smoke` trên cả 3 server.

## Dataset 3: `san_francisco_bikeshare` qua `/dataset-onboard` (09/12)

Chạy trong phiên mới chỉ bằng `/dataset-onboard sf_bikeshare bigquery-public-data.san_francisco_bikeshare`, đúng việc
"đo bộ công cụ trên dataset 3". Người dùng chỉ trả lời ở điểm dừng bước 2 (4 câu, đều chọn phương án đề xuất); không
phải hướng dẫn tay lần nào. Chi tiết: `datasets/sf_bikeshare/status.md`.

- 3 bảng: chuyến đi (1,95 triệu dòng), trạm hiện nay (472), khu vực (6); bỏ trạng thái trạm (ảnh chụp tức thời).
  0 byte tính tiền; tải + nạp ~10 phút.
- Đặc điểm khó của dataset: hai thời kỳ ghi khác nhau (29/08/2013–31/08/2016 và 28/06/2017–30/04/2018, giữa là
  khoảng trống). Mã trạm và số hiệu xe bị dùng lại, tên trạm đổi kiểu viết, loại người dùng nằm ở hai cột → chuyến
  không nối với bảng trạm; mọi đặc điểm ghi vào mô tả model. Không phải sửa lõi datakit.
- Reconcile 12/12 khớp. Eval lần 1 (deepseek-flash): main 16/16, holdout 6/6, 5–11 s/câu; mô hình tự nêu khoảng
  trống dữ liệu và các tên trạm khác nhau trong câu trả lời.
- Chỗ bộ công cụ cần sửa: profile không phát hiện mã bị dùng lại giữa các thời kỳ; snapshot bị ngắt để lại `.partial`
  rỗng, không làm tiếp; `mcp_smoke.py` liệt kê server cứng; bộ chấm coi số tự cộng là "không thấy trong tool".
- Engine chưa có (để sau): nhóm theo giờ trong ngày / thứ trong tuần, ghép hai cột thành một chiều, ánh xạ tên chuẩn.

## Giờ trong ngày, thứ trong tuần (09/12, skill `datakit-extend`)

- Nhu cầu: chatbot sf_bikeshare trả lời "không có" cho "giờ cao điểm" (kiểu câu hay gặp với mọi dữ liệu có giờ).
- Thiết kế chung, tương thích ngược: hai grain mới `hour_of_day` (0–23, chỉ cột timestamp) và `day_of_week` (nhãn
  "Thứ Hai" … "Chủ nhật", sắp theo thứ tự trong tuần), bật trong `grains` của chiều time. Nhóm `'<chiều>:day_of_week'`;
  lọc `{dimension: '<chiều>:day_of_week', op: in, value: [6, 7]}` (nhận số hoặc tên thứ), `hour_of_day` gte/lte.
  Model không khai thì không đổi gì.
- Sửa: `spec.py` (grain, kiểm hour_of_day chỉ cho timestamp), `compiler.py` (nhóm, lọc theo phần), `tools.py` (tên
  chiều dạng `<chiều>:<phần>` trong filters, `describe`), hướng dẫn chung cho mô hình, bộ chấm. 14 test mới (286 đạt).
- Bật cho `sf_bikeshare.trip_start` (giờ địa phương) và `thelook.order_date`, `thelook.event_date` (UTC); political_ads
  không có giờ (chi tiêu theo tuần) nên không bật.
- Đối chiếu (agent reconcile-writer, SQL tay dùng `to_char(..., 'HH24'/'ID')`, khác cách của compiler): sf_bikeshare
  15/15 (+3), thelook 14/14 (+2); political_ads không lệch câu nào, 2 câu nặng đã biết quá giờ 120 s.
- Kết quả thật: đỉnh 8h (240.965 chuyến) và 17h (239.800), cuối tuần thấp hơn hẳn — khớp lần kiểm độc lập của
  agent data-auditor trước đó.

## Skill `dataset-discover`: tự tìm câu chatbot chưa trả lời được (09/12)

- Ý tưởng của người dùng: mỗi dataset khác nhau nên cần một skill tự khám phá dataset cần thêm gì. Thiết kế: phát
  hiện thì tự động, mở rộng engine thì người dùng duyệt, và chỉ thêm khả năng CHUNG (không code riêng cho một
  dataset).
- Quy trình: agent `user-questions` viết 30 câu CHỈ từ profile nguồn (không đọc model, để không chiều theo tool) →
  dịch từng câu sang lời gọi tool → gọi thật qua `mcp_smoke.py --cases` (không tốn token mô hình) → xếp loại A (được),
  A* (mô hình phải tự tính), B (thiếu khai báo model), C (thiếu engine), D (dữ liệu không có) → `discovery.md` → hỏi duyệt.
- Chạy trên sf_bikeshare: A 13, A* 6, B 0, C 8, D 3. Phát hiện quan trọng nhất: D21 "tuyến phổ biến nhất" gọi được
  nhưng trả **sai ý** (nhóm 2 chiều sắp theo chiều đầu → ra tuyến của trạm đầu bảng chữ cái, 83 chuyến). Lỗi kiểu
  này chỉ lộ ra khi gọi thật và đọc kết quả.
- Người dùng duyệt "xếp hạng khi nhóm 2 chiều": `query(rank: "overall")` (top cặp toàn bộ) và `per_group: N` (top N
  mỗi nhóm của chiều đầu); mặc định giữ cách sắp cũ, kèm ghi chú chỉ cách khi trang hiện tại không phải top cặp.
  D21 → đúng (9.150 chuyến, Harry Bridges Plaza → Embarcadero at Sansome). Trung vị/phân vị, trung bình mỗi ngày,
  so hai cột: để sau.

## Chấm lại 3 dataset + dataset-discover trên thelook, political_ads (10/12)

**Eval qua LibreChat sau giờ/thứ và xếp hạng 2 chiều** (deepseek-flash):

| Dataset | Main | Holdout | TB s/câu (main / holdout) | Lần trước |
|---|---|---|---|---|
| sf_bikeshare | 16/16 | 5/6 | 4,8 / 4,2 | 16/16, 6/6 |
| thelook | 15/15 | 6/6 | 5,4 / 6,7 | 15/15, 5/6 |
| political_ads | 17/17 | 6/6 | 11,1 / 8,7 | 17/17, 6/6 |

Không câu nào tụt vì thay đổi engine. Câu trượt duy nhất (sf H05 "thu bao nhiêu tiền") trả lời đúng là không có dữ
liệu doanh thu, nhưng gọi thêm `query` để đưa số chuyến nên bộ chấm đánh trượt. Mọi số "không thấy trong kết quả tool"
đã kiểm tay: là phép cộng/trừ mô hình tự tính và có ghi "tự tính".
Người dùng duyệt nới bộ chấm: câu về dữ liệu không có dùng `expect: {any_call: true}` (gọi tool gì cũng được, chấm
bằng `answer_has`), áp cho cả 4 câu kiểu này ở 3 dataset. Chấm lại file đã lưu: sf_bikeshare holdout 5/6 → 6/6, các bộ
khác không đổi.

**dataset-discover** (mỗi dataset 30 câu tự sinh, chỉ từ profile; gọi thật, không tốn token mô hình):

| Dataset | A | A* | B | C | D |
|---|---|---|---|---|---|
| sf_bikeshare (09/12, sau khi sửa) | 14 | 6 | 0 | 6 | 4 |
| thelook | 12 | 9 | 2 | 5 | 2 |
| political_ads | 10 | 7 | 2 | 5 | 6 |

"Xếp hạng khi nhóm 2 chiều" (làm 09/12 từ sf_bikeshare) trả lời thẳng thêm 4 câu ở hai dataset kia: top 3 danh mục
mỗi nước, top 5 sản phẩm tồn mỗi kho, cặp kho → nước, top 3 nhà quảng cáo mỗi nước. Đây là bằng chứng khả năng
thêm cho một dataset dùng được cho dataset khác.

Khả năng còn thiếu, gom trên cả ba dataset:

| Khả năng (chung) | Câu cần (sf / thelook / political) | Ghi chú |
|---|---|---|
| Trung vị / phân vị | 2 / 2 / 2 | cả ba dataset; measure `agg: percentile` |
| So sánh hai kỳ (% thay đổi) | 1 / 2 / 3 (đang A*: mô hình tự tính) | tham số kiểu "so với kỳ trước" khi nhóm theo thời gian |
| Cohort / quay lại / giao hai kỳ | 1 / 2 / 3 | khó, để sau |
| Nhóm không phát sinh (sản phẩm không bán được) | 0 / 1 / 0 | để sau |
| `records` cắt chuỗi dài | — / — / 1 (36.000 ký tự cho 10 dòng) | tốn token mô hình |

Loại B (sửa model, không đụng engine), người dùng duyệt và đã làm: thelook thêm grain tuần cho ngày đăng ký và chiều
`items_per_order`; political_ads thêm giờ/thứ cho ngày bắt đầu chạy quảng cáo. Gọi lại: 4 câu B → A/A*. Measure tỷ lệ
(hoàn hàng, biên lãi gộp, mua mỗi phiên): chưa làm.

**Bộ công cụ AI, sửa lỗi gặp khi chạy thật:** test `tests/test_deploy_config.py` kiểm service datakit có đủ ở
`compose.yaml` / `librechat.yaml` / `mcp_smoke.py` / bảng `local-deploy` (trước đây sf_bikeshare thiếu, phải thêm sau);
`dataset-onboard`: mô tả viết từ profile gắn `(chưa kiểm)` và bước 5 phải xác nhận trên dữ liệu thật; snapshot bị
ngắt để lại `.partial`; `model-guide`: derived vẫn khai `entity`.

## Trung vị / phân vị (10/12, skill `datakit-extend`, issue #31)

- Nhu cầu: 6 câu discover ở cả 3 dataset hỏi trung vị/p90; trung bình bị giá trị cực lớn kéo lệch (chuyến xe ≥ 24
  giờ, quảng cáo chạy hàng năm).
- Thiết kế: measure `agg: percentile, column, p` → `percentile_cont(p) WITHIN GROUP (ORDER BY cột)`, có `where`
  (FILTER) như measure khác; fan-out xử lý như `avg` (DISTINCT theo khóa trước khi tính). Không cộng được → không
  `share_percent`. Derived dùng được để đổi đơn vị (`<phân vị theo giây> / 60`). Model cũ không đổi.
- Test: 2 test spec (hợp lệ, 6 lỗi), 4 test compiler (SQL, không share, fan-out, xếp hạng per_group).
- Khai: sf_bikeshare `median_trip_minutes`, `p90_trip_minutes`; thelook `median_item_price`; political_ads
  `median_days_running`. Reconcile thêm 1 câu SQL tay mỗi dataset: khớp.
- Kết quả: 3 câu discover C → A (sf trung vị 9,05 phút so với TB 16,8; p90 21,4 phút; political trung vị ngày
  chạy TEXT 14 / IMAGE 9 / VIDEO 7). Còn C: phân vị hai tầng (giá trị **đơn** trung vị, chi tiêu trung vị **của
  nhà quảng cáo**) → #32.

## Measure tỷ lệ thelook (11/12)

- 3 measure derived đã duyệt ở discover: `gross_margin_percent = (revenue - cogs) / revenue * 100`,
  `return_rate_percent = returned_items / items * 100`, `purchases_per_100_sessions = purchase_events / sessions * 100`.
  Chỉ sửa `model.yaml` (derived không lồng nhau nên biên lãi viết lại từ revenue, cogs).
- Lượt mua mỗi phiên làm tròn 2 chữ số chỉ còn 0,26/0,27 cho 5 kênh → đổi sang trên 100 phiên (26,3–26,8).
- Reconcile thelook 20/20 (thêm 3 câu SQL tay); gọi thật qua server chạy local. Discover D10, D11, D23: A* → A.
- Deploy `thelook-mcp` (4 phép kiểm đạt; lượt mua theo kênh 30,7 s trong container). Eval lần 3: main 14/15,
  holdout 6/6; M06 dùng measure mới; M10 trượt vì mô hình chọn bảng dòng hàng thay vì đơn, chạy lại 2 lần đều đạt
  (dao động mô hình, để mở).

## Dọn phát hiện dữ liệu political_ads (11/12)

Kiểm lại bằng SQL 5 phát hiện còn mở của `data-auditor` (04/12), đều đúng; sửa mô tả trong `model.yaml` (không đổi
measure): `num_of_days` là số ngày CÓ hiển thị (43% ít hơn khoảng đầu–cuối); nhắm giới/tuổi là danh sách → lọc
`contains` (nhắm nữ 552 nghìn so với 49 nghìn nếu dùng eq) và trống = không có thông tin; `geo_state` trống còn là
vùng không có mã; 506 tên chỉ khác hoa/thường là tài khoản khác nhau (không gộp, lọc `contains`); ZAR theo vùng
thấp hơn theo tuần 19%. Deploy `political-ads-mcp`, gọi thử 3 lời gọi đạt. Còn mở: `geo_area`, lọc qua một-nhiều.

## `records` cắt chuỗi dài (11/12, issue #32)

- Vấn đề: `records` trả nguyên mọi cột chữ. political_ads có 503 nghìn quảng cáo với danh sách vùng nhắm dài hơn
  200 ký tự (dài nhất 304.640 ký tự, là danh sách mã bưu chính), vừa tốn token vừa dễ vượt giới hạn ngữ cảnh.
- Sửa trong lõi, dùng chung cho mọi dataset (`datakit/tools.py`): khi trả từ 2 dòng trở lên, chuỗi dài hơn
  `MAX_TEXT = 200` ký tự bị cắt còn 200 ký tự đầu + "…(còn N ký tự)", kèm `notes` ghi cột nào bị cắt và cách xem
  đủ. Chỉ có 1 dòng (lọc đúng 1 bản ghi hoặc `limit=1`) thì trả đủ. Không đổi SQL, không đổi `model.yaml`.
- Test: 3 test (cắt khi nhiều dòng, 1 dòng giữ nguyên, chuỗi ngắn không có note); 321 test đạt.
- Đo thật trên DB local (political_ads, 10 quảng cáo nhắm theo mã bưu chính New York): **2.338.476 → 7.702 ký
  tự**. 10 quảng cáo mới nhất (chuỗi ngắn): 5.598 ký tự, không đổi.
- Còn mở: 1 dòng vẫn có thể dài tới ~300 nghìn ký tự (đo `limit=1`: 82.115 ký tự).

## Eval chạy 3 lần mỗi câu: đo độ ổn định (11/12)

- Vì sao: mô hình không tất định (thelook M10 từng trượt rồi chạy lại đạt), nên một lần chạy 15/15 chưa nói được
  nhiều. Thêm `python -m datakit eval <tên> --repeat N` (mặc định 1): chạy cả bộ N lần, in tỷ lệ đạt và câu lúc
  đạt lúc trượt (`evaluate.summarize`, 2 test). Skill `dataset-eval` ghi cách dùng.
- Chạy sau khi deploy bản `records` cắt chuỗi. deepseek-flash, 3 dataset × main + holdout × 3 lần = 198 lượt hỏi
  (`data/datakit/eval/*_r3.json`, log `run_r3_20261211.log`):

| Dataset | Main | Holdout | Câu lúc đạt lúc trượt |
|---|---|---|---|
| thelook | 43/45 | 18/18 | M05 2/3, M10 2/3 |
| political_ads | 50/51 | 17/18 | M01 2/3, H07 2/3 |
| sf_bikeshare | 48/48 | 17/18 | H04 2/3 |
| **Tổng** | **141/144 (97,9%)** | **52/54 (96,3%)** | **193/198 (97,5%)**; không câu nào luôn trượt |

- Đọc câu trả lời thật của cả 5 lượt trượt:

| Lượt trượt | Mô hình làm gì | Câu trả lời | Loại |
|---|---|---|---|
| thelook M05 lần 3 | nhóm theo giới tính người mua thay vì `department` | số **đúng** (khách nam chỉ mua hàng Men nên hai cách ra cùng số) | mô hình chọn chiều khác; số trùng nhờ dữ liệu |
| thelook M10 lần 3 | `records` của dòng hàng thay vì đơn | **sai ý**: liệt kê 5 dòng hàng (2 dòng cùng một đơn), không phải 5 đơn | mô hình (lỗi đã biết từ eval lần 3) |
| political_ads M01 lần 2 | nhóm theo `ad_region` thay vì không nhóm | số **đúng** (3,47 tỷ USD, khớp `answer_sql`) | bộ chấm chặt đường gọi tool |
| political_ads H07 lần 1 | nhóm theo nước nhà quảng cáo + theo quý | số **đúng** (2,45 tỷ ARS, khớp `answer_sql`) | bộ chấm chặt đường gọi tool |
| sf_bikeshare H04 lần 3 | hỏi riêng từng tháng thay vì một khoảng | **đúng** (1/2017 không có dữ liệu, khoảng trống 09/2016–06/2017) | bộ chấm chặt đường gọi tool |

  → Câu trả lời đúng: **197/198**. Chỉ M10 sai thật.
- **Giữ bộ chấm như cũ (người dùng quyết 11/12):** đạt phải gọi đúng tool, số đúng mà đi đường khác vẫn tính trượt.
  Điểm báo cáo là 193/198; 197/198 chỉ là số câu trả lời đúng, ghi kèm để giải thích. (Đã thử nới "số khớp
  `answer_sql` thì đạt": 193 → 195/198, rồi hoàn lại.)
- 17 lượt có "số không thấy trong kết quả tool": 8 lượt ghi rõ "tự tính". 9 lượt còn lại đã kiểm tay: đổi đơn vị
  (₹2,459 tỷ = 245,9 crore), ví dụ minh họa ("100–200 USD"), phép cộng đúng (49.463 + 6.901 = 56.364). **Một phép
  cộng sai**: sf_bikeshare M08 lần 3 ghi "152.334 chuyến (tự cộng: 92.014 + 30.160)", đúng là 122.174; lượt này
  vẫn chấm ĐẠT vì số chính (205.564) đúng. Bằng chứng thêm cho cách làm từ tuần 5: phép tính nên nằm trong SQL, không
  để mô hình tự tính; bộ chấm đã đánh dấu đúng số này để người đọc kiểm.

## Agent `eval-writer`: câu holdout có đề và đáp án độc lập với chatbot (11/12)

- Vấn đề: `questions.yaml` do phiên chính viết, mà phiên chính đã đọc `model.yaml` và compiler → dễ ra câu "vừa
  vặn" với tool, và nếu compiler tính sai một kiểu thì đáp án tay cũng dễ sai theo.
- Tách ba vai (skill `dataset-eval`, mục "Viết câu holdout mới"): đề do `user-questions` (chỉ đọc profile); đáp án
  `answer_sql` do agent mới `eval-writer` (KHÔNG đọc `model.yaml`, compiler, bộ câu cũ; chạy thử từng SQL trên dữ liệu;
  giả định nghĩa nghiệp vụ chưa chốt thì báo để hỏi người dùng); `expect` do phiên chính viết trước lần chạy đầu.
- Thử trên sf_bikeshare: 20 câu → chọn 7 theo kiểu (so sánh nhóm, so sánh hai kỳ, giờ/thứ, phân vị, tuyến, phễu,
  dữ liệu không có) → H07–H13. `eval-writer` hỏi lại 2 giả định, người dùng chốt. Đáp án độc lập trùng số đã
  reconcile trước đó (trung vị 9,05 phút, p90 21,43) dù agent không đọc tài liệu đó.
- Chạy 3 lần: **17/21**. Tìm ra **lỗ hổng thật** mà 22 câu cũ không bắt: "% chuyến trả xe tại trạm mượn" (so hai
  cột trong cùng một dòng) — engine không làm được, mô hình gọi 20–30 lần rồi hết lượt, không trả lời (0/3).
  Chi tiết: `datasets/sf_bikeshare/status.md`.

## Việc tiếp theo

- Engine: so hai chiều trong cùng một dòng (vd. trạm đi = trạm đến) để trả lời H12 sf_bikeshare; và khi tool không
  làm được, mô hình nên nói "không tính trực tiếp được" thay vì gọi vòng tới hết lượt.

- Phát hiện dữ liệu political_ads: đã dọn 11/12 (xem mục trên); còn `geo_area` và lọc qua một-nhiều.
- Ý tưởng (09/12): bước tùy chọn tìm kiểu câu hỏi 4 tool không trả lời được (tăng trưởng kỳ trước, phễu, cohort,
  thời lượng, trung vị) → kiểu chung thêm vào lõi; kiểu riêng khai báo trong YAML (`analyses:`), bắt buộc kèm
  reconcile + câu eval. Thử trước với phễu trên `thelook.events`.
