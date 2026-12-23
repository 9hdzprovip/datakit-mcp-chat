---
name: local-deploy
description: Dựng/cập nhật hệ thống chat chạy local (PostgreSQL, các MCP server, LibreChat) bằng Docker Compose rồi kiểm nó chạy đúng. Dùng sau khi sửa code MCP (ads/mcp_server/, datakit/), model.yaml, librechat.yaml; khi người dùng nói "deploy", "build lại", "khởi động lại", "LibreChat không thấy tool"; hoặc gõ /local-deploy [<service>].
---

# Deploy và kiểm hệ thống chat local

Luật: `.claude/rules/docker-local.md`. Mỗi bước có lệnh kiểm; chỉ báo "xong" khi bước 4 đạt.

## Bản đồ hệ thống

| Service (container) | Cổng máy | Image lấy gì | Sửa gì thì phải build lại |
|---|---|---|---|
| `postgres` (dac-postgres) | 5433 | postgres:17 + volume `postgres_data` | không build; đổi schema → migration tay |
| `ads-mcp` | 8000 | `ads/mcp_server/` + `common/` | `ads/mcp_server/**`, `common/**` |
| `thelook-mcp` | 8001 | `datakit/` + `datasets/` + `common/` (chép vào image) | `datakit/**`, `common/**`, `datasets/thelook/**` |
| `political-ads-mcp` | 8002 | như trên | `datakit/**`, `common/**`, `datasets/political_ads/**` |
| `sf-bikeshare-mcp` | 8003 | như trên | `datakit/**`, `common/**`, `datasets/sf_bikeshare/**` |
| `librechat` (dac-librechat) | 3080 | image có sẵn; `librechat/librechat.yaml` gắn vào | đổi yaml → chỉ restart |
| `mongodb`, `meilisearch` | — | image có sẵn | không |

Máy công ty: dữ liệu đầy đủ nằm ở PostgreSQL cài trên máy (5432); MCP trong Docker trỏ tới nó qua
`MCP_PGHOST=host.docker.internal` trong `.env`. Không in nội dung `.env`.

## 1. Xác định service bị ảnh hưởng

`git status` / `git diff --stat` → tra bảng trên. Sửa `datakit/` thì build lại MỌI service datakit.

## 2. Test trước khi build

```
.\.venv\Scripts\python.exe -m unittest discover -s tests
```
Trượt thì dừng, không deploy code hỏng.

## 3. Build và khởi động lại

```
docker compose --profile chat up -d --build <service...>
docker restart dac-librechat        # LibreChat chỉ đọc danh sách tool MCP lúc khởi động
```
Chỉ đổi `librechat.yaml`: bỏ lệnh đầu, chỉ restart LibreChat.

## 4. Kiểm (đủ cả bốn)

1. `docker ps --format "{{.Names}}\t{{.Status}}"`: mọi container `Up`, postgres `(healthy)`, không có `Restarting`.
2. Gọi thử từng MCP server đã build (không tốn token):
   `.\.venv\Scripts\python.exe -m scripts.ops.mcp_smoke --server <ads|thelook|political_ads|sf_bikeshare>` → "1/1 đạt".
   Nếu vừa sửa một tool: thêm `--call <tool> '<json>'` đúng chỗ đã sửa và so thời gian/kết quả với trước khi sửa.
3. LibreChat nhận tool: `docker logs dac-librechat --since 5m 2>&1 | grep "\[MCP\]"` có dòng
   `[MCP][<server>] Tools: ...` cho mọi server trong `librechat/librechat.yaml`.
4. Mở http://localhost:3080 trả về trang (vd. `curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:3080` = 200).

Bước nào trượt → giao agent `stack-doctor` (truyền triệu chứng + service) đọc log và chẩn đoán; sửa theo đề xuất
rồi chạy lại bước 3–4.

## 5. Báo lại

Một bảng: service đã build, kết quả 4 phép kiểm, thời gian gọi thử (trước/sau nếu có). Muốn đo chất lượng câu trả
lời thì sang skill `librechat-tune` hoặc `dataset-eval` (tốn token).

## Không làm

- `docker compose down -v`, `docker volume rm/prune`: xóa dữ liệu PostgreSQL/LibreChat (hook hỏi duyệt).
- Sửa `.env`/`librechat/.env` để "cho chạy được" mà không hỏi (hook hỏi duyệt).
