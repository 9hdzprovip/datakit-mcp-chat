# Viết model.yaml và source.yaml cho datakit

Tham chiếu đầy đủ của định dạng: `datakit/spec.py` (pydantic + kiểm tra chéo). Mẫu thật: `datasets/thelook/`.

## source.yaml

```yaml
connector: bigquery
dataset: <project>.<dataset>
max_bytes_billed: 1000000000      # giới hạn mỗi query (chỉ dùng khi bảng có where)
null_strings: ["null"]            # chỉ khi profile báo "chuỗi thay cho trống"
tables:
  <entity>: {table: <bảng nguồn>}                     # tải miễn phí bằng tabledata.list
  <entity2>: {table: <bảng>, rename: {local: nguồn}, where: [{column: c, op: gte, value: "2024-01-01"}]}
```
`where` biến bảng thành query TÍNH TIỀN (và bảng không partition thì quét trọn bảng). Chỉ dùng khi bảng quá lớn
để nạp hết; khi đó hỏi người dùng trước.

## model.yaml

```yaml
name: <tên thư mục>
title: <tên hiển thị>
description: >                     # dataset là gì, mốc thời gian, đặc điểm dữ liệu chatbot cần biết
language: vi
entities:
  <entity>:
    description: <danh từ số ít, vd. "đơn hàng">   # dùng trong ghi chú "một <đơn hàng> có thể thuộc nhiều nhóm"
    key: <khóa chính, duy nhất, không null>       # hoặc nhiều cột: [<cột 1>, <cột 2>] (xem khóa ứng viên
                                                  # trong profile); entity khóa nhiều cột không làm cha được
    columns: {<cột>: int|float|numeric|text|bool|date|timestamp}
    hidden: [<khóa ngoại, cột kỹ thuật>]            # nạp để join nhưng không trả cho mô hình
relationships:                      # luôn nhiều → một; mỗi cặp entity chỉ MỘT đường
  - {from: <entity con>.<khóa ngoại>, to: <entity cha>}
measures:
  <tên>: {entity, agg: count|count_distinct|sum|avg|min|max|percentile|derived, column, where, description, format, scope, p}
                                    # scope: {<chiều category/boolean>: <giá trị>} khi MỌI dòng của measure đã thuộc
                                    # giá trị đó (vd. measure một tiền tệ chỉ có ở một nước). Người dùng nói "ở <nước>"
                                    # thì mô hình hay lọc thêm; có scope, compiler bỏ bộ lọc trùng (nhanh, không đổi
                                    # nghĩa). `reconcile` tự kiểm có lọc = không lọc; không dùng cho derived.
dimensions:
  <tên>: {entity, column, type: category|boolean|bucket|time, description, bins, grains, week_start, searchable}
                                    # week_start: sunday khi cột tuần bắt đầu Chủ nhật (mặc định thứ Hai);
                                    # kiểm bằng extract(dow) sau khi nạp
                                    # grains: day|week|month|quarter|year (cắt mốc) và hour_of_day|day_of_week
                                    # (giờ 0–23, thứ 1–7; nhóm '<chiều>:day_of_week', lọc value [6, 7])
default_time: <dimension time>
split_by: <dimension category ít giá trị>    # tùy chọn: chia câu quá nặng theo chiều này
not_available: [<thứ người dùng hay hỏi mà dữ liệu không có>]
synonyms: {<measure/dimension>: [<từ người dùng hay dùng>]}
```

## Quy tắc chọn

**Entity và cột**
- Mỗi bảng nạp là một entity; khóa = cột duy nhất (profile: "Khóa ứng viên").
- Chỉ liệt kê cột cần cho measure/dimension/join. Cột profile đánh dấu "thông tin cá nhân" → KHÔNG liệt kê
  (tên, email, điện thoại, địa chỉ, mã bưu chính, IP, tọa độ, ngày sinh), trừ khi người dùng đồng ý.
- Cột lặp lại thông tin của bảng khác (vd. `product_name` trong bảng tồn kho) → không nạp, join sang bảng gốc.
- Kiểu DATETIME/GEOGRAPHY/mảng: chưa hỗ trợ; báo người dùng nếu cột đó quan trọng.

**Quan hệ**
- Lấy từ "Quan hệ ứng viên" của profile, kiểm lại nghĩa. Mỗi "Vòng" phải bỏ một quan hệ: thường bỏ lối tắt (vd.
  `order_items.user_id` khi đã có `order_items → orders → users`), giữ đường đi qua bảng có thêm thông tin
  (vd. đi qua bảng tồn kho để có giá vốn thật). Cột của quan hệ bị bỏ: không nạp, hoặc nạp `hidden` để kiểm
  hai đường cho cùng kết quả rồi ghi lại.

**Measure**
- Mỗi entity chính có một measure `count` (số <entity>). Cột số có nghĩa cộng được → `sum`; giá, tuổi → `avg`.
- Điều kiện nghiệp vụ (bỏ đơn hủy...) đặt ở `where` của measure, KHÔNG ở source (để vẫn đếm được đơn hủy).
  Định nghĩa này là quyết định của người dùng → hỏi ở bước 2.
- Cột của bảng cha: `column: <entity cha>.<cột>` (vd. giá vốn của món đã bán tính theo dòng bán).
- Tỷ lệ/hiệu: `{entity: <entity>, agg: derived, formula: "revenue - cogs"}`: vẫn phải khai `entity` (cùng entity
  với các measure trong formula); chỉ measure cùng entity, không lồng derived.
- Trung vị / phân vị: `{entity, agg: percentile, column: <cột số>, p: 0.5}` (p: 0.9 = phân vị 90). Khai cho cột người
  dùng hay hỏi "điển hình", "đa số" (thời lượng, giá, số ngày) khi trung bình bị giá trị cực lớn kéo lệch. Không cộng
  được giữa các nhóm (tool không trả share_percent). Đổi đơn vị: derived `"<measure phân vị> / 60"`.
- `format: money` cho tiền, `decimal` cho trung bình không phải tiền.
- `count_distinct` cho thứ không phải khóa (vd. số phiên trong bảng sự kiện).

**Dimension**
- Cột chữ ít giá trị (< ~200) → `category`; nhiều giá trị nhưng người dùng hay hỏi theo tên (thương hiệu, sản phẩm,
  thành phố) → `category` + `searchable: true`.
- Cột số người dùng hay hỏi theo nhóm (tuổi, giá) → `bucket` với `bins` tròn số.
- Mỗi cột ngày có nghĩa → `time` với `grains`; chọn một làm `default_time` (thường là ngày phát sinh giao dịch).
- Cột timestamp có giờ thật (lúc đặt đơn, lúc bắt đầu chuyến) → thêm `hour_of_day`, `day_of_week` vào `grains` để
  trả lời "giờ cao điểm", "thứ mấy đông nhất", "cuối tuần". Ví dụ: `grains: [day, week, month, year, hour_of_day,
  day_of_week]`. `hour_of_day` chỉ cho cột timestamp; `day_of_week` dùng được cả cột date. Giờ/thứ tính theo giờ
  UTC của cột: nguồn ghi giờ địa phương thì đúng giờ địa phương, nguồn ghi UTC thì ghi rõ "theo UTC" trong
  `description`. Không thêm cho cột chỉ có ngày đầu tuần/tháng (chi tiêu theo tuần...).
- Tên dimension trùng ý giữa hai entity (vd. kênh lúc đăng ký và kênh của lượt truy cập) → đặt tên phân biệt
  (`traffic_source`, `visit_traffic_source`) và mô tả rõ khác nhau ở đâu.
- Mô tả bằng tiếng Việt, kèm ví dụ giá trị thật (lấy từ profile), ghi chú chính tả lạ (vd. "Brasil").
- Profile chỉ là MẪU (đọc theo khối liền nhau, không ngẫu nhiên): mốc ngày, tỷ lệ trống, "chỉ có từ năm X" viết từ
  profile là nháp. Ghi `(chưa kiểm)` sau các ý đó; bước 5 kiểm trên dữ liệu đã nạp rồi thay bằng số thật.

**not_available / synonyms**
- `not_available`: thứ người dùng dễ hỏi mà không có (chi phí, lợi nhuận nếu không có giá vốn, cột cá nhân đã bỏ).
- `synonyms`: từ tiếng Việt người dùng hay nói → tên measure/dimension.
