# Kế hoạch tuần 6: bộ công cụ chatbot dữ liệu tổng quát (`datakit`)

Viết ngày 04/12/2026. Nhánh: `feat/week06-datakit`. Tuần trước: [week05/progress.md](../week05/progress.md).

## 1. Mục tiêu

Dựng một bộ công cụ để từ **một dataset bất kỳ** ra được chatbot hỏi đáp số liệu (MCP + LibreChat) mà không phải
viết lại code hay prompt lại từ đầu. Mỗi dataset chỉ cần **một file YAML mô tả** (semantic model); engine tự sinh SQL,
tool MCP, hướng dẫn cho mô hình và khung bộ câu test.

Không lấy ads làm khuôn: ads có nhiều đặc thù riêng (một creative chạy nhiều vùng, ngày chỉ là lần đầu/lần cuối ghi
nhận, lượt hiển thị chỉ có khoảng, bảng nguồn 73 GB không partition). Từ ads chỉ giữ lại những bài học đúng với mọi
dataset: đếm trùng khi một ID thuộc nhiều nhóm, phân trang, quá giờ thì trả kế hoạch chia phần, bộ câu holdout.

Tuần 6 làm engine và chạy được với dataset đầu tiên. Tuần 7 thêm dataset thứ hai, bộ đánh giá và skills/workflow.

## 2. Nguyên tắc

- **Không đụng code ads.** `datakit/` là thư mục mới; `mcp_server/`, `crawler/`, `ads-mcp` giữ nguyên, test cũ vẫn chạy.
- **Lõi không biết gì về dataset cụ thể.** Trong `datakit/` không có tên cột, tên bảng hay giá trị của dataset nào;
  tất cả nằm trong `datasets/<tên>/`.
- **Mô hình không viết SQL.** Mô hình chỉ chọn measure/dimension/filter có trong YAML; giá trị người dùng luôn đi qua
  tham số `%s`.
- **Kiểm chứng bằng hai dataset khác hình dạng.** Một dataset chưa chứng minh được là tổng quát.
- **Tối ưu theo số đo.** Bảng phẳng, chia câu nặng... chỉ bật khi bench cho thấy cần, không làm sẵn.
- **Chi phí:** vẫn theo quy tắc chung của repo: mặc định dry-run, `maximum_bytes_billed`, chạy thật phải được duyệt.

## 3. Dataset dùng để kiểm chứng

| Thứ tự | Dataset | Cỡ (metadata 04/12) | Kiểm điều gì |
|---|---|---|---|
| 1 (tuần 6) | `bigquery-public-data.thelook_ecommerce`: `users`, `orders`, `order_items`, `products` | ~0,04 GB; 125 nghìn đơn, 181 nghìn dòng hàng | join nhiều bảng, measure tiền (sum/avg), đếm trùng khi join đơn → dòng hàng, ẩn cột cá nhân |
| 2 (tuần 7) | `bigquery-public-data.chicago_crime.crime` | 1,84 GB; 8,7 triệu dòng | một bảng phẳng nhưng đủ lớn để thử quá giờ và chia phần |
| 3 (tùy chọn) | ads | — | engine có biểu diễn được dataset nhiều đặc thù không; phần không biểu diễn được thì làm plugin riêng, không sửa lõi |

thelook là dữ liệu giả lập; metadata cho thấy bảng được cập nhật hằng ngày, nên mọi đối chiếu số làm với snapshot
Parquet đã tải về, không so trực tiếp với BigQuery ở thời điểm khác.

## 4. Kiến trúc

```text
Nguồn (connector)  →  Parquet snapshot  →  PostgreSQL (schema ds_<tên>)  →  Query compiler  →  MCP tools  →  LibreChat
                                                    ↑                              ↑
                                         datasets/<tên>/model.yaml (semantic model)
```

```text
datakit/
  spec.py          # pydantic: đọc + kiểm tra model.yaml (tên trùng, quan hệ trỏ đúng entity, cột tồn tại...)
  connectors/      # base.py (giao diện chung), bigquery.py, files.py (CSV/Parquet)
  load.py          # Parquet → PostgreSQL: tạo bảng từ spec, COPY vào bảng tạm, UPSERT theo khóa, load_log
  compiler.py      # (measures, dimensions, filters, time_grain) → SQL + params; hàm thuần, test không cần DB
  db.py            # chạy query với statement_timeout, cache, role chỉ đọc
  tools.py         # describe, query, records, values
  instructions.py  # template hướng dẫn chung + phần sinh từ YAML
  server.py        # tạo MCP server cho một dataset (biến môi trường DATASET)
  cli.py           # python -m datakit profile|snapshot|load|serve|check <tên>
datasets/
  thelook/
    model.yaml     # semantic model
    source.yaml    # nguồn: bảng BigQuery, phạm vi, cột lấy về
    questions.yaml # câu hỏi nghiệp vụ + lời gọi tool mong đợi (main, holdout)
    status.md      # đang ở bước nào (cho workflow tuần 7)
tests/
  test_datakit_spec.py, test_datakit_compiler.py, ...   # nằm trong tests/ để CI chạy luôn
```

Mỗi dataset nằm trong một schema PostgreSQL riêng (`ds_thelook`), có role chỉ đọc riêng, chung instance Postgres
và Docker Compose với ads. Thêm `pyyaml` vào `requirements.txt`.

## 5. Semantic model (`model.yaml`)

Năm khái niệm: **entity** (bảng có khóa), **relationship** (nhiều–một), **measure**, **dimension**, **metadata**.
Ví dụ rút gọn cho thelook:

```yaml
name: thelook
title: Cửa hàng thời trang online (dữ liệu giả lập)
language: vi
entities:
  users:       {table: users,       key: id}
  orders:      {table: orders,      key: order_id}
  order_items: {table: order_items, key: id}
  products:    {table: products,    key: id}
relationships:            # luôn khai báo theo hướng nhiều → một
  - {from: order_items.order_id,   to: orders}
  - {from: order_items.product_id, to: products}
  - {from: orders.user_id,         to: users}
measures:
  orders:      {entity: orders,      agg: count_distinct, column: order_id, description: số đơn hàng}
  revenue:     {entity: order_items, agg: sum, column: sale_price, filter: "status NOT IN ('Cancelled','Returned')",
                description: doanh thu (bỏ đơn hủy/hoàn), format: money}
  items:       {entity: order_items, agg: count, description: số dòng hàng}
  customers:   {entity: users,       agg: count_distinct, column: id, description: số khách hàng}
dimensions:
  category:       {entity: products,    column: category, type: category}
  brand:          {entity: products,    column: brand, type: category, searchable: true}
  order_status:   {entity: orders,      column: status, type: category}
  country:        {entity: users,       column: country, type: category}
  traffic_source: {entity: users,       column: traffic_source, type: category}
  age_group:      {entity: users,       column: age, type: bucket, bins: [0, 18, 25, 35, 45, 55, 65]}
  order_date:     {entity: orders,      column: created_at, type: time, grains: [day, week, month, quarter, year]}
hidden: [users.first_name, users.last_name, users.email, users.street_address, users.postal_code,
         users.latitude, users.longitude, users.user_geom]
default_time: {dimension: order_date}
not_available: [chi phí quảng cáo, lượt truy cập web (bảng events chưa nạp), tồn kho]
synonyms: {revenue: [doanh thu, doanh số], customers: [khách, người mua]}
```

`datakit/spec.py` kiểm tra file này khi nạp: entity/cột tồn tại, quan hệ không tạo vòng, measure `sum/avg` có cột số,
cột trong `hidden` không xuất hiện trong dimension hay `records`.

## 6. Quy tắc chống đếm trùng (tổng quát hóa bài học tuần 5)

Mỗi measure thuộc một entity. Compiler tìm đường join từ entity của measure tới entity của từng dimension/filter:

| Đường join | Ví dụ | Xử lý |
|---|---|---|
| Chỉ đi theo hướng nhiều → một | doanh thu (order_items) theo category (products) | an toàn: gộp thường; mỗi dòng nguồn thuộc đúng một nhóm nên trả `share_percent` |
| Có đoạn đi một → nhiều, measure là `count_distinct` | số đơn (orders) theo category (qua order_items) | đếm distinct vẫn đúng từng nhóm, nhưng một đơn có thể nằm ở nhiều category: **không** trả `share_percent`/`total` cộng dồn; trả `percent_of_ids` + `id_total` (tính bằng SQL) |
| Có đoạn đi một → nhiều, measure là `sum/avg/count` | tổng `num_of_item` của đơn theo category | **từ chối**, giải thích lý do và gợi ý measure ở cấp chi tiết hơn (vd. `items`) |

Quy tắc này nằm trong compiler, không viết vào prompt, và có unit test cho từng trường hợp.

## 7. MCP tools (chung cho mọi dataset)

| Tool | Làm gì |
|---|---|
| `describe` | Dataset có gì: measures, dimensions, filters, những gì không có, dữ liệu nạp lần cuối lúc nào |
| `query` | measure (1–3) × group_by (0–2) × filters × time_grain; sort, limit, phân trang (`offset`, `page`) |
| `records` | Xem các dòng cụ thể của một entity, chỉ các cột không bị ẩn, có lọc và phân trang |
| `values` | Giá trị hợp lệ của một dimension, tìm gần đúng (vd. tên brand); thay cho việc liệt kê cứng trong code |

Hành vi chung, giữ từ bài học ads nhưng viết lại không phụ thuộc dataset:

- Mọi kết quả có `note` (cách đọc số) và `page` (phân trang).
- Quá `statement_timeout` thì trả kế hoạch chia phần theo một dimension khai báo trong YAML (`split_by`), không trả lỗi trống.
- Tham số sai thì trả lỗi kèm danh sách giá trị hợp lệ.

`instructions.py` gồm phần cố định (chọn tool, phân trang, chia phần, đọc số, không bịa) và phần sinh từ YAML
(tiêu đề, phạm vi, measure/dimension kèm mô tả, `not_available`, `synonyms`, ngôn ngữ trả lời).

## 8. Lịch tuần 6 (07–11/12)

| Ngày | Việc | Xong khi |
|---|---|---|
| T2 07/12 | `spec.py` + `datasets/thelook/model.yaml` + `source.yaml`; test validator | validator nhận spec đúng, bắt được 5 kiểu spec sai |
| T3 08/12 | Connector BigQuery (dry-run → snapshot Parquet + manifest), `load.py`, `load_log`; nạp thelook | 4 bảng trong `ds_thelook`, số dòng khớp manifest |
| T4 09/12 | `compiler.py`: join theo quan hệ, quy tắc mục 6, bộ lọc, nhóm thời gian, bucket; unit test thuần | test cho cả 3 trường hợp ở mục 6; SQL sinh ra chạy đúng trên DB |
| T5 10/12 | `db.py`, `tools.py`, `instructions.py`, `server.py`; container `thelook-mcp` (profile `chat`) và đăng ký vào LibreChat | hỏi được thelook trên LibreChat (port 3080) |
| T6 11/12 | `questions.yaml` (~15 câu main + ~5 holdout, viết trước khi xem kết quả); đối chiếu số với SQL viết tay; ghi `progress.md` | báo cáo tiến độ tuần 6 |

## 9. Tuần 7 (14–18/12, dự kiến)

- **Dataset thứ hai** (chicago_crime): chỉ viết YAML, không sửa lõi. Chỗ nào buộc phải sửa lõi thì ghi lại, vì đó là
  điểm engine chưa tổng quát.
- **Bộ đánh giá chung** (`datakit/eval/`): chạy `questions.yaml` qua LibreChat hoặc gọi model trực tiếp, chấm lời gọi
  tool và con số; holdout chỉ dùng để đo, không dùng để chỉnh.
- **Skills và workflow** (`.claude/skills/`): `/dataset-onboard <tên> <nguồn>` đọc `status.md` rồi chạy bước kế tiếp
  (profile → đề xuất phạm vi → đề xuất `model.yaml` → snapshot → load → serve → eval). Dừng hỏi người dùng ở 4 chỗ:
  duyệt phạm vi, duyệt `model.yaml`, chạy query trả phí, xem kết quả test.
- **Bench**: đo chicago_crime với các câu nặng, quyết có cần bảng phẳng hay `split_by` không.

## 10. Tiêu chí xong tuần 6

- `python -m unittest discover -s tests` pass, gồm test cũ của ads và test mới của `datakit` (không cần DB, BigQuery hay API key).
- Thư mục `datakit/` không chứa tên bảng, tên cột hay giá trị riêng của thelook (kiểm bằng grep).
- Chat được với thelook trên LibreChat; các câu main có số khớp với SQL viết tay.
- Câu "số đơn theo category" trả `percent_of_ids`, không trả `share_percent`.

## 11. Ngoài phạm vi và rủi ro

- **Không làm:** câu hỏi cần so sánh hai kỳ trong một lần gọi (vd. tăng trưởng tháng này so tháng trước), tìm kiếm
  văn bản tự do, join không khai báo trong YAML, giao diện riêng ngoài LibreChat. Dataset nào cần thì thêm tool riêng
  ở `datasets/<tên>/extra_tools.py`.
- **Rủi ro:** compiler tự join dễ sai ở trường hợp nhiều đường join tới cùng một entity (vd. `order_items.user_id` và
  `orders.user_id`). Cách xử lý: YAML chỉ cho một đường giữa hai entity, có đường thứ hai thì validator báo lỗi.
- **Rủi ro:** một tuần có thể không kịp hết mục 8. Thứ tự ưu tiên: spec → load → compiler → tools; bộ câu hỏi có thể
  dời sang đầu tuần 7.
