# Tiến độ tuần 6

Cập nhật ngày 04/12/2026. Kế hoạch: [plan.md](plan.md). Tuần trước: [week05/progress.md](../week05/progress.md).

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

## Việc tiếp theo

Ngày 3: `datakit/compiler.py` — sinh SQL từ (measures, dimensions, filters, time grain): tự join theo quan hệ, chống
đếm trùng khi join sang phía "nhiều" (xem plan mục 6).
