# DAC — Phân tích dữ liệu quảng cáo bằng LLM và MCP

Chatbot trả lời câu hỏi về số liệu bằng ngôn ngữ tự nhiên, chạy trên LibreChat. Mô hình AI không viết SQL: nó chỉ
chọn thước đo, cách nhóm, bộ lọc có sẵn; MCP server tự dựng câu truy vấn chỉ đọc trên PostgreSQL local.

- **Chatbot quảng cáo** (tuần 1–5): Google Ads Transparency Center (BigQuery công khai), vùng DE/FR/ES, tháng 10/2026,
  45,5 triệu dòng.
- **datakit** (tuần 6): cùng một engine cho mọi dataset BigQuery, mỗi dataset chỉ mô tả bằng một file YAML. Đã có 3
  chatbot: cửa hàng thời trang `thelook`, quảng cáo chính trị `political_ads`, xe đạp công cộng `sf_bikeshare`.
  Dataset mới dựng bằng lệnh `/dataset-onboard` trong Claude Code.

```text
BigQuery ──(tải 1 lần)──> file Parquet ──> PostgreSQL
LibreChat ──> mô hình AI ──(gọi tool)──> MCP server (dac-ads, thelook, political_ads, sf_bikeshare; chỉ đọc) ──> PostgreSQL
```

| Thư mục | Nội dung |
|---|---|
| `crawler/`, `scripts/crawl.py` | Lấy dữ liệu BigQuery, lưu Parquet, nạp PostgreSQL |
| `mcp_server/ads_server.py`, `mcp_server/ads/` | MCP server quảng cáo: 3 tool linh hoạt (`data_info`, `ads_stats`, `ads_lookup`), kèm hướng dẫn cho mô hình |
| `datakit/` | Engine dùng chung (tuần 6): khảo sát nguồn, tải, nạp, compiler SQL, 4 tool MCP, đối chiếu, chấm điểm |
| `datasets/<tên>/` | Mô tả từng dataset cho datakit (`model.yaml`, `source.yaml`), trạng thái, bộ câu hỏi, README |
| `librechat/` | Cấu hình LibreChat (giao diện chat chính), nối với các MCP server |
| `.claude/` | Bộ công cụ AI cho Claude Code: skills, agents, rules, hook ([tổng quan](docs/week06/ai-kit.md)) |
| `chat_app/` | App chat Streamlit (tuần 3), không phát triển tiếp từ 27/11 |
| `db/` | Schema (`init/`) và migration cho database đã có (`migrations/`) |
| `sql/`, `docs/` | SQL nguồn, tài liệu từng tuần |
| `tests/` | Kiểm thử, không cần database hay BigQuery |

## Hướng dẫn

- [Dùng chatbot trên LibreChat](docs/guides/chatbot.md): tạo agent, cách hỏi, đọc câu trả lời.
- [Cài đặt và chạy local](docs/guides/install.md): mọi dataset (ads + datakit), kiểm, cập nhật, lỗi thường gặp.
- [Thêm dataset mới bằng bộ công cụ AI](docs/guides/onboard-dataset.md): `/dataset-onboard`, 9 bước, điểm dừng.
- Trang mô tả từng dataset datakit (tuần 6): [thelook](datasets/thelook/README.md),
  [political_ads](datasets/political_ads/README.md), [sf_bikeshare](datasets/sf_bikeshare/README.md).

## Yêu cầu

- Docker Desktop (có Docker Compose).
- Python 3.12+ để chạy crawler.
- Ổ trống: vài trăm MB nếu chỉ chạy dữ liệu mẫu; khoảng 40 GB nếu nạp đủ (database 17 GB, Parquet 2,3 GB).
- API key của một mô hình có tool calling: DeepSeek (khuyên dùng, trả phí nhưng rẻ), OpenRouter (model
  `:free`) hoặc GitHub Models; đã cấu hình sẵn trong `librechat/librechat.yaml`.

## Chạy từ đầu

### 1. Cấu hình

```powershell
git clone https://github.com/dtvn-training/2026-HN-LeDucChinh.git
cd 2026-HN-LeDucChinh
copy .env.example .env                     # điền PGPASSWORD và POSTGRES_PASSWORD (giống nhau), PGPORT=5433
copy librechat\.env.example librechat\.env
python scripts\gen_librechat_secrets.py    # dán kết quả vào librechat\.env, rồi điền API key mô hình
```

Không commit `.env` và `librechat/.env`; cả hai đã có trong `.gitignore`.

### 2. Database

```powershell
docker compose up -d                       # PostgreSQL 17 tại 127.0.0.1:5433, tự tạo bảng
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3. Dữ liệu

**Chạy thử nhanh với dữ liệu mẫu (có sẵn trong repo, 2,7 MB, vài giây):**

```powershell
.\.venv\Scripts\python.exe scripts\crawl.py --load-snapshot samples\oct2026_de_fr_es --truncate-first
```

Mẫu gồm 37.526 creative (1/1000, chọn cố định theo `crc32(creative_id)`) với mọi bản ghi vùng của
chúng: 45.497 dòng. Số đếm nhỏ hơn dữ liệu thật khoảng 1000 lần nhưng thứ hạng gần giống (top nhà
quảng cáo DE vẫn là Booking.com, Idealo, Amazon). `crawl_log` ghi mode `sample` để không nhầm với nạp đủ.
Tạo lại mẫu từ snapshot đầy đủ: `scripts\make_sample.py`.

**Dữ liệu đầy đủ (45,5 triệu dòng tháng 10/2026, DE/FR/ES).** File Parquet 2,3 GB không nằm trong git:

- **Tải về**: [Google Drive](https://drive.google.com/drive/folders/1jB2ULYdrgqpoZKqh7NjSw4pk95oXj4gC) (cần quyền xem;
  bị từ chối thì xin chủ thư mục). Đặt cả thư mục vào `data/snapshots/scope_de_fr_es_20261001_20261031/`
  (gồm `snapshot.parquet` và `manifest.json`). Kiểm tra file nguyên vẹn:

  ```powershell
  certutil -hashfile data\snapshots\scope_de_fr_es_20261001_20261031\snapshot.parquet SHA256
  # 13b3e8a46a12d82902d2cedb4254e5576626af7164ca0acdf32e73ba560d15e2
  ```

- **Tự quét BigQuery**: cần project GCP và `gcloud auth application-default login`; quét khoảng
  73 GB (trong hạn mức miễn phí 1 TB/tháng). Sửa `BQ_PROJECT` trong `crawler/settings.py`.

  ```powershell
  .\.venv\Scripts\python.exe scripts\crawl.py --snapshot             # dry run: xem số byte
  .\.venv\Scripts\python.exe scripts\crawl.py --snapshot --execute   # quét thật, đúng 1 lần
  ```

Nạp vào PostgreSQL (chỉ đọc file, không đụng BigQuery):

```powershell
.\.venv\Scripts\python.exe scripts\crawl.py --load-snapshot --limit 2000000   # thử 2 triệu dòng đầu
.\.venv\Scripts\python.exe scripts\crawl.py --load-snapshot --truncate-first  # đủ 45,5 triệu dòng
```

Nạp đủ mất khoảng 1,5 giờ trên máy 16 GB RAM, database khoảng 17 GB. Sau khi nạp, crawler tự dựng
bảng phẳng `ad_facts` cho MCP tool (khoảng 22 phút); muốn dựng lại riêng: `scripts\crawl.py --refresh-facts`.
Bảng tổng hợp `agg_*` của tuần 2 không còn được tool dùng, chỉ để đối chiếu số
(`scripts\crawl.py --refresh-aggregates` rồi `scripts\check_facts.py`).
Không mở bảng lớn bằng "View All Rows" trong pgAdmin (tải hết vào RAM); dùng "First 100 Rows".

### 4. Chat

Các MCP server (`ads-mcp` cổng 8000, `thelook-mcp` 8001, `political-ads-mcp` 8002, `sf-bikeshare-mcp` 8003) và
LibreChat chạy bằng Docker Compose. Dataset datakit phải nạp trước (xem [hướng dẫn cài đặt](docs/guides/install.md)):

```powershell
docker compose --profile chat up -d --build
```

Trên Windows, nếu build báo `additional privileges requested ... --allow=fs.read`: chạy `set COMPOSE_BAKE=false`
rồi chạy lại lệnh trên.

**LibreChat**: mở http://localhost:3080, tạo tài khoản (lần đầu). Tạo Agent: chọn mô hình, ví dụ DeepSeek
`deepseek-flash`, thêm MỘT MCP server (`dac-ads` 3 tool, hoặc `thelook`/`political_ads`/`sf_bikeshare` 4 tool), lưu
rồi chat với Agent đó. Sau khi tạo tài khoản, đặt `ALLOW_REGISTRATION=false` trong `librechat/.env` rồi chạy lại lệnh
trên. Cách hỏi: [hướng dẫn dùng chatbot](docs/guides/chatbot.md).

Thử: "Top 10 nhà quảng cáo ở DE?", "Phân bố định dạng quảng cáo ở FR?", "Dữ liệu nạp đến đâu rồi?".

**App chat Streamlit** (tuần 3, không phát triển tiếp; cần `ads-mcp` đang chạy, key mô hình lấy từ `.env` hoặc
`librechat/.env`):

```powershell
.\.venv\Scripts\python.exe -m pip install -r chat_app\requirements.txt
.\.venv\Scripts\python.exe -m streamlit run chat_app\app.py
```

Hoặc gõ `chat` trong cmd (`.\chat` trong PowerShell), hay bấm đúp `chat.cmd`: file này bật `ads-mcp` rồi chạy
app.

Mở http://localhost:8501. Chọn model ở nút dưới ô nhập (đổi được giữa chừng), lịch sử chat và dự án ở thanh
bên, cách dùng ở trang **Hướng dẫn**. Chat và dự án lưu trong `data/chats/`, `data/projects/`.

## MCP server quảng cáo

3 tool, chỉ đọc (`default_transaction_read_only`, timeout 50 giây). `ads_stats` ghép thước đo × chiều nhóm ×
bộ lọc từ danh mục cố định, code tự dựng SQL có tham số, nên mô hình không tự viết SQL. Tool đọc bảng phẳng
`ad_facts` (dựng lại sau mỗi lần nạp bằng `crawler/facts.py`). Server gửi kèm hướng dẫn cho mô hình
(`INSTRUCTIONS` trong `ads_server.py`): phạm vi dữ liệu, chọn tool nào, cách đọc số, không bịa số.
Kết quả dài được chia trang (50 dòng, "xem tiếp"); câu quá nặng được chia từng phần ("tiếp", "tất cả"). Chi tiết:
[docs/week03/progress.md](docs/week03/progress.md), [tuần 4](docs/week04/progress.md), [tuần 5](docs/week05/progress.md).

## datakit: chatbot cho dataset bất kỳ

Mỗi dataset BigQuery được mô tả bằng `datasets/<tên>/model.yaml` (thực thể, quan hệ, thước đo, chiều, thứ không có)
và `source.yaml` (lấy bảng nào). Cùng một engine `datakit/` cho mọi dataset; 4 tool `describe`, `query`, `records`,
`values`. Tải bằng `tabledata.list` nên không tốn byte BigQuery tính tiền.

```powershell
.\.venv\Scripts\python.exe -m datakit check|estimate|snapshot|load|reconcile|eval <tên>
.\.venv\Scripts\python.exe -m datakit sql <tên> "SELECT ..."        # SQL chỉ đọc trên dataset đã nạp
```

| Dataset | Dữ liệu | Dòng | Đối chiếu SQL tay | Chấm main / holdout |
|---|---|---|---|---|
| [thelook](datasets/thelook/README.md) | Cửa hàng thời trang online (giả lập) | 3,35 triệu | 12/12 | 15/15 / 6/6 |
| [political_ads](datasets/political_ads/README.md) | Quảng cáo chính trị trên Google | 2 triệu | 12/12 | 17/17 / 6/6 |
| [sf_bikeshare](datasets/sf_bikeshare/README.md) | Xe đạp công cộng San Francisco 2013–2018 | 1,95 triệu | 12/12 | 16/16 / 6/6 |

Thêm dataset mới: gõ `/dataset-onboard <tên> <project.dataset>` trong Claude Code
([hướng dẫn](docs/guides/onboard-dataset.md)); dataset thứ 3 dựng xong trong khoảng 20 phút.

```powershell
# stdio: Claude Desktop, MCP Inspector
npx @modelcontextprotocol/inspector .\.venv\Scripts\python.exe mcp_server\ads_server.py
# HTTP: http://127.0.0.1:8000/mcp (container ads-mcp chạy cách này)
.\.venv\Scripts\python.exe mcp_server\ads_server.py --http
```

Dùng PostgreSQL cài trên máy thay vì container: đặt `MCP_PGHOST=host.docker.internal` và
`MCP_PGPORT=5432` trong `.env`. PostgreSQL phải cho phép kết nối từ Docker (`listen_addresses` và
`pg_hba.conf`).

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests          # không cần database
.\.venv\Scripts\python.exe scripts\check_facts.py                  # ads_stats so với agg_*, kèm thời gian
# 40 câu hỏi qua app chat (cần MCP đang chạy và key mô hình; tốn token)
.\.venv\Scripts\python.exe scripts\test_chat_app.py --output data\chat_app_test\results.json
# cùng bộ câu qua LibreChat (cần tài khoản test, xem đầu file script)
.\.venv\Scripts\python.exe scripts\test_librechat.py --output data\librechat_test\results.json
```

## Lỗi thường gặp

| Lỗi | Cách xử lý |
|---|---|
| Tool báo "Bảng đang bị khóa" | Crawler đang nạp; chờ nạp xong |
| Tool báo "Chưa có bảng ad_facts" | `scripts\crawl.py --refresh-facts` (khoảng 22 phút) |
| App chat báo không nối được MCP | Container `ads-mcp` chưa chạy: `docker compose --profile chat up -d ads-mcp` |
| App chat báo model hết lượt (429) | Chọn model khác ở nút dưới ô nhập rồi gửi lại; cuộc chat giữ nguyên |
| Sửa `ads_server.py` mà LibreChat không đổi | Build lại: `docker compose --profile chat up -d --build ads-mcp` |
| LibreChat không thấy `dac-ads` | `docker compose logs ads-mcp`; kiểm tra `POSTGRES_PASSWORD` trong `.env` |
| `docker compose` không có | Dùng `docker-compose` (bản cài riêng) với cùng tham số |

## Tiến độ

- Tuần 1: phân tích nguồn, schema, [15 câu hỏi và SQL đã kiểm chứng](docs/week01/verification-results.md).
- Tuần 2: crawler v1, MCP server, LibreChat — [tiến độ](docs/week02/progress.md),
  [kết quả thử 15 câu hỏi trên LibreChat](docs/week02/librechat-test.md).
- Tuần 3: 3 tool linh hoạt trên bảng `ad_facts`, app chat Streamlit — [báo cáo](docs/week03/report.md),
  [tiến độ](docs/week03/progress.md), [thiết kế tool và số đo](docs/week03/tool-design.md),
  [kết quả thử trên LibreChat](docs/week03/librechat-test.md) và [trên app chat](docs/week03/chat-app-test.md).
- Tuần 4: phân trang, chia theo vùng, câu quá 50 giây trả kế hoạch chia nhỏ, tài khoản chỉ đọc `ads_reader` —
  [tiến độ](docs/week04/progress.md), [báo cáo demo 1](docs/week04/demo1-report.md).
- Tuần 5: tỷ lệ đúng nghĩa khi một ID thuộc nhiều nhóm, bộ câu giữ riêng (holdout), câu quá lớn trả lời từng phần —
  [báo cáo](docs/week05/report.md), [tiến độ](docs/week05/progress.md).
- Tuần 6: datakit (engine dùng chung, 3 dataset), bộ công cụ AI cho mọi phần việc, tài liệu hướng dẫn —
  [kế hoạch](docs/week06/plan.md), [tiến độ](docs/week06/progress.md), [bộ công cụ AI](docs/week06/ai-kit.md).
- Tuần 7–8: kiểm thử, đóng gói và bàn giao.

Tài liệu tuần 1: [tiến độ](docs/week01/progress.md), [LLM và MCP](docs/week01/llm-tool-calling-mcp.md),
[từ điển dữ liệu](docs/week01/bigquery-data-dictionary.md), [câu hỏi nghiệp vụ](docs/week01/business-questions.md),
[thiết kế database](docs/week01/database-design.md), [phạm vi crawl](docs/week01/crawl-scope.md).
