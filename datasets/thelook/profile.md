# Profile bigquery-public-data.thelook_ecommerce

Lập lúc 2026-12-04T04:39:53+00:00, mẫu 10,000 dòng/bảng lấy rải trong bảng (tabledata.list, miễn phí). Số liệu trên mẫu, không phải toàn bảng.

| Bảng | Số dòng | GB | Sửa lần cuối | Khóa ứng viên |
|---|---|---|---|---|
| distribution_centers | 10 | 0.000 | 2026-12-04 | id, name, latitude |
| events | 2,425,507 | 0.385 | 2026-12-04 | id |
| inventory_items | 489,550 | 0.081 | 2026-12-04 | id |
| order_items | 181,404 | 0.014 | 2026-12-04 | id, inventory_item_id, created_at |
| orders | 125,212 | 0.007 | 2026-12-04 | order_id, created_at |
| products | 29,120 | 0.004 | 2026-12-04 | id, sku |
| users | 100,000 | 0.020 | 2026-12-04 | id, street_address |

## Quan hệ ứng viên (đoán theo tên cột `<bảng>_id`)

- events.user_id → users.id
- inventory_items.product_id → products.id
- inventory_items.product_distribution_center_id → distribution_centers.id
- order_items.order_id → orders.order_id
- order_items.user_id → users.id
- order_items.product_id → products.id
- order_items.inventory_item_id → inventory_items.id
- orders.user_id → users.id
- products.distribution_center_id → distribution_centers.id

**Nhiều đường nối**: model chỉ cho một đường giữa hai bảng; mỗi vòng dưới đây phải bỏ một quan hệ (thường bỏ lối tắt, giữ đường đi qua bảng có thêm thông tin):
- Vòng 1: order_items.product_id → products; inventory_items.product_id → products; order_items.inventory_item_id → inventory_items
- Vòng 2: order_items.order_id → orders; order_items.user_id → users; orders.user_id → users
- Vòng 3: inventory_items.product_id → products; inventory_items.product_distribution_center_id → distribution_centers; products.distribution_center_id → distribution_centers

## Cột cần chú ý

- `distribution_centers.latitude`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `distribution_centers.longitude`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `distribution_centers.distribution_center_geom`: kiểu GEOGRAPHY chưa hỗ trợ
- `distribution_centers.distribution_center_geom`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `events.created_at`: 20 giá trị ở tương lai (sau 2026-12-04)
- `events.ip_address`: giá trị giống địa chỉ IP → thông tin cá nhân
- `events.ip_address`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `events.city`: chuỗi thay cho trống {'null': 54} → cân nhắc null_strings trong source.yaml
- `events.postal_code`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `inventory_items.created_at`: 2 giá trị ở tương lai (sau 2026-12-04)
- `inventory_items.sold_at`: 45 giá trị ở tương lai (sau 2026-12-04)
- `order_items.created_at`: 108 giá trị ở tương lai (sau 2026-12-04)
- `order_items.shipped_at`: 110 giá trị ở tương lai (sau 2026-12-04)
- `order_items.delivered_at`: 128 giá trị ở tương lai (sau 2026-12-04)
- `order_items.returned_at`: 40 giá trị ở tương lai (sau 2026-12-04)
- `orders.shipped_at`: 49 giá trị ở tương lai (sau 2026-12-04)
- `users.first_name`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `users.last_name`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `users.email`: giá trị giống email → thông tin cá nhân
- `users.email`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `users.street_address`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `users.postal_code`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `users.city`: chuỗi thay cho trống {'null': 223} → cân nhắc null_strings trong source.yaml
- `users.latitude`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `users.longitude`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `users.user_geom`: kiểu GEOGRAPHY chưa hỗ trợ
- `users.user_geom`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp

## Chi tiết cột

### distribution_centers

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| id | INTEGER | 0.0 | 10 | 8 (1), 10 (1), 6 (1), 3 (1), 7 (1) |
| name | STRING | 0.0 | 10 | Mobile AL (1), Savannah GA (1), Port Authority of New York/New Jersey NY/NJ (1), Houston TX (1), Philadelphia PA (1) |
| latitude | FLOAT | 0.0 | 10 | 29.7604 – 41.8369 |
| longitude | FLOAT | 0.0 | 10 | -118.25 – -73.7834 |
| distribution_center_geom | GEOGRAPHY | 0.0 | 10 |  |

### events

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| id | INTEGER | 0.0 | 10000 | 143 – 2424870 |
| user_id | INTEGER | 57.1 | 3363 | 17 – 99995 |
| sequence_number | INTEGER | 0.0 | 8 | 3 (3976), 1 (2322), 5 (1033), 7 (830), 4 (648) |
| session_id | STRING | 0.0 | 9830 | 365a2d85-31d4-4173-8d77-2ea49807ec0e (3), 3d9e2615-cb61-41e8-94c4-a95a3085f48d (3), 91028ef6-b502-44a3-8dde-719763db0f54 |
| created_at | TIMESTAMP | 0.0 | 9995 | 2019-01-02 03:08:00+00:00 – 2026-12-07 22:22:43.746127+00:00 |
| ip_address | STRING | 0.0 | 9830 | 157.165.0.196 (3), 178.38.47.74 (3), 147.73.142.222 (2), 68.47.210.252 (2), 8.56.112.67 (2) |
| city | STRING | 0.0 | 2220 | Seoul (266), Beijing (212), Shanghai (203), Houston (190), San Antonio (158) |
| state | STRING | 0.0 | 108 | Texas (1474), England (550), California (477), Shanghai (438), São Paulo (399) |
| postal_code | STRING | 0.0 | 4015 | 02675-031 (75), 82590-300 (60), 841001 (41), 750000 (35), 830002 (32) |
| browser | STRING | 0.0 | 5 | Chrome (5009), Safari (2029), Firefox (2020), Other (473), IE (469) |
| traffic_source | STRING | 0.0 | 5 | Email (4438), Adwords (2997), YouTube (1039), Facebook (1028), Organic (498) |
| uri | STRING | 0.0 | 2024 | /cancel (3976), /purchase (2024), /department/women/category/maternity/brand/motherhoodmaternity (24), /department/women |
| event_type | STRING | 0.0 | 3 | department (4000), cancel (3976), purchase (2024) |

### inventory_items

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| id | INTEGER | 0.0 | 10000 | 132 – 489548 |
| product_id | INTEGER | 0.0 | 565 | 10341 – 29110 |
| created_at | TIMESTAMP | 0.0 | 9991 | 2019-01-11 00:49:09+00:00 – 2026-12-05 09:20:39.435420+00:00 |
| sold_at | TIMESTAMP | 63.3 | 3674 | 2019-02-02 01:35:09+00:00 – 2026-12-07 16:39:38+00:00 |
| cost | FLOAT | 0.0 | 554 | 1.1870299992526694 – 304.32799787819386 |
| product_category | STRING | 0.0 | 5 | Accessories (2000), Intimates (2000), Pants (2000), Suits & Sport Coats (2000), Underwear (2000) |
| product_name | STRING | 0.0 | 550 | Tommy Bahama Men's Paradise Postcard Boxer Brief (45), WeSC Men's Eddy Chino Pant (43), Tommy Hilfiger Men's Plaid Boxer |
| product_brand | STRING | 0.0 | 158 | King Formal Wear (652), Frederick's of Hollywood (598), Fruit of the Loom (498), Tommy Hilfiger (497), TheTieBar (470) |
| product_retail_price | FLOAT | 0.0 | 238 | 2.990000009536743 – 698.0 |
| product_department | STRING | 0.0 | 2 | Men (7225), Women (2775) |
| product_sku | STRING | 0.0 | 565 | D17F5F9A0F781BE4885FBD8B25F4F51A (45), 9F3A4FF872F93C8DE65EFC2F2360CE77 (40), F91F4D061C663E30E058CB62BD7E4EC5 (40), 960 |
| product_distribution_center_id | INTEGER | 0.0 | 10 | 3 (1528), 1 (1458), 8 (1427), 7 (1092), 4 (914) |

### order_items

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| id | INTEGER | 0.0 | 10000 | 7 – 181388 |
| order_id | INTEGER | 0.0 | 9750 | 5 – 125200 |
| user_id | INTEGER | 0.0 | 9374 | 4 – 99991 |
| product_id | INTEGER | 0.0 | 1955 | 2 – 29112 |
| inventory_item_id | INTEGER | 0.0 | 10000 | 23 – 489507 |
| status | STRING | 0.0 | 5 | Shipped (2955), Complete (2734), Processing (1876), Cancelled (1483), Returned (952) |
| created_at | TIMESTAMP | 0.0 | 10000 | 2019-01-16 21:37:42+00:00 – 2026-12-07 21:48:03.439587+00:00 |
| shipped_at | TIMESTAMP | 33.6 | 6473 | 2019-02-06 00:19:08+00:00 – 2026-12-06 22:32:06.573378+00:00 |
| delivered_at | TIMESTAMP | 63.1 | 3588 | 2019-02-09 18:08:08+00:00 – 2026-12-10 18:35:10.127687+00:00 |
| returned_at | TIMESTAMP | 90.5 | 924 | 2019-02-12 16:36:08+00:00 – 2026-12-12 03:56:10.626087+00:00 |
| sale_price | FLOAT | 0.0 | 309 | 0.0199999995529651 – 999.0 |

### orders

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| order_id | INTEGER | 0.0 | 10000 | 1 – 125209 |
| user_id | INTEGER | 0.0 | 9008 | 1 – 99997 |
| status | STRING | 0.0 | 3 | Processing (4000), Cancelled (3144), Shipped (2856) |
| gender | STRING | 0.0 | 2 | M (5144), F (4856) |
| created_at | TIMESTAMP | 0.0 | 10000 | 2019-03-10 19:25:06+00:00 – 2026-12-04 00:03:41.584537+00:00 |
| returned_at | TIMESTAMP | 100.0 | 0 |  |
| shipped_at | TIMESTAMP | 71.4 | 2856 | 2019-03-11 22:37:06+00:00 – 2026-12-06 19:46:11.260532+00:00 |
| delivered_at | TIMESTAMP | 100.0 | 0 |  |
| num_of_item | INTEGER | 0.0 | 4 | 1 (7091), 2 (1927), 4 (499), 3 (483) |

### products

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| id | INTEGER | 0.0 | 10000 | 1 – 29120 |
| cost | FLOAT | 0.0 | 9580 | 0.0082999997779726 – 557.1510021798313 |
| category | STRING | 0.0 | 26 | Intimates (908), Jeans (715), Tops & Tees (678), Sleep & Lounge (676), Accessories (636) |
| name | STRING | 0.0 | 9414 | True Religion Men's Ricky Straight Jean (5), Fruit of the Loom Women's 6-Pack Crew Socks (5), Chaps Big and Tall Solid V |
| brand | STRING | 0.2 | 1120 | Hanes (308), Hurley (231), Diesel (218), Lucky Brand (172), FineBrandShop (170) |
| retail_price | FLOAT | 0.0 | 1937 | 0.0199999995529651 – 903.0 |
| department | STRING | 0.0 | 2 | Women (5288), Men (4712) |
| sku | STRING | 0.0 | 10000 | EBD58B8A3F1D72F4206201DA62FB1204 (1), 2EAC42424D12436BDD6A5B8A88480CC3 (1), EE364229B2791D1EF9355708EFF0BA34 (1), 00BD13 |
| distribution_center_id | INTEGER | 0.0 | 9 | 1 (2000), 10 (1881), 5 (1312), 7 (1261), 2 (1040) |

### users

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| id | INTEGER | 0.0 | 10000 | 4 – 99996 |
| first_name | STRING | 0.0 | 654 | Michael (233), David (194), James (144), Jennifer (139), John (135) |
| last_name | STRING | 0.0 | 993 | Smith (260), Johnson (176), Williams (141), Brown (133), Miller (108) |
| email | STRING | 0.0 | 9752 | jasonjohnson@example.com (4), davidsmith@example.org (4), jamessmith@example.com (4), brianjones@example.org (3), christ |
| age | INTEGER | 0.0 | 59 | 12 – 70 |
| gender | STRING | 0.0 | 2 | M (5074), F (4926) |
| state | STRING | 0.0 | 28 | Jiangsu (1770), Florida (1528), Île-de-France (1232), Rio de Janeiro (924), Zhejiang (768) |
| street_address | STRING | 0.0 | 10000 | 12807 Reed Lock (1), 417 Casey Walk Suite 367 (1), 4262 Reyes Hill (1), 1342 Thomas Plaza (1), 35402 John Highway (1) |
| postal_code | STRING | 0.0 | 1578 | 25265-008 (79), 25213-005 (73), 90450-190 (54), 24800 (54), 210017 (43) |
| city | STRING | 0.0 | 1082 | Manaus (322), Paris (274), Rio de Janeiro (236), null (223), Duque de Caxias (178) |
| country | STRING | 0.0 | 10 | Brasil (2846), China (2538), United States (1807), France (1232), Spain (856) |
| latitude | FLOAT | 0.0 | 1581 | -31.77818284 – 64.86519412 |
| longitude | FLOAT | 0.0 | 1579 | -149.9888737 – 141.1300546 |
| traffic_source | STRING | 0.0 | 5 | Search (6934), Organic (1499), Facebook (607), Email (538), Display (422) |
| created_at | TIMESTAMP | 0.0 | 9981 | 2019-01-02 14:01:00+00:00 – 2026-12-03 19:39:45.353375+00:00 |
| user_geom | GEOGRAPHY | 0.0 | 1581 |  |
