# Thiết kế tool MCP DAC Ads (tuần 3)

Code: [mcp_server/ads_server.py](../../mcp_server/ads_server.py), bảng
[05_facts.sql](../../db/migrations/05_facts.sql), dựng bảng [crawler/facts.py](../../crawler/facts.py).
Thiết kế tuần 2 (7 tool): [week02/tool-design.md](../week02/tool-design.md).

## 1. Vì sao làm lại

7 tool tuần 2 bám đúng 15 câu Q01–Q15 và đọc các bảng đếm sẵn `agg_*`. Thử trên LibreChat ngày 12/11 cho thấy:

- Nhiều câu hỏi bình thường không trả lời được: tra theo tên nhà quảng cáo, nhà quảng cáo theo nước đăng ký,
  creative chạy ở cả 3 vùng, thống kê theo tuần, lọc kết hợp nhiều điều kiện.
- Mỗi kiểu câu hỏi mới phải thêm một tool và một bảng `agg_*`.

Yêu cầu của mentor sau báo cáo tuần 2:

1. Tool linh hoạt hơn.
2. Không dùng bảng tổng hợp `agg_*`, cũng không dùng `run_query(sql)` (mô hình vẫn có thể viết SQL sai).
3. Đọc dữ liệu chi tiết mà vẫn đủ nhanh; gợi ý partition theo ngày.

## 2. Ba tool

| Tool | Trả về | Dùng khi |
|---|---|---|
| `data_info` | Lượt crawl gần nhất, phạm vi, danh mục thước đo/chiều nhóm/bộ lọc, những gì dữ liệu không có | Hỏi dữ liệu mới đến đâu, hỏi được những gì |
| `ads_stats` | Số đếm, phân bố, xếp hạng, chuỗi theo ngày/tuần/tháng; mỗi dòng có tỷ lệ % | Mọi câu "bao nhiêu", "top", "phân bố", "tỷ lệ", "so sánh vùng" |
| `ads_lookup` | Thông tin nhà quảng cáo theo tên hoặc liệt kê theo bộ lọc (từ tuần 4, vd. trụ sở VN) (nước, xác minh, số creative mỗi vùng); danh sách creative kèm link | Câu có tên riêng, "cho xem vài nhà quảng cáo/quảng cáo" |

Chia theo **kiểu kết quả** chứ không theo câu hỏi: con số tổng hợp, hoặc danh sách bản ghi, hoặc thông tin về
dữ liệu. Câu hỏi mới gần như luôn rơi vào một trong ba kiểu này.

### `ads_stats`: thước đo × chiều nhóm × bộ lọc

Mô hình ghép 3 phần, mỗi phần chọn trong danh mục cố định:

- **measure** (đếm gì), 5 mục: `creatives`, `advertisers`, `region_records`, `records_with_bounds`,
  `avg_duration_days`.
- **group_by** (nhóm theo gì, tối đa 2 chiều), 19 mục: vùng, tập vùng, số vùng, nhà quảng cáo, nước đăng ký,
  trạng thái xác minh, định dạng, chủ đề, đơn vị tài trợ, Ad Grants, có đủ cận lượt hiển thị, nhóm lượt hiển thị,
  nhóm độ dài, ngày/tuần/tháng/năm ghi nhận đầu, ngày/tuần ghi nhận cuối.
- **filters** (lọc gì, kết hợp bằng AND), 22 mục: vùng, tập vùng, tên/mã nhà quảng cáo, nước, xác minh,
  định dạng, chủ đề, khoảng ngày ghi nhận đầu/cuối, "đang chạy từ–đến", lượt hiển thị tối thiểu, độ dài…

Ví dụ:

| Câu hỏi | Lời gọi |
|---|---|
| So sánh số creative VIDEO ở 3 vùng | `measure=creatives, group_by=[region], filters={ad_format:[VIDEO]}` |
| Nhà quảng cáo trụ sở VN chạy ở đâu | `measure=advertisers, group_by=[region], filters={advertiser_location:[VN]}` |
| Creative mới theo tuần ở Đức | `measure=creatives, group_by=[first_shown_week], filters={region:[DE]}` |
| Zalando ở Đức có bao nhiêu creative | `measure=creatives, filters={advertiser_name:"zalando", region:[DE]}` |

Khoảng 40 kiểu câu hỏi đã thử chỉ là tổ hợp của các danh mục trên. Có câu hỏi mới thì thường chỉ cần thêm một
mục vào dict trong code, không thêm tool, không thêm bảng.

### An toàn

- **Mô hình không viết SQL.** Mỗi mục danh mục ánh xạ sang biểu thức SQL viết sẵn trong code; giá trị người dùng
  (tên, ngày, mã) luôn truyền bằng tham số.
- **Kiểm tra tham số trước khi chạy.** Sai tên mục, quá 2 chiều nhóm, `limit` ngoài 1–50… thì tool trả lỗi kèm
  danh sách giá trị hợp lệ. Trong lần thử, câu N04 ("booking" khớp hơn 20 nhà quảng cáo) bị báo lỗi, mô hình đọc
  thông báo rồi tự gọi lại đúng.
- **Chỉ đọc và có giới hạn thời gian.** Kết nối đặt `default_transaction_read_only`, `statement_timeout` 50 giây,
  `lock_timeout` 5 giây.

### Đọc số đúng nghĩa

- `creatives`/`advertisers` đếm ID khác nhau. Một creative chạy nhiều vùng nên tổng toàn phạm vi nhỏ hơn tổng các
  vùng cộng lại; tool trả kèm `total` và `share_percent` để mô hình không tự cộng.
- "Đang chạy ngày X" chỉ là con số tối đa, vì nguồn chỉ có mốc ghi nhận đầu và cuối; tool ghi chú điều này.
- Khoảng ngày ngoài tháng 10 chỉ gồm creative còn chạy trong tháng 10; tool ghi chú điều này.
- Không có phép cộng lượt hiển thị (mỗi bản ghi có kỳ thống kê khác nhau). Câu "ai nhiều lượt hiển thị nhất"
  được trả lời bằng số creative đạt ít nhất N lượt.

## 3. Bảng phẳng `ad_facts`

### Chỗ chậm thật nằm ở đâu

Đo trên bảng gốc (`creative_regions` JOIN `creatives`), PostgreSQL 18 máy công ty, 45.509.962 bản ghi vùng:

| Câu hỏi | Mặc định | 8 worker song song |
|---|---|---|
| Creative mới tuần 25–31/10 (lọc `first_shown`, có index) | 0,0 s | – |
| Creative mới ngày 01–31/10 tại FR theo ngày | 0,2 s | – |
| Q06: DE theo định dạng (JOIN `creatives` 9,8 GB) | 29 s | 17,6 s |
| Creative mới tuần 25–31/10 tại DE theo định dạng (JOIN) | 21,5 s | 12,5 s |
| Đang chạy ngày 31/10 tại DE theo định dạng (JOIN) | 29,3 s | – |
| Q01: số nhà quảng cáo khác nhau, toàn phạm vi | 100 s | 73,5 s |

Lọc theo ngày đã nhanh nhờ index. Chậm là do **JOIN với `creatives`** và **đếm ID khác nhau trên toàn phạm vi**.

### Thiết kế bảng

Mỗi dòng là một bản ghi vùng trong phạm vi (creative × vùng), chép sẵn thuộc tính creative và nhà quảng cáo,
nên tool không phải JOIN. Thêm 3 cột tính sẵn:

- `region_count`, `region_set` (vd. `DE+FR`): trả lời "chạy ở cả 3 vùng", "chỉ chạy ở Đức".
- `is_primary`: TRUE ở đúng một dòng của mỗi creative. Đếm creative trên toàn phạm vi bằng `COUNT(*) WHERE
  is_primary` thay cho `COUNT(DISTINCT creative_id)`, khi bộ lọc chỉ theo thuộc tính creative.

Bảng là dữ liệu dẫn xuất: dựng lại toàn bộ từ 3 bảng gốc ngay sau `--load-snapshot`, hoặc riêng bằng
`--refresh-facts`. Trên crawl 11: 45.509.962 dòng, khoảng 22 phút, 7 GB dữ liệu, 11 GB kèm index.

### Partition theo vùng, không theo ngày

Phân bố năm/tháng ghi nhận lần đầu (`first_shown`) của các bản ghi:

| Ghi nhận lần đầu | Số bản ghi | Tỷ lệ |
|---|---|---|
| 2023 | 15.958.434 | 35% |
| 2024 | 8.312.388 | 18% |
| 2025 | 7.751.107 | 17% |
| 01–09/2026 | 10.292.360 | 23% |
| 10/2026 | 3.195.673 | 7% |

- Mọi bản ghi đều chạy trong tháng 10, nhưng 93% bắt đầu từ trước. Câu "đang chạy trong tuần/ngày X" vẫn khớp
  70–93% dữ liệu, nên partition theo ngày gần như không bỏ qua được partition nào.
- Câu "creative mới trong tuần/ngày X" đã nhanh nhờ index `first_shown`.
- Gần như mọi câu hỏi đều lọc hoặc nhóm theo vùng, nên chia partition theo vùng (DE, FR, ES): câu theo một vùng
  chỉ đọc partition của vùng đó (DE khoảng một nửa bảng, FR và ES mỗi vùng khoảng một phần tư).
- Partition theo thời gian có ích khi database chứa nhiều tháng; khi đó nên chia theo kỳ crawl.

### Đo thử partition phụ theo `first_shown` (19/11/2026)

Theo gợi ý của mentor, đã dựng thử bảng `bench_de_fs` bằng cách chép `ad_facts_de` (21.565.327 dòng). Bảng chia
partition theo `first_shown`: năm 2023–2025 mỗi năm một partition, năm 2026 mỗi tháng một partition, tổng 13
partition. Index phụ giống `ad_facts`. Bảng dựng trong 2 phút 15 giây.
[bench_subpartition.py](../../scripts/bench_subpartition.py) chạy 11 câu DE, mỗi câu 3 lần trên mỗi bảng, xen kẽ
thứ tự giữa hai bảng, rồi lấy trung vị. Câu SQL sinh bằng chính `build_stats_query` của tool. Mọi câu cho kết quả
giống hệt nhau trên hai bảng.

| Câu hỏi (DE) | `ad_facts` | Partition phụ | Số partition phải đọc |
|---|---|---|---|
| Creative theo định dạng | 4,7 s | 3,4 s | 13/13 |
| Top nhà quảng cáo theo số creative | 14,6 s | 13,4 s | 13/13 |
| Số nhà quảng cáo | 9,7 s | 8,8 s | 13/13 |
| Creative theo tháng ghi nhận lần đầu | 4,9 s | 5,3 s | 13/13 |
| Đang chạy ngày 31/10 theo định dạng | 4,7 s | 5,0 s | 13/13 |
| Q13: ghi nhận lần cuối theo ngày, tháng 10 | 4,7 s | 4,9 s | 13/13 |
| Q12: creative mới theo ngày, tháng 10 | 1,3 s | 0,1 s | 1/13 |
| Creative mới 25–31/10 theo định dạng | 0,8 s | 0,1 s | 1/13 |
| Nhà quảng cáo có creative mới trong tháng 10 | 1,9 s | 0,2 s | 1/13 |
| Top nhà quảng cáo, creative mới tháng 10 | 2,5 s | 0,9 s | 1/13 |
| Creative mới năm 2025 theo chủ đề | 1,6 s | 0,2 s | 1/13 |

- **Câu lọc hẹp theo `first_shown`** ("creative mới trong tuần/tháng/năm X") nhanh hơn 3–10 lần, vì chỉ phải đọc
  một partition. Tuy vậy các câu này vốn đã nhanh nhờ index (0,8–2,5 giây), nên mỗi câu chỉ bớt được 1–2 giây.
  Trên LibreChat, một câu trả lời mất trung vị 12 giây (tính cả thời gian mô hình).
- **Các câu còn lại không nhanh hơn.** Câu không lọc ngày, câu "đang chạy ngày X" và câu lọc `last_shown` đều
  phải đọc cả 13 partition. Chênh lệch giữa hai bảng nhỏ hơn mức dao động giữa các lần chạy: cùng một câu mất
  khoảng 4,7 giây khi đọc từ đĩa và khoảng 1,2 giây khi dữ liệu đã nằm trong bộ nhớ đệm. Các câu chậm nhất
  (đếm nhà quảng cáo, đặc biệt trên cả 3 vùng) nằm trong nhóm này.
- **Nhược điểm:**
  - Khóa chính `(region_code, creative_id)` không dùng được, vì khóa chính của bảng chia partition phải chứa
    cột partition.
  - Số bảng con tăng từ 4 lên khoảng 40.
  - Mỗi tháng nạp thêm phải tạo partition mới.

**Quyết định: không áp dụng.** Phương án này chỉ làm nhanh nhóm câu vốn đã nhanh, còn nhóm câu chậm thì không
đổi. Nên xem lại khi database chứa nhiều kỳ crawl (xem mục 6).

## 4. Kết quả đo

[check_facts.py](../../scripts/check_facts.py) chạy 43 phép so `ads_stats` với số của bảng `agg_*` tuần 2
(Q01–Q15, từng vùng và toàn phạm vi), kèm thời gian. Chạy ngày 18/11/2026: **43/43 khớp**, trung vị 5,2 giây,
chậm nhất 22,8 giây.

So với bảng gốc (cùng 8 worker song song):

| Câu hỏi | Bảng gốc | `ad_facts` |
|---|---|---|
| Q06: DE theo định dạng | 17,6 s | 5,2 s |
| Q01: số nhà quảng cáo, toàn phạm vi | 73,5 s | 16,2 s |

Theo nhóm câu hỏi:

| Nhóm | Thời gian |
|---|---|
| Một vùng, đếm creative (định dạng, chủ đề, theo ngày, lượt hiển thị) | 0,7–5,4 s |
| Một vùng, liên quan nhà quảng cáo (top, nước đăng ký, xác minh) | 1,3–16,6 s |
| Cả 3 vùng (toàn phạm vi hoặc nhóm theo vùng) | 8,6–22,8 s; riêng tổng số bản ghi vùng 1,1 s |

Đầu-cuối trên LibreChat (gồm cả thời gian mô hình): trung vị 12,1 giây/câu, chậm nhất 29 giây
([librechat-test.md](librechat-test.md)).

Thời gian dao động giữa các lần chạy (16/11 trung vị 3,9 giây, 18/11 5,2 giây): bảng 7 GB không nằm vừa trong bộ
nhớ đệm nên phần lớn lần chạy đọc lại từ đĩa.

### Câu chậm nhất: số nhà quảng cáo theo từng vùng

Đã có sẵn 8 worker song song, `work_mem = 128MB` và đếm bằng `SELECT DISTINCT` trong subquery (PostgreSQL không
chạy song song `COUNT(DISTINCT)`). Thử thêm các thiết lập trong phiên, không sửa bảng:

| Cách chạy | Lần 1 | Lần 2 |
|---|---|---|
| Hiện tại | 21,9 s | 21,0 s |
| Gộp riêng từng partition (`enable_partitionwise_aggregate`) | 21,5 s | 22,0 s |
| Ép dùng index (`enable_seqscan = off`) | 42,7 s | 42,6 s |
| Cả hai | 46,5 s | 49,2 s |

`EXPLAIN ANALYZE`: khoảng 7 giây đọc 7 GB từ đĩa, 9 giây sắp xếp 2,2 triệu cặp (vùng, nhà quảng cáo), 5 giây gộp
kết quả các worker. Không thiết lập nào cải thiện, nên giữ nguyên.

## 5. Phương án đã cân nhắc

| Phương án | Quyết định | Lý do |
|---|---|---|
| `run_query(sql)` cho mô hình tự viết SQL | Không làm | Mentor yêu cầu; SQL sai hoặc quá nặng |
| Bảng `agg_*` cho từng câu | Bỏ dần | Mỗi kiểu câu mới phải thêm bảng; giờ chỉ dùng để đối chiếu |
| Partition `ad_facts` theo ngày | Không làm | 93% bản ghi bắt đầu trước tháng 10, không bỏ qua được partition |
| Partition phụ theo `first_shown` trong từng vùng | Không làm | Đã đo trên DE (mục 3): câu "creative mới" nhanh hơn 3–10 lần nhưng vốn đã dưới 3 giây; các câu chậm không đổi |
| Mã số thay chuỗi trong `ad_facts` | Không làm | Sửa nhiều chỗ, chỉ bớt phần đọc đĩa; database lưu theo cột tự làm việc này |
| Cờ dòng đại diện cho nhà quảng cáo | Không làm | Bỏ được bước sắp xếp nhưng vẫn đọc 7 GB, ước 8–10 giây |
| Bảng nhỏ (nhà quảng cáo, vùng), khoảng 2,2 triệu dòng | Để dành | Đếm nhà quảng cáo gần như tức thì, dùng chung cho `ads_lookup`; thêm một bảng phải dựng |
| Database lưu theo cột (DuckDB, ClickHouse) | Hỏi mentor | Hợp kiểu đếm trên hàng chục triệu dòng, nhưng đổi kiến trúc |

## 6. Mở rộng về sau

- **Câu hỏi mới:** thêm một mục vào `MEASURES`, `DIMENSIONS` hoặc `Filters` trong `ads_server.py`, kèm unit test.
- **Nạp thêm tháng:** thêm partition theo kỳ crawl, dựng `ad_facts` theo từng kỳ thay vì toàn bộ.
- **Cần nhanh hơn:** bảng nhỏ cho nhà quảng cáo, chỉnh `shared_buffers` (cần tài khoản admin), hoặc database
  lưu theo cột.
