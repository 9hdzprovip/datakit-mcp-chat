# Hướng dẫn cài đặt và chạy hệ thống chat local

Dành cho người mới clone repo, muốn chạy LibreChat + các chatbot trên máy mình (Windows, cmd hoặc PowerShell, chạy
từ thư mục gốc repo). Kết quả: http://localhost:3080 có 4 MCP server `dac-ads`, `thelook`, `political_ads`,
`sf_bikeshare`.

```text
BigQuery công khai ──(tải 1 lần)──> Parquet trên máy ──(nạp)──> PostgreSQL (Docker, cổng 5433)
LibreChat (3080) ──> mô hình AI ──(gọi tool)──> các container MCP (8000–8003, chỉ đọc) ──> PostgreSQL
```

## 1. Yêu cầu

| Cần | Ghi chú |
|---|---|
| Docker Desktop (có Compose) | Mọi service chạy trong Docker |
| Python 3.12+ | Chỉ để tải và nạp dữ liệu (`.venv`) |
| Google Cloud SDK (`gcloud`) | Tải dataset datakit từ BigQuery (miễn phí, nhưng cần đăng nhập) |
| API key mô hình | DeepSeek (khuyên dùng), hoặc OpenRouter `:free` / GitHub Models |
| Ổ trống | ~3 GB cho 3 dataset datakit + dữ liệu ads mẫu; ~40 GB nếu nạp đủ dữ liệu ads |

## 2. Cấu hình (một lần)

```powershell
git clone https://github.com/dtvn-training/2026-HN-LeDucChinh.git
cd 2026-HN-LeDucChinh
copy .env.example .env
copy librechat\.env.example librechat\.env
python -m scripts.ops.gen_librechat_secrets
```

- `.env`: đặt `PGPORT=5433` (PostgreSQL trong Docker), `PGPASSWORD` và `POSTGRES_PASSWORD` giống nhau.
- `librechat\.env`: dán các khóa do `gen_librechat_secrets.py` in ra, điền `DEEPSEEK_API_KEY` (hoặc key khác).
- Không commit hai file này (đã có trong `.gitignore`; hook của Claude Code cũng chặn).

## 3. Database và Python

```powershell
docker compose up -d                                   # PostgreSQL 17 ở 127.0.0.1:5433, tự tạo bảng ads
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**Tài khoản chỉ đọc cho MCP (nên làm):** MCP chỉ cần quyền SELECT; dùng tài khoản riêng để lỗi nào cũng không ghi
được vào database.

```powershell
docker exec -i dac-postgres psql -U ads_user -d ads_local -v reader_password=<mật khẩu> < db\migrations\06_mcp_reader.sql
```

rồi bỏ dấu `#` và điền `MCP_PGUSER=ads_reader`, `MCP_PGPASSWORD=<mật khẩu>` trong `.env`. Làm bước này TRƯỚC khi
nạp dataset datakit: lệnh `load` tự cấp quyền SELECT cho tài khoản trong `MCP_PGUSER`. Nạp rồi mới tạo tài khoản thì
chạy lại `load` để cấp quyền.

## 4. Dữ liệu

### Dữ liệu ads (`dac-ads`)

Mẫu có sẵn trong repo (2,7 MB, vài giây):

```powershell
.\.venv\Scripts\python.exe -m scripts.ads.crawl --load-snapshot samples\oct2026_de_fr_es --truncate-first
```

Mẫu gồm 37.526 creative (1/1000, chọn cố định theo `crc32(creative_id)`) với mọi bản ghi vùng của chúng: 45.497 dòng.
Số đếm nhỏ hơn dữ liệu thật khoảng 1000 lần nhưng thứ hạng gần giống (top nhà quảng cáo DE vẫn là Booking.com,
Idealo, Amazon). `crawl_log` ghi mode `sample` để không nhầm với nạp đủ. Tạo lại mẫu từ snapshot đầy đủ:
`scripts\ads\make_sample.py`.

**Dữ liệu đầy đủ** (45,5 triệu dòng, DE/FR/ES, tháng 10/2026). File Parquet 2,3 GB không nằm trong git, lấy bằng một
trong hai cách:

- **Tải về**: [Google Drive](https://drive.google.com/drive/folders/1jB2ULYdrgqpoZKqh7NjSw4pk95oXj4gC) (cần quyền xem;
  bị từ chối thì xin chủ thư mục). Đặt cả thư mục vào `data\snapshots\scope_de_fr_es_20261001_20261031\` (gồm
  `snapshot.parquet` và `manifest.json`), rồi kiểm file nguyên vẹn:

  ```powershell
  certutil -hashfile data\snapshots\scope_de_fr_es_20261001_20261031\snapshot.parquet SHA256
  # 13b3e8a46a12d82902d2cedb4254e5576626af7164ca0acdf32e73ba560d15e2
  ```

- **Tự quét BigQuery**: cần project GCP và `gcloud auth application-default login`; quét khoảng 73 GB (trong hạn mức
  miễn phí 1 TB/tháng). Sửa `BQ_PROJECT` trong `common\settings.py`.

  ```powershell
  .\.venv\Scripts\python.exe -m scripts.ads.crawl --snapshot             # dry run: xem số byte, không tốn tiền
  .\.venv\Scripts\python.exe -m scripts.ads.crawl --snapshot --execute   # quét thật, đúng 1 lần
  ```

Nạp vào PostgreSQL (chỉ đọc file, không đụng BigQuery):

```powershell
.\.venv\Scripts\python.exe -m scripts.ads.crawl --load-snapshot --limit 2000000   # thử 2 triệu dòng đầu
.\.venv\Scripts\python.exe -m scripts.ads.crawl --load-snapshot --truncate-first  # đủ 45,5 triệu dòng
```

Nạp đủ mất khoảng 1,5 giờ trên máy 16 GB RAM, database khoảng 17 GB. Sau khi nạp, crawler tự dựng bảng phẳng
`ad_facts` cho MCP tool (khoảng 22 phút); dựng lại riêng: `python -m scripts.ads.crawl --refresh-facts`. Không mở bảng lớn bằng
"View All Rows" trong pgAdmin (tải hết vào RAM); dùng "First 100 Rows".

### Dataset datakit (`thelook`, `political_ads`, `sf_bikeshare`)

Snapshot không nằm trong git; tải từ BigQuery bằng `tabledata.list` (0 byte tính tiền, không chạy query):

```powershell
gcloud auth application-default login
.\.venv\Scripts\python.exe -m datakit estimate thelook          # kiểm: "Tổng byte tính tiền ... 0.000 GB"
.\.venv\Scripts\python.exe -m datakit snapshot thelook
.\.venv\Scripts\python.exe -m datakit load thelook
```

Lặp lại với `political_ads` và `sf_bikeshare`. Dùng project GCP của mình thì đặt `DATAKIT_BQ_PROJECT=<project>` trong
`.env`.

| Dataset | Dòng | Tải (snapshot) | Nạp |
|---|---|---|---|
| `thelook` | 3,35 triệu | ~1–2 phút | ~2 phút |
| `political_ads` | 2 triệu | ~30 phút (bảng quảng cáo rộng) | ~5 phút |
| `sf_bikeshare` | 1,95 triệu | ~5 phút | ~2 phút |

Snapshot chưa in tiến độ; cứ để chạy. Nguồn thelook và political_ads đổi hằng ngày, nên số của bạn có thể khác số
trong tài liệu một chút. Kiểm sau khi nạp (vd. `sf_bikeshare`):

```powershell
.\.venv\Scripts\python.exe -m datakit sql sf_bikeshare "SELECT status, rows, orphans FROM load_log"
.\.venv\Scripts\python.exe -m datakit reconcile sf_bikeshare     # mọi dòng KHỚP
```

## 5. Bật hệ thống chat

```powershell
docker compose --profile chat up -d --build
```

Windows báo `additional privileges requested ... --allow=fs.read` khi build: chạy `set COMPOSE_BAKE=false` rồi chạy lại.

Kiểm đủ bốn điều:

```powershell
docker ps --format "{{.Names}}\t{{.Status}}"                             # mọi container Up, postgres (healthy)
.\.venv\Scripts\python.exe -m scripts.ops.mcp_smoke --server sf_bikeshare    # "1/1 đạt"; thử cả ads, thelook, political_ads
docker logs dac-librechat --since 5m 2>&1 | findstr "[MCP]"              # có dòng "Tools: ..." cho cả 4 server
curl -s -o NUL -w "%{http_code}" http://127.0.0.1:3080                   # 200
```

Mở http://localhost:3080, đăng ký tài khoản, rồi đặt `ALLOW_REGISTRATION=false` trong `librechat\.env` và chạy lại
lệnh `up` ở trên để người khác không tự đăng ký. Cách tạo agent và hỏi: [hướng dẫn dùng chatbot](chatbot.md).

## 6. Cập nhật sau khi sửa

| Đã sửa | Chạy |
|---|---|
| `datakit/` | `docker compose --profile chat up -d --build thelook-mcp political-ads-mcp sf-bikeshare-mcp` rồi `docker restart dac-librechat` |
| `datasets/<tên>/model.yaml` | build lại đúng service đó (vd. `sf-bikeshare-mcp`) rồi `docker restart dac-librechat` |
| `ads/mcp_server/` | build lại `ads-mcp` rồi restart LibreChat |
| `common/` | build lại cả 4 service MCP rồi restart LibreChat |
| `librechat/librechat.yaml` | chỉ `docker restart dac-librechat` |
| Thêm cột trong `model.yaml` | `python -m datakit snapshot <tên>` rồi `load <tên> --replace` |

Image MCP chép code và `datasets/` lúc build: sửa mà không `--build` thì container vẫn chạy bản cũ. LibreChat chỉ đọc
danh sách tool lúc khởi động.

Với Claude Code: `/local-deploy [<service>]` làm và kiểm đủ các bước trên.

## 7. Máy có PostgreSQL cài sẵn (không dùng container postgres)

Đặt `PGPORT=5432` trong `.env` (cho Python), và `MCP_PGHOST=host.docker.internal`, `MCP_PGPORT=5432` (cho container
MCP). PostgreSQL phải nhận kết nối từ Docker (`listen_addresses`, `pg_hba.conf`). Tài khoản `ads_reader` tạo bằng
`psql -U postgres -h 127.0.0.1 -p 5432 -d ads_local -v reader_password=<mật khẩu> -f db\migrations\06_mcp_reader.sql`.

## 8. Lỗi thường gặp

| Lỗi | Cách xử lý |
|---|---|
| `Thiếu biến môi trường: PGPASSWORD ...` | Chưa có `.env` hoặc thiếu mật khẩu (mục 2) |
| `connection refused` cổng 5433 | `docker compose up -d`; kiểm `PGPORT` trong `.env` |
| `DefaultCredentialsError` khi snapshot | `gcloud auth application-default login` |
| Container MCP `Restarting` | `docker logs dac-<tên>-mcp`; thường do sai mật khẩu `MCP_PGPASSWORD` |
| Tool báo không có bảng / `relation ... does not exist` | Dataset chưa nạp (mục 4) |
| Tool ads báo "Chưa có bảng ad_facts" | `python -m scripts.ads.crawl --refresh-facts` (mẫu: vài giây; đủ: ~22 phút) |
| Tool ads báo "Bảng đang bị khóa" | Crawler đang nạp; chờ nạp xong |
| Tool báo `permission denied for schema ds_<tên>` | Nạp trước khi tạo `ads_reader`: chạy lại `python -m datakit load <tên>` |
| LibreChat không thấy một server | `docker restart dac-librechat`; xem log `[MCP]`; với Claude Code: agent `stack-doctor` |
| Câu trả lời báo lỗi xác thực mô hình | Thiếu/sai API key trong `librechat\.env`, rồi chạy lại lệnh `up` |
| `docker compose` không có | Dùng `docker-compose` với cùng tham số |

Không chạy `docker compose down -v` hay `docker volume rm`: xóa toàn bộ dữ liệu PostgreSQL và tài khoản LibreChat.
