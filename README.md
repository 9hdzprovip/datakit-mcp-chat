# DAC — Phân tích dữ liệu quảng cáo bằng LLM và MCP

Ứng dụng chat trả lời câu hỏi về dữ liệu quảng cáo bằng ngôn ngữ tự nhiên. Dữ liệu lấy từ
Google Ads Transparency Center (BigQuery công khai): vùng DE/FR/ES, tháng 10/2026.

```text
BigQuery ──(crawler, quét 1 lần)──> file Parquet ──> PostgreSQL
App chat (Streamlit) hoặc LibreChat ──> mô hình AI ──(gọi tool)──> MCP DAC Ads ──(chỉ đọc)──> PostgreSQL
```

| Thư mục | Nội dung |
|---|---|
| `crawler/`, `scripts/crawl.py` | Lấy dữ liệu BigQuery, lưu Parquet, nạp PostgreSQL |
| `mcp_server/ads_server.py` | MCP server: 3 tool linh hoạt (`data_info`, `ads_stats`, `ads_lookup`), kèm hướng dẫn cho mô hình |
| `chat_app/` | App chat Streamlit: đổi model giữa chừng, lịch sử chat, dự án, trang hướng dẫn |
| `librechat/` | Cấu hình LibreChat nối với MCP server (giữ song song với app chat) |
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

Container `ads-mcp` (MCP server) và LibreChat chạy bằng Docker Compose:

```powershell
docker compose --profile chat up -d --build
```

Trên Windows, nếu build báo `additional privileges requested ... --allow=fs.read`: chạy `set COMPOSE_BAKE=false`
rồi chạy lại lệnh trên.

**App chat riêng** (cần `ads-mcp` đang chạy; key mô hình lấy từ `.env` hoặc `librechat/.env`):

```powershell
.\.venv\Scripts\python.exe -m pip install -r chat_app\requirements.txt
.\.venv\Scripts\python.exe -m streamlit run chat_app\app.py
```

Hoặc gõ `chat` trong cmd (`.\chat` trong PowerShell), hay bấm đúp `chat.cmd`: file này bật `ads-mcp` rồi chạy
app.

Mở http://localhost:8501. Chọn model ở nút dưới ô nhập (đổi được giữa chừng), lịch sử chat và dự án ở thanh
bên, cách dùng ở trang **Hướng dẫn**. Chat và dự án lưu trong `data/chats/`, `data/projects/`.

**LibreChat**: mở http://localhost:3080, tạo tài khoản (lần đầu). Tạo Agent: chọn mô hình, ví dụ DeepSeek
`deepseek-flash`, thêm MCP server `dac-ads` (3 tool), lưu rồi chat với Agent đó.
Sau khi tạo tài khoản, đặt `ALLOW_REGISTRATION=false` trong `librechat/.env` rồi chạy lại lệnh trên.

Thử: "Top 10 nhà quảng cáo ở DE?", "Phân bố định dạng quảng cáo ở FR?", "Dữ liệu nạp đến đâu rồi?".

## MCP server

3 tool, chỉ đọc (`default_transaction_read_only`, timeout 50 giây). `ads_stats` ghép thước đo × chiều nhóm ×
bộ lọc từ danh mục cố định, code tự dựng SQL có tham số, nên mô hình không tự viết SQL. Tool đọc bảng phẳng
`ad_facts` (dựng lại sau mỗi lần nạp bằng `crawler/facts.py`). Server gửi kèm hướng dẫn cho mô hình
(`INSTRUCTIONS` trong `ads_server.py`): phạm vi dữ liệu, chọn tool nào, cách đọc số, không bịa số.
Chi tiết: [docs/week03/progress.md](docs/week03/progress.md).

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
- Tuần 4–8: tối ưu tốc độ, đánh giá câu trả lời, kiểm thử và bàn giao.

Tài liệu tuần 1: [tiến độ](docs/week01/progress.md), [LLM và MCP](docs/week01/llm-tool-calling-mcp.md),
[từ điển dữ liệu](docs/week01/bigquery-data-dictionary.md), [câu hỏi nghiệp vụ](docs/week01/business-questions.md),
[thiết kế database](docs/week01/database-design.md), [phạm vi crawl](docs/week01/crawl-scope.md).
