# Kiến trúc code

Trang này dành cho người sửa code: phần nào nằm đâu, muốn đổi một thứ thì mở file nào, và đường dẫn cũ đã chuyển đi
đâu sau đợt sắp xếp lại tháng 12/2026 (issue #48).

## Các phần

```text
scripts/  ──>  ads/      ──┐
          ──>  datakit/  ──┴──>  common/
```

| Phần | Việc |
|---|---|
| `ads/crawler/` | BigQuery → Parquet → PostgreSQL → bảng phẳng `ad_facts` |
| `ads/mcp_server/` | MCP server quảng cáo, 4 tool đọc `ad_facts` |
| `datakit/` | Engine dùng chung; dataset nào cũng chỉ mô tả bằng `datasets/<tên>/` |
| `common/` | Phần cả hai cùng dùng |
| `scripts/` | Lệnh chạy tay, chia theo việc |

Hai luật, có test giữ (`tests/test_repo/test_dependencies.py`):

- `ads` và `datakit` không import nhau; thứ cả hai cần thì đưa vào `common`. `common` không import ngược lại.
- Chạy mọi lệnh từ thư mục gốc bằng `python -m ...`; không tự sửa `sys.path`.

## Muốn sửa gì thì mở đâu

| Muốn | Mở |
|---|---|
| Đổi kết nối PostgreSQL, project trả tiền BigQuery | `.env`, `common/settings.py` |
| Đổi timeout, cache, cách nhớ câu quá giờ | `common/readonly_db.py`; con số riêng ở `ads/mcp_server/db.py`, `datakit/db.py` |
| Đổi tên file, hạn link, giới hạn dòng của CSV | `common/csv_export.py` |
| Đổi host được phép gọi MCP | `common/mcp_http.py`, `MCP_ALLOWED_HOSTS` trong `compose.yaml` |
| Thêm thước đo, chiều, bộ lọc cho chatbot quảng cáo | `ads/mcp_server/catalog.py` |
| Đổi SQL của chatbot quảng cáo | `ads/mcp_server/queries.py` |
| Đổi phạm vi crawl | `sql/source_scope.sql`, `sql/snapshot_scope.sql`, `ads/crawler/transform.py` |
| Thêm thước đo, chiều cho một dataset datakit | `datasets/<tên>/model.yaml` (không sửa code) |
| Đổi cách datakit sinh SQL | `datakit/compiler/` (bảng dưới) |
| Đổi tool của datakit | `datakit/tools.py` |

`datakit/compiler/`, theo thứ tự chạy:

| File | Việc |
|---|---|
| `request.py` | Đọc yêu cầu: measure, chiều, bộ lọc |
| `joins.py` | Cần nối bảng nào, có nhân dòng không |
| `dimensions.py` | SQL của chiều và bộ lọc |
| `measures.py` | SQL của measure, công thức |
| `stats.py` | Ghép thành câu cuối: gộp, tỷ lệ, sắp xếp, phân trang |
| `notes.py` | Ghi chú cho mô hình đọc kết quả đúng nghĩa |

## Test

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests                          # tất cả
.\.venv\Scripts\python.exe -m unittest discover -s tests/test_datakit -t .        # chỉ một phần
```

Sửa `common/` thì phải build lại cả 4 service MCP.

## Đường dẫn cũ → mới

Tài liệu tuần 1–7 giữ đường dẫn cũ vì là ghi chép tại thời điểm viết.

| Cũ | Mới |
|---|---|
| `crawler/` | `ads/crawler/` |
| `crawler/settings.py`, phần kết nối của `datakit/settings.py` | `common/settings.py` |
| `mcp_server/ads_server.py` | `ads/mcp_server/server.py` (chạy `python -m ads.mcp_server`) |
| `mcp_server/ads/` | `ads/mcp_server/` |
| `datakit/compiler.py` | `datakit/compiler/` |
| `datakit/export.py` | `common/csv_export.py` |
| `scripts/crawl.py`, `reconcile.py`, `check_facts.py`, `check_aggregates.py`, `make_sample.py` | `scripts/ads/` |
| `scripts/ads_sql.py` | `scripts/ads/sql.py` |
| `scripts/test_librechat.py`, `ads_eval_independent.json` | `scripts/ads/eval_chatbot.py`, `eval_cases.py`, `eval_independent.json` |
| `scripts/profile_source.py`, `estimate_scope.py`, `validate_business_queries.py`, `verify_source.py` | `scripts/source_check/` |
| `scripts/bench_split.py` | `scripts/bench/split.py` |
| `scripts/explore_schema.py`, `scripts/bench_subpartition.py` | đã xóa: thay bằng `profile_source.py`; thử nghiệm bị loại (`docs/week03/tool-design.md`) |
| `scripts/mcp_smoke.py`, `mcp_client.py`, `gen_librechat_secrets.py`, `discovery_count.py` | `scripts/ops/` |
| `tests/test_ads_server.py` | `tests/test_ads/` |
| `tests/test_datakit_*.py` | `tests/test_datakit/` |
