# Kiến trúc

Trang này dành cho người sửa hoặc review dự án. Nửa đầu là thiết kế hệ thống: gồm những phần nào, một câu hỏi đi qua
đâu, vì sao chọn cách này. Nửa sau là code: phần nào nằm đâu, muốn đổi một thứ thì mở file nào.

## Hệ thống

```mermaid
flowchart LR
    subgraph prep["Chuẩn bị dữ liệu (chạy tay, một lần mỗi lần cập nhật)"]
        BQ[("BigQuery<br/>công khai")] --> PQ["File Parquet<br/>trên máy"] --> PG[("PostgreSQL<br/>local")]
    end
    U(["Người dùng"]) <--> LC
    subgraph chat["Trả lời câu hỏi (Docker Compose)"]
        LC["LibreChat<br/>:3080"] <--> MCP["4 MCP server<br/>:8000 đến :8003"]
    end
    LC <--> LLM["Mô hình AI<br/>(API ngoài)"]
    MCP -- "SQL chỉ đọc" --> PG
```

- Hai nửa chỉ gặp nhau ở PostgreSQL. Lúc trả lời câu hỏi, không có gì gọi tới BigQuery nên không phát sinh phí quét.
- `dac-ads` (:8000) dùng code riêng trong `ads/`. `thelook`, `political_ads`, `sf_bikeshare` (:8001 đến :8003) chạy cùng
  một code `datakit/`, khác nhau ở file mô tả trong `datasets/`.
- Mô hình AI nằm ngoài máy: câu hỏi và kết quả tool được gửi tới nhà cung cấp mô hình. Mật khẩu database thì không.

## Một câu hỏi đi qua đâu

```mermaid
sequenceDiagram
    actor U as Người dùng
    participant L as LibreChat
    participant A as Mô hình AI
    participant M as MCP server
    participant P as PostgreSQL
    U->>L: "Đức có bao nhiêu quảng cáo mỗi định dạng?"
    L->>A: câu hỏi + mô tả tool
    A->>L: gọi ads_stats(creatives, theo ad_format, vùng DE)
    L->>M: chuyển lời gọi tool
    M->>M: kiểm tham số, dựng SQL
    M->>P: SELECT có tham số
    P->>M: các dòng kết quả
    M->>L: số liệu + ghi chú cách đọc
    L->>A: kết quả tool
    A->>L: câu trả lời
    L->>U: hiển thị
```

Mô hình chỉ chọn **đếm gì, nhóm theo gì, lọc gì** trong danh sách có sẵn. Phần dễ sai (đếm ID khác nhau, một quảng cáo
chạy nhiều vùng, tỷ lệ %) do MCP server lo, và server gửi kèm ghi chú để mô hình không hiểu nhầm con số.

Khi câu hỏi quá nặng, server tự ngắt (ads 50 giây, datakit 45 giây) và trả về cách chia nhỏ hoặc thu hẹp câu hỏi, thay
vì để người dùng chờ rồi nhận lỗi.

## Vì sao thiết kế như vậy

| Quyết định | Lý do | Cái giá |
|---|---|---|
| Mô hình không viết SQL, chỉ chọn từ danh sách | SQL do mô hình viết có thể sai mà vẫn ra số, hoặc quá nặng; danh sách có sẵn thì kiểm và test được | Câu hỏi ngoài danh sách không trả lời được, phải thêm vào danh mục |
| Tải dữ liệu về PostgreSQL thay vì hỏi thẳng BigQuery | Bảng nguồn không phân vùng, mỗi lần quét khoảng 73 GB dù chỉ lọc ít | Dữ liệu là ảnh chụp tại lúc tải, muốn mới phải tải lại |
| Bảng phẳng `ad_facts` cho ads | Chỗ chậm là nối với bảng `creatives` 9,8 GB: đếm quảng cáo ở Đức theo định dạng mất 17,6 giây trên bảng gốc, 4,7 giây trên bảng phẳng | Thêm 11 GB, dựng lại khoảng 22 phút sau mỗi lần nạp |
| Chia `ad_facts` theo vùng, không theo ngày | Câu hỏi thường lọc hoặc nhóm theo vùng; 93% bản ghi bắt đầu trước tháng 10 nên chia theo ngày không bớt được phần phải đọc | Câu hỏi cả 3 vùng vẫn phải đọc hết |
| datakit: một engine, mỗi dataset một file mô tả | Thêm dataset không phải viết lại tool, chỉ mô tả bảng, quan hệ và số đo | Phải viết `model.yaml` và đối chiếu số trước khi dùng |
| Giữ `ads` riêng, không chuyển sang datakit | ads có 45,5 triệu dòng, cần SQL chỉnh riêng (đếm qua `is_primary`, tách theo vùng) | Hai cách dựng SQL phải bảo trì; phần chung đã gom vào `common/` |
| Tài khoản database chỉ đọc | Nếu code có lỗ hổng thì PostgreSQL vẫn từ chối ghi, không chỉ dựa vào lời dặn mô hình | Phải tạo tài khoản `ads_reader` một lần khi cài |

Số đo và các phương án đã loại: [thiết kế tool tuần 3](../week03/tool-design.md),
[kế hoạch datakit](../week06/plan.md).

## Code: các phần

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
| Đổi cách ghi dữ liệu vào PostgreSQL (COPY) | `common/pg_copy.py` |
| Đổi host được phép gọi MCP | `common/mcp_http.py`, `MCP_ALLOWED_HOSTS` trong `compose.yaml` |
| Thêm thước đo, chiều, bộ lọc cho chatbot quảng cáo | `ads/mcp_server/catalog.py` |
| Đổi SQL của chatbot quảng cáo | `ads/mcp_server/queries.py`, bắt đầu từ `build_stats_query` |
| Đổi phạm vi crawl | `sql/source_scope.sql`, `sql/snapshot_scope.sql`, `ads/crawler/transform.py` |
| Thêm thước đo, chiều cho một dataset datakit | `datasets/<tên>/model.yaml` (không sửa code) |
| Đổi cách datakit sinh SQL | `datakit/compiler/` (bảng dưới) |
| Đổi tool của datakit | `datakit/tools/`: `stats.py` (`query`, `export`), `records.py`, `values.py`, `describe.py`; tên tham số và mô tả cho mô hình ở `__init__.py` |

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

Đổi trong đợt sắp xếp lại tháng 12/2026 (issue #48 và #50). Tài liệu tuần 1–7 giữ đường dẫn cũ vì là ghi chép tại thời
điểm viết.

| Cũ | Mới |
|---|---|
| `crawler/` | `ads/crawler/` |
| `crawler/settings.py`, phần kết nối của `datakit/settings.py` | `common/settings.py` |
| `mcp_server/ads_server.py` | `ads/mcp_server/server.py` (chạy `python -m ads.mcp_server`) |
| `mcp_server/ads/` | `ads/mcp_server/` |
| `datakit/compiler.py` | `datakit/compiler/` |
| `datakit/tools.py` | `datakit/tools/` (issue #50) |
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
