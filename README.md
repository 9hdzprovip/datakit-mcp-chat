# DAC — Hỏi đáp số liệu bằng LLM và MCP

Chatbot trả lời câu hỏi về số liệu bằng ngôn ngữ tự nhiên (tiếng Việt hoặc tiếng Anh), chạy trên LibreChat. Mô hình
AI không viết SQL: nó chỉ chọn thước đo, cách nhóm, bộ lọc có sẵn; MCP server tự dựng câu truy vấn chỉ đọc trên
PostgreSQL local. Mọi con số trong câu trả lời lấy từ kết quả tool.

- **Chatbot quảng cáo** (`dac-ads`): Google Ads Transparency Center (BigQuery công khai), vùng DE/FR/ES, tháng
  10/2026, 45,5 triệu dòng.
- **datakit**: một engine dùng chung cho mọi dataset BigQuery, mỗi dataset chỉ mô tả bằng một file YAML. Đã có 3
  chatbot: cửa hàng thời trang `thelook`, quảng cáo chính trị `political_ads`, xe đạp công cộng `sf_bikeshare`.

```text
BigQuery ──(tải 1 lần)──> file Parquet ──> PostgreSQL
LibreChat ──> mô hình AI ──(gọi tool)──> MCP server (dac-ads, thelook, political_ads, sf_bikeshare; chỉ đọc) ──> PostgreSQL
```

## Chạy nhanh (dữ liệu mẫu, không cần BigQuery)

Cần: Windows, [Docker Desktop](https://www.docker.com/products/docker-desktop/), Python 3.12+, và API key của một mô
hình có tool calling (DeepSeek khuyên dùng; OpenRouter `:free` hoặc GitHub Models cũng được). Chạy trong cmd hoặc
PowerShell:

```powershell
# 1. Lấy code và tạo file cấu hình
git clone https://github.com/dtvn-training/2026-HN-LeDucChinh.git
cd 2026-HN-LeDucChinh
copy .env.example .env                       # sửa: PGPORT=5433, PGPASSWORD và POSTGRES_PASSWORD (đặt giống nhau)
copy librechat\.env.example librechat\.env
python -m scripts.ops.gen_librechat_secrets      # dán các dòng in ra vào librechat\.env, rồi điền DEEPSEEK_API_KEY

# 2. Database và Python
docker compose up -d                         # PostgreSQL ở 127.0.0.1:5433
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. Nạp dữ liệu quảng cáo mẫu (có sẵn trong repo, vài giây)
.\.venv\Scripts\python.exe -m scripts.ads.crawl --load-snapshot samples\oct2026_de_fr_es --truncate-first

# 4. Bật MCP server và LibreChat
docker compose --profile chat up -d --build
```

Mở http://localhost:3080 → đăng ký tài khoản → thanh bên phải **Agents** → **Create New Agent** → chọn mô hình
DeepSeek `deepseek-flash` → **Add Tools / MCP Servers** chọn `dac-ads` → **Save** → chọn agent đó rồi hỏi:
"Top 10 nhà quảng cáo ở DE?", "Phân bố định dạng quảng cáo ở FR?".

- Dữ liệu mẫu bằng khoảng 1/1000 dữ liệu thật: số đếm nhỏ hơn nhưng thứ hạng gần giống.
- 3 chatbot datakit cần tải thêm dataset từ BigQuery (miễn phí, cần tài khoản Google Cloud): xem
  [hướng dẫn cài đặt](docs/guides/install.md), mục 4. Chưa tải thì 3 server đó vẫn hiện trong LibreChat nhưng tool
  báo chưa có bảng.
- Build báo `additional privileges requested ... --allow=fs.read`: chạy `set COMPOSE_BAKE=false` rồi chạy lại bước 4.
- Đăng ký xong, đặt `ALLOW_REGISTRATION=false` trong `librechat\.env` rồi chạy lại bước 4 để người khác không tự
  đăng ký.

## Tài liệu

| Muốn | Đọc |
|---|---|
| Cài đủ (cả 3 dataset datakit, dữ liệu ads đầy đủ), kiểm, cập nhật, lỗi thường gặp | [docs/guides/install.md](docs/guides/install.md) |
| Dùng chatbot: tạo agent, cách hỏi, đọc câu trả lời | [docs/guides/chatbot.md](docs/guides/chatbot.md) |
| Chatbot trả lời được gì, chưa được gì và vì sao | [docs/week07/scenarios.md](docs/week07/scenarios.md) |
| Thêm dataset mới bằng bộ công cụ AI (Claude Code `/dataset-onboard`) | [docs/guides/onboard-dataset.md](docs/guides/onboard-dataset.md) |
| Từng dataset datakit: có gì, không có gì | [thelook](datasets/thelook/README.md), [political_ads](datasets/political_ads/README.md), [sf_bikeshare](datasets/sf_bikeshare/README.md) |
| Kiến trúc: sơ đồ hệ thống, vì sao thiết kế như vậy, code nằm đâu, sửa gì ở đâu | [docs/guides/architecture.md](docs/guides/architecture.md) |
| Bộ công cụ AI (skills, agents, rules, hook) | [docs/week06/ai-kit.md](docs/week06/ai-kit.md) |

## Cấu trúc repo

| Thư mục | Nội dung |
|---|---|
| `ads/crawler/` | Lấy dữ liệu quảng cáo từ BigQuery, lưu Parquet, nạp PostgreSQL, dựng bảng phẳng `ad_facts` |
| `ads/mcp_server/` | MCP server quảng cáo: 4 tool `data_info`, `ads_stats`, `ads_export` (xuất CSV, link tải), `ads_lookup`, kèm hướng dẫn cho mô hình |
| `datakit/` | Engine dùng chung: khảo sát nguồn, tải, nạp, compiler SQL, 5 tool MCP (`describe`, `query`, `export`, `records`, `values`), đối chiếu, chấm điểm |
| `common/` | Phần ads và datakit cùng dùng: cấu hình, chạy SQL chỉ đọc, xuất CSV, HTTP, client LibreChat |
| `datasets/<tên>/` | Mô tả từng dataset (`model.yaml`, `source.yaml`), trạng thái, bộ câu hỏi đánh giá |
| `librechat/` | Cấu hình LibreChat, nối với 4 MCP server |
| `samples/` | Dữ liệu quảng cáo mẫu (2,7 MB) |
| `db/`, `sql/` | Schema, migration; SQL lấy phạm vi dữ liệu từ nguồn |
| `scripts/` | Lệnh chạy tay, gọi bằng `python -m scripts.<nhóm>.<tên>`: `ads/` (crawl, đối chiếu, chấm chatbot), `source_check/` (kiểm nguồn), `bench/` (đo tốc độ), `ops/` (gọi thử MCP, tạo khóa) |
| `tests/` | Unit test chia theo `ads`, `datakit`, `common`, `repo`; không cần database, BigQuery hay API key |
| `.claude/` | Bộ công cụ AI cho Claude Code |
| `docs/` | Hướng dẫn (`guides/`) và tài liệu từng tuần |

## Kết quả chính

- **Chatbot quảng cáo**: 40/40 câu trên LibreChat gọi đúng tool và tham số, mọi lời gọi khớp database; số của tool
  khớp bảng đếm độc lập 43/43 lần; kết quả dài được chia trang, câu quá nặng được chia từng phần
  ([tuần 5](docs/week05/report.md)).
- **datakit**: chấm mỗi câu 3 lần (deepseek-flash, 11/12/2026,
  [chi tiết](docs/week06/progress.md#eval-chạy-3-lần-mỗi-câu-đo-độ-ổn-định-1112)):

| Dataset | Dữ liệu | Dòng | Bộ chính | Bộ giữ riêng |
|---|---|---|---|---|
| [thelook](datasets/thelook/README.md) | Cửa hàng thời trang online (giả lập) | 3,35 triệu | 43/45 | 18/18 |
| [political_ads](datasets/political_ads/README.md) | Quảng cáo chính trị trên Google | 2 triệu | 50/51 | 17/18 |
| [sf_bikeshare](datasets/sf_bikeshare/README.md) | Xe đạp công cộng San Francisco 2013–2018 | 1,95 triệu | 48/48 | 17/18 |

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests                 # không cần database
.\.venv\Scripts\python.exe -m scripts.ops.mcp_smoke --server ads              # gọi thử MCP đang chạy, không tốn token
.\.venv\Scripts\python.exe -m datakit reconcile sf_bikeshare              # số của tool so với SQL viết tay
.\.venv\Scripts\python.exe -m datakit eval sf_bikeshare                   # chấm chatbot qua LibreChat (tốn token)
.\.venv\Scripts\python.exe -m scripts.ads.eval_chatbot --output data\librechat_test\results.json   # chatbot quảng cáo (tốn token)
```

`scripts.ads.eval_chatbot` và `datakit eval` cần một tài khoản LibreChat để test: đặt `LIBRECHAT_TEST_EMAIL`,
`LIBRECHAT_TEST_PASSWORD` trong biến môi trường (`datakit eval` đọc được cả từ file `librechat\.env.test`).

## Tiến độ

- Tuần 1: phân tích nguồn, schema, [15 câu hỏi và SQL đã kiểm chứng](docs/week01/verification-results.md).
- Tuần 2: crawler v1, MCP server, LibreChat — [tiến độ](docs/week02/progress.md),
  [kết quả thử 15 câu hỏi trên LibreChat](docs/week02/librechat-test.md).
- Tuần 3: 3 tool linh hoạt trên bảng `ad_facts` — [báo cáo](docs/week03/report.md),
  [tiến độ](docs/week03/progress.md), [thiết kế tool và số đo](docs/week03/tool-design.md).
- Tuần 4: phân trang, chia theo vùng, câu quá 50 giây trả kế hoạch chia nhỏ, tài khoản chỉ đọc `ads_reader` —
  [tiến độ](docs/week04/progress.md), [báo cáo demo 1](docs/week04/demo1-report.md).
- Tuần 5: tỷ lệ đúng nghĩa khi một ID thuộc nhiều nhóm, bộ câu giữ riêng (holdout), câu quá lớn trả lời từng phần —
  [báo cáo](docs/week05/report.md), [tiến độ](docs/week05/progress.md).
- Tuần 6–7: datakit (engine dùng chung, 3 dataset), bộ công cụ AI, tài liệu hướng dẫn, chấm 3 lần mỗi câu,
  kịch bản sử dụng — [kế hoạch](docs/week06/plan.md), [tiến độ](docs/week06/progress.md),
  [kịch bản](docs/week07/scenarios.md).

Tài liệu tuần 1: [tiến độ](docs/week01/progress.md), [LLM và MCP](docs/week01/llm-tool-calling-mcp.md),
[từ điển dữ liệu](docs/week01/bigquery-data-dictionary.md), [câu hỏi nghiệp vụ](docs/week01/business-questions.md),
[thiết kế database](docs/week01/database-design.md), [phạm vi crawl](docs/week01/crawl-scope.md).
