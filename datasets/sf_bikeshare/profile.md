# Profile bigquery-public-data.san_francisco_bikeshare

Lập lúc 2026-12-09T07:11:01+00:00, mẫu 20,000 dòng/bảng lấy rải trong bảng (tabledata.list, miễn phí). Số liệu trên mẫu, không phải toàn bảng.

| Bảng | Số dòng | GB | Sửa lần cuối | Khóa ứng viên |
|---|---|---|---|---|
| bikeshare_regions | 6 | 0.000 | 2022-04-01 | region_id, name |
| bikeshare_station_info | 472 | 0.000 | 2026-12-09 | station_id, name, short_name |
| bikeshare_station_status | 661 | 0.000 | 2026-12-09 | station_id |
| bikeshare_trips | 1,947,417 | 0.387 | 2026-09-09 | trip_id |

## Quan hệ ứng viên (đoán theo tên cột `<bảng>_id` hoặc trùng tên khóa của bảng khác)

- bikeshare_station_info.region_id → bikeshare_regions.region_id

## Cột cần chú ý

- `bikeshare_station_info.lat`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `bikeshare_station_info.lon`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `bikeshare_station_info.station_geom`: kiểu GEOGRAPHY chưa hỗ trợ
- `bikeshare_station_info.station_geom`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `bikeshare_trips.zip_code`: chuỗi thay cho trống {'nil': 327} → cân nhắc null_strings trong source.yaml
- `bikeshare_trips.zip_code`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `bikeshare_trips.subscriber_type`: chuỗi thay cho trống {'nan': 12133} → cân nhắc null_strings trong source.yaml
- `bikeshare_trips.start_station_latitude`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `bikeshare_trips.start_station_longitude`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `bikeshare_trips.end_station_latitude`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `bikeshare_trips.end_station_longitude`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `bikeshare_trips.member_birth_year`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `bikeshare_trips.start_station_geom`: kiểu GEOGRAPHY chưa hỗ trợ
- `bikeshare_trips.start_station_geom`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp
- `bikeshare_trips.end_station_geom`: kiểu GEOGRAPHY chưa hỗ trợ
- `bikeshare_trips.end_station_geom`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp

## Chi tiết cột

### bikeshare_regions

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| region_id | INTEGER | 0.0 | 6 | 3 (1), 5 (1), 12 (1), 13 (1), 14 (1) |
| name | STRING | 0.0 | 6 | San Francisco (1), San Jose (1), Oakland (1), Emeryville (1), Berkeley (1) |

### bikeshare_station_info

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| station_id | STRING | 0.0 | 440 | 523 (1), 501 (1), 504 (1), 539 (1), 535 (1) |
| name | STRING | 0.0 | 440 | Lafayette Park (Laguna St at Washington St) (1), Balboa Park (San Jose Ave at Sgt. John V. Young Ln (1), Onondaga Ave at |
| short_name | STRING | 0.0 | 440 | SF-E21 (1), SF-Y16 (1), SF-AA17 (1), SF-A18 (1), SF-C19 (1) |
| lat | FLOAT | 0.0 | 440 | (ẩn: thông tin cá nhân) |
| lon | FLOAT | 0.0 | 440 | (ẩn: thông tin cá nhân) |
| region_id | INTEGER | 2.0 | 5 | 3 (235), 5 (77), 12 (75), 14 (34), 13 (10) |
| rental_methods | STRING | 100.0 | 0 |  |
| capacity | INTEGER | 0.0 | 26 | 19 (122), 23 (98), 27 (71), 15 (55), 31 (28) |
| external_id | STRING | 100.0 | 0 |  |
| eightd_has_key_dispenser | BOOLEAN | 100.0 | 0 |  |
| has_kiosk | BOOLEAN | 0.0 | 2 | True (434), False (6) |
| station_geom | GEOGRAPHY | 0.0 | 440 | (ẩn: thông tin cá nhân) |

### bikeshare_station_status

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| station_id | STRING | 0.0 | 640 | 1880193329986742724 (1), 2127330451353517020 (1), 534d8e3d-3814-48c9-b25e-1d2b8205fcd9 (1), caadcda3-bbdb-4cc5-825a-7e3d |
| num_bikes_available | INTEGER | 0.0 | 34 | 0 (78), 3 (58), 2 (55), 1 (53), 7 (40) |
| num_bikes_disabled | INTEGER | 0.0 | 8 | 0 (323), 1 (175), 2 (87), 3 (36), 4 (9) |
| num_docks_available | INTEGER | 0.0 | 34 | 17 (42), 7 (38), 9 (35), 14 (35), 6 (31) |
| num_docks_disabled | INTEGER | 0.0 | 4 | 0 (616), 1 (22), 2 (1), 3 (1) |
| is_installed | BOOLEAN | 0.0 | 1 | True (640) |
| is_renting | BOOLEAN | 0.0 | 2 | True (639), False (1) |
| is_returning | BOOLEAN | 0.0 | 2 | True (639), False (1) |
| last_reported | INTEGER | 0.0 | 155 | 1790021535 – 1796774349 |
| num_ebikes_available | INTEGER | 0.0 | 28 | 0 (167), 1 (86), 2 (85), 3 (66), 4 (53) |
| eightd_has_available_keys | BOOLEAN | 0.0 | 1 | False (640) |

### bikeshare_trips

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| trip_id | STRING | 0.0 | 20000 | 201708091121331810 (1), 201804030829081020 (1), 201803261642393539 (1), 20180430170417146 (1), 201708152357422491 (1) |
| duration_sec | INTEGER | 0.0 | 2781 | 60 – 83836 |
| start_date | TIMESTAMP | 0.0 | 19630 | 2013-08-29 12:11:00+00:00 – 2018-04-30 21:08:05+00:00 |
| start_station_name | STRING | 0.0 | 254 | San Francisco Caltrain (Townsend at 4th) (2518), San Francisco Caltrain 2 (330 Townsend) (1247), Steuart at Market (1095 |
| start_station_id | INTEGER | 0.0 | 229 | 3 – 343 |
| end_date | TIMESTAMP | 0.0 | 19452 | 2013-08-29 12:33:00+00:00 – 2018-04-30 21:12:35+00:00 |
| end_station_name | STRING | 0.0 | 95 | Embarcadero at Vallejo (5763), Yerba Buena Center of the Arts (3rd @ Howard) (5248), San Francisco Caltrain (Townsend St |
| end_station_id | INTEGER | 0.0 | 95 | 2 – 341 |
| bike_number | INTEGER | 0.0 | 2937 | 9 – 4072 |
| zip_code | STRING | 40.1 | 1228 | (ẩn: thông tin cá nhân) |
| subscriber_type | STRING | 0.0 | 3 | nan (12133), Subscriber (7114), Customer (753) |
| c_subscription_type | STRING | 39.3 | 2 | Subscriber (9417), Customer (2716) |
| start_station_latitude | FLOAT | 60.7 | 217 | (ẩn: thông tin cá nhân) |
| start_station_longitude | FLOAT | 60.7 | 217 | (ẩn: thông tin cá nhân) |
| end_station_latitude | FLOAT | 60.7 | 68 | (ẩn: thông tin cá nhân) |
| end_station_longitude | FLOAT | 60.7 | 68 | (ẩn: thông tin cá nhân) |
| member_birth_year | INTEGER | 63.3 | 58 | (ẩn: thông tin cá nhân) |
| member_gender | STRING | 63.3 | 3 | Male (5606), Female (1654), Other (83) |
| bike_share_for_all_trip | STRING | 79.3 | 2 | No (2573), Yes (1566) |
| start_station_geom | GEOGRAPHY | 60.7 | 217 | (ẩn: thông tin cá nhân) |
| end_station_geom | GEOGRAPHY | 60.7 | 68 | (ẩn: thông tin cá nhân) |
