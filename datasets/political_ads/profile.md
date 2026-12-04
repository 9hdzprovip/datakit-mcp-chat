# Profile bigquery-public-data.google_political_ads

Lập lúc 2026-12-04T06:21:10+00:00, mẫu 20,000 dòng/bảng lấy rải trong bảng (tabledata.list, miễn phí). Số liệu trên mẫu, không phải toàn bảng.

| Bảng | Số dòng | GB | Sửa lần cuối | Khóa ứng viên |
|---|---|---|---|---|
| advertiser_declared_stats | 541 | 0.000 | 2026-12-04 | advertiser_id |
| advertiser_geo_spend | 715,407 | 0.157 | 2026-12-04 | — |
| advertiser_stats | 23,349 | 0.006 | 2026-12-04 | advertiser_id |
| advertiser_weekly_spend | 327,631 | 0.072 | 2026-12-04 | (advertiser_id + week_start_date) — khóa nhiều cột |
| creative_stats | 1,642,734 | 3.243 | 2026-12-04 | ad_id, ad_url |
| geo_spend | 1,297 | 0.000 | 2026-12-04 | country_subdivision_secondary |

## Quan hệ ứng viên (đoán theo tên cột `<bảng>_id` hoặc trùng tên khóa của bảng khác)

- advertiser_geo_spend.advertiser_id → advertiser_declared_stats.advertiser_id
- advertiser_geo_spend.advertiser_id → advertiser_stats.advertiser_id
- advertiser_weekly_spend.advertiser_id → advertiser_declared_stats.advertiser_id
- advertiser_weekly_spend.advertiser_id → advertiser_stats.advertiser_id
- creative_stats.advertiser_id → advertiser_declared_stats.advertiser_id
- creative_stats.advertiser_id → advertiser_stats.advertiser_id

**Nhiều đường nối**: model chỉ cho một đường giữa hai bảng; mỗi vòng dưới đây phải bỏ một quan hệ (thường bỏ lối tắt, giữ đường đi qua bảng có thêm thông tin):
- Vòng 1: advertiser_weekly_spend.advertiser_id → advertiser_declared_stats; advertiser_geo_spend.advertiser_id → advertiser_declared_stats; advertiser_geo_spend.advertiser_id → advertiser_stats; advertiser_weekly_spend.advertiser_id → advertiser_stats
- Vòng 2: creative_stats.advertiser_id → advertiser_declared_stats; advertiser_geo_spend.advertiser_id → advertiser_declared_stats; advertiser_geo_spend.advertiser_id → advertiser_stats; creative_stats.advertiser_id → advertiser_stats

## Cột cần chú ý

- `advertiser_declared_stats.advertiser_declared_promoter_name`: chuỗi thay cho trống {'na': 1} → cân nhắc null_strings trong source.yaml
- `advertiser_declared_stats.advertiser_declared_promoter_address`: chuỗi thay cho trống {'na': 1} → cân nhắc null_strings trong source.yaml
- `advertiser_declared_stats.advertiser_declared_promoter_address`: tên cột giống thông tin cá nhân → mặc định KHÔNG nạp

## Chi tiết cột

### advertiser_declared_stats

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| advertiser_id | STRING | 0.0 | 520 | AR03729455892802830337 (1), AR13399884031751880705 (1), AR15384302700829081601 (1), AR14033134267572158465 (1), AR171955 |
| region | STRING | 10.6 | 456 | Working Californians, Sponsored by International Brotherhood of Electrical Workers Local Union 18 (2), Steve Vaus for Ma |
| advertiser_declared_name | STRING | 0.0 | 2 | US-CA (469), NZ (51) |
| advertiser_declared_regulatory_id | STRING | 10.2 | 453 | 1268914 (2), 1288733 (2), 1430201 (2), 1437973 (2), 1446474 (2) |
| advertiser_declared_scope | STRING | 10.2 | 460 | California, Proposition 1 (2), California, Proposition 15 (2), Proposition H, San Francisco (2), Sabrina Cervantes, Stat |
| advertiser_declared_promoter_name | STRING | 92.3 | 38 | Rob Salmond (3), Andrew Simms (1), David Hay (1), Erica Stanford MP (1), Green Party of Aotearoa New Zealand (1) |
| advertiser_declared_promoter_address | STRING | 91.7 | 43 | (ẩn: thông tin cá nhân) |

### advertiser_geo_spend

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| advertiser_id | STRING | 0.0 | 2094 | AR03336835683686809601 (57), AR02063124030675746817 (54), AR05895687313568038913 (54), AR02054116831421005825 (52), AR02 |
| advertiser_name | STRING | 0.0 | 2065 | ANN KAUFMAN (57), MICHAEL ALLEN 4 DA (54), IRON LIBERTY CONSULTING GROUP (54), THOMPSON FOR OTAY WATER BOARD 2020­ (52), |
| country | STRING | 0.0 | 1 | US (20000) |
| country_subdivision_primary | STRING | 1.8 | 56 | CA (452), FL (449), OH (433), GA (430), AZ (423) |
| spend_usd | INTEGER | 0.0 | 508 | 0 – 22399700 |
| spend_eur | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_inr | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_bgn | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_czk | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_dkk | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_huf | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_pln | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_ron | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_sek | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_gbp | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_nzd | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_ils | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_aud | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_twd | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_brl | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_ars | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_zar | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_clp | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_mxn | INTEGER | 0.0 | 1 | 0 (20000) |

### advertiser_stats

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| advertiser_id | STRING | 0.0 | 20000 | AR10315867199897600001 (1), AR17075397368699944961 (1), AR02268078392572116993 (1), AR00677141460100841473 (1), AR029085 |
| advertiser_name | STRING | 0.0 | 19490 | Inmo Khang (9), MAXWELL RYMER (7), Nancy Liu (6), Lovead Limited (5), US House of Representatives (4) |
| public_ids_list | STRING | 28.1 | 13153 | EIN ID 53-6002523 (106), Registered in US-CA  (85), Registered in US-CT  (56), Registered in US-NJ  (47), Registered in  |
| regions | STRING | 0.0 | 13 | US (15459), BR (1788), IN (796), AR (741), AU (475) |
| elections | STRING | 100.0 | 0 |  |
| total_creatives | INTEGER | 0.0 | 644 | 1 – 274668 |
| spend_usd | INTEGER | 0.0 | 2754 | 0 – 148965400 |
| spend_eur | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_inr | INTEGER | 0.0 | 385 | 0 – 2459005500 |
| spend_bgn | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_czk | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_dkk | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_huf | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_pln | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_ron | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_sek | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_gbp | INTEGER | 0.0 | 77 | 0 – 3771550 |
| spend_nzd | INTEGER | 0.0 | 43 | 0 (19929), 200 (7), 1000 (7), 400 (5), 600 (4) |
| spend_ils | INTEGER | 0.0 | 75 | 0 – 1357250 |
| spend_aud | INTEGER | 0.0 | 213 | 0 – 9247800 |
| spend_twd | INTEGER | 0.0 | 50 | 0 (19903), 3000 (20), 9000 (6), 27000 (5), 18000 (4) |
| spend_brl | INTEGER | 0.0 | 281 | 0 – 28658500 |
| spend_ars | INTEGER | 0.0 | 323 | 0 – 533430000 |
| spend_zar | INTEGER | 0.0 | 9 | 0 (19987), 15000 (4), 30000 (3), 300000 (1), 120000 (1) |
| spend_clp | INTEGER | 0.0 | 111 | 0 – 425250000 |
| spend_mxn | INTEGER | 0.0 | 81 | 0 – 99743000 |

### advertiser_weekly_spend

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| advertiser_id | STRING | 0.0 | 1526 | AR09433630133605892097 (303), AR06026291702761783297 (278), AR18437367850864738305 (278), AR10921704497713512449 (237),  |
| advertiser_name | STRING | 0.0 | 1523 | Hoover Institution (303), ILHAN FOR CONGRESS (278), AMERICANS FOR PROSPERITY (278), SAHAK NALBANDYAN (237), Arte Radiote |
| election_cycle | STRING | 100.0 | 0 |  |
| week_start_date | DATE | 0.0 | 445 | 2018-05-27 – 2026-11-29 |
| spend_usd | INTEGER | 0.0 | 872 | 0 – 2247300 |
| spend_eur | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_inr | INTEGER | 0.0 | 266 | 0 – 99227250 |
| spend_bgn | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_czk | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_dkk | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_huf | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_pln | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_ron | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_sek | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_gbp | INTEGER | 0.0 | 13 | 0 (19971), 50 (11), 200 (5), 350 (2), 450 (2) |
| spend_nzd | INTEGER | 0.0 | 22 | 0 (19912), 200 (38), 600 (10), 400 (8), 1000 (7) |
| spend_ils | INTEGER | 0.0 | 18 | 0 (19935), 250 (24), 750 (9), 1000 (6), 500 (5) |
| spend_aud | INTEGER | 0.0 | 99 | 0 – 467400 |
| spend_twd | INTEGER | 0.0 | 9 | 0 (19937), 3000 (39), 9000 (7), 12000 (6), 6000 (6) |
| spend_brl | INTEGER | 0.0 | 65 | 0 – 313000 |
| spend_ars | INTEGER | 0.0 | 171 | 0 – 83955000 |
| spend_zar | INTEGER | 0.0 | 2 | 0 (19999), 15000 (1) |
| spend_clp | INTEGER | 0.0 | 25 | 0 (19939), 50000 (29), 100000 (4), 1300000 (2), 1050000 (2) |
| spend_mxn | INTEGER | 0.0 | 25 | 0 (19894), 1000 (53), 2000 (12), 3000 (8), 11000 (4) |

### creative_stats

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| ad_id | STRING | 0.0 | 20000 | CR03717631899376549889 (1), CR02220819389945479169 (1), CR13504698757240848385 (1), CR00190750441192030209 (1), CR023021 |
| ad_url | STRING | 0.0 | 20000 | https://adstransparency.google.com/advertiser/AR10754550246068453377/creative/CR03717631899376549889?political=&region=U |
| ad_type | STRING | 0.0 | 3 | VIDEO (9814), IMAGE (7527), TEXT (2659) |
| regions | STRING | 0.0 | 12 | US (12557), IN (4360), AR (811), BR (734), AU (655) |
| advertiser_id | STRING | 0.0 | 3222 | AR02607373078014984193 (2641), AR01324533691786985473 (941), AR07331491169769095169 (512), AR10536869552476651521 (495), |
| advertiser_name | STRING | 0.0 | 3189 | Bharatiya Janata Party (2641), KEVIN COMBS (941), TRUMP MAKE AMERICA GREAT AGAIN COMMITTEE (512), Money Metals Exchange  |
| ad_campaigns_list | STRING | 100.0 | 0 |  |
| date_range_start | DATE | 0.0 | 2453 | 2018-10-11 – 2026-12-02 |
| date_range_end | DATE | 0.0 | 2302 | 2019-12-04 – 2026-12-04 |
| num_of_days | INTEGER | 0.0 | 339 | 1 – 1473 |
| impressions | STRING | 0.0 | 56 | 0-1000 (6860), 1000-2000 (1128), 10000-15000 (865), 2000-3000 (694), 15000-20000 (622) |
| spend_usd | STRING | 100.0 | 0 |  |
| first_served_timestamp | TIMESTAMP | 0.0 | 17953 | 2018-10-11 07:00:00+00:00 – 2026-12-02 02:41:00+00:00 |
| last_served_timestamp | TIMESTAMP | 0.0 | 17356 | 2019-12-04 04:50:00+00:00 – 2026-12-04 03:07:00+00:00 |
| age_targeting | STRING | 57.6 | 58 | 18-24, 25-34, 35-44, 45-54, 55-64, ≥65, Unknown age (3114), 18-24, 25-34, 35-44, 45-54, 55-64, ≥65 (1181), 35-44, 45-54, |
| gender_targeting | STRING | 64.3 | 7 | Male, Female, Unknown gender (5760), Female (640), Male (377), Male, Female (215), Female, Unknown gender (93) |
| geo_targeting_included | STRING | 2.2 | 5254 | United States (3617), India (496), Arizona,United States (187), Georgia,United States (174), Argentina (174) |
| geo_targeting_excluded | STRING | 78.0 | 1030 | Brazil, Canada, India, Japan, Mexico, Nigeria, Puerto Rico, Russia, Turkiye (478), Afghanistan, Albania, Algeria, Andorr |
| is_funded_by_google_ad_grants | BOOLEAN | 0.0 | 2 | False (19988), True (12) |
| spend_range_min_usd | INTEGER | 0.0 | 47 | 0 (14217), 100 (797), 1000 (481), 200 (473), 300 (335) |
| spend_range_max_usd | INTEGER | 0.0 | 47 | 100 (14217), 200 (797), 1500 (481), 300 (473), 400 (335) |
| spend_range_min_eur | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_range_max_eur | INTEGER | 0.0 | 1 | 50 (20000) |
| spend_range_min_inr | INTEGER | 0.0 | 51 | 0 – 3000000 |
| spend_range_max_inr | INTEGER | 0.0 | 51 | 0 – 3000000 |
| spend_range_min_bgn | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_range_max_bgn | INTEGER | 0.0 | 1 | 100 (20000) |
| spend_range_min_czk | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_range_max_czk | INTEGER | 0.0 | 1 | 1500 (20000) |
| spend_range_min_dkk | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_range_max_dkk | INTEGER | 0.0 | 1 | 500 (20000) |
| spend_range_min_huf | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_range_max_huf | INTEGER | 0.0 | 1 | 20000 (20000) |
| spend_range_min_pln | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_range_max_pln | INTEGER | 0.0 | 1 | 250 (20000) |
| spend_range_min_ron | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_range_max_ron | INTEGER | 0.0 | 1 | 250 (20000) |
| spend_range_min_sek | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_range_max_sek | INTEGER | 0.0 | 1 | 1000 (20000) |
| spend_range_min_gbp | INTEGER | 0.0 | 17 | 0 (19938), 50 (17), 100 (11), 300 (6), 500 (5) |
| spend_range_max_gbp | INTEGER | 0.0 | 17 | 50 (19938), 100 (17), 150 (11), 350 (6), 600 (5) |
| spend_range_min_nzd | INTEGER | 0.0 | 9 | 0 (19971), 200 (9), 400 (8), 2000 (4), 1000 (3) |
| spend_range_max_nzd | INTEGER | 0.0 | 9 | 200 (19971), 400 (9), 600 (8), 2500 (4), 1500 (3) |
| spend_range_min_ils | INTEGER | 0.0 | 15 | 0 (19961), 250 (11), 500 (7), 750 (6), 1000 (3) |
| spend_range_max_ils | INTEGER | 0.0 | 15 | 250 (19961), 500 (11), 750 (7), 1000 (6), 1500 (3) |
| spend_range_min_aud | INTEGER | 0.0 | 25 | 0 (19731), 150 (64), 300 (27), 1000 (27), 600 (24) |
| spend_range_max_aud | INTEGER | 0.0 | 25 | 150 (19731), 300 (64), 450 (27), 1500 (27), 750 (24) |
| spend_range_min_twd | INTEGER | 0.0 | 12 | 0 (19981), 3000 (7), 6000 (3), 60000 (1), 20000 (1) |
| spend_range_max_twd | INTEGER | 0.0 | 12 | 3000 (19981), 6000 (7), 9000 (3), 70000 (1), 25000 (1) |
| spend_range_min_brl | INTEGER | 0.0 | 23 | 0 (19766), 500 (71), 1000 (28), 1500 (19), 2000 (17) |
| spend_range_max_brl | INTEGER | 0.0 | 23 | 500 (19766), 1000 (71), 1500 (28), 2000 (19), 2500 (17) |
| spend_range_min_ars | INTEGER | 0.0 | 28 | 0 (19731), 15000 (61), 30000 (27), 45000 (21), 90000 (18) |
| spend_range_max_ars | INTEGER | 0.0 | 28 | 15000 (19731), 30000 (61), 45000 (27), 60000 (21), 105000 (18) |
| spend_range_min_zar | INTEGER | 0.0 | 1 | 0 (20000) |
| spend_range_max_zar | INTEGER | 0.0 | 1 | 15000 (20000) |
| spend_range_min_clp | INTEGER | 0.0 | 13 | 0 (19971), 100000 (6), 50000 (5), 150000 (3), 300000 (3) |
| spend_range_max_clp | INTEGER | 0.0 | 13 | 50000 (19971), 150000 (6), 100000 (5), 200000 (3), 350000 (3) |
| spend_range_min_mxn | INTEGER | 0.0 | 22 | 0 (19879), 1000 (48), 2000 (21), 5000 (8), 7000 (8) |
| spend_range_max_mxn | INTEGER | 0.0 | 22 | 1000 (19879), 2000 (48), 3000 (21), 6000 (8), 8000 (8) |

### geo_spend

| Cột | Kiểu | Null % | Khác nhau (mẫu) | Giá trị hay gặp / min–max |
|---|---|---|---|---|
| country | STRING | 0.0 | 12 | US (1118), IN (37), MX (32), BR (28), AR (25) |
| country_subdivision_primary | STRING | 1.4 | 201 | US-CA (155), US-TX (110), US-FL (82), US-NY (78), US-NC (55) |
| country_subdivision_secondary | STRING | 0.0 | 1280 | Argentina (1), Salta Province (1), Buenos Aires Province (1), Buenos Aires (1), San Luis Province (1) |
| spend_usd | INTEGER | 0.0 | 1109 | 0 – 61348100 |
| spend_eur | INTEGER | 0.0 | 1 | 0 (1280) |
| spend_inr | INTEGER | 0.0 | 38 | 0 (1243), 641500 (1), 582272250 (1), 250 (1), 1909500 (1) |
| spend_bgn | INTEGER | 0.0 | 1 | 0 (1280) |
| spend_czk | INTEGER | 0.0 | 1 | 0 (1280) |
| spend_dkk | INTEGER | 0.0 | 1 | 0 (1280) |
| spend_huf | INTEGER | 0.0 | 1 | 0 (1280) |
| spend_pln | INTEGER | 0.0 | 1 | 0 (1280) |
| spend_ron | INTEGER | 0.0 | 1 | 0 (1280) |
| spend_sek | INTEGER | 0.0 | 1 | 0 (1280) |
| spend_gbp | INTEGER | 0.0 | 2 | 0 (1279), 12788900 (1) |
| spend_nzd | INTEGER | 0.0 | 2 | 0 (1279), 4480200 (1) |
| spend_ils | INTEGER | 0.0 | 2 | 0 (1279), 12725000 (1) |
| spend_aud | INTEGER | 0.0 | 11 | 0 (1270), 150 (1), 7500 (1), 1135200 (1), 24622200 (1) |
| spend_twd | INTEGER | 0.0 | 2 | 0 (1279), 42459000 (1) |
| spend_brl | INTEGER | 0.0 | 29 | 0 (1252), 500 (1), 262500 (1), 2372500 (1), 2554000 (1) |
| spend_ars | INTEGER | 0.0 | 26 | 0 (1255), 4650000 (1), 155220000 (1), 2851740000 (1), 852720000 (1) |
| spend_zar | INTEGER | 0.0 | 11 | 0 (1270), 15000 (1), 480000 (1), 270000 (1), 5190000 (1) |
| spend_clp | INTEGER | 0.0 | 17 | 0 (1264), 27000000 (1), 39550000 (1), 33350000 (1), 18450000 (1) |
| spend_mxn | INTEGER | 0.0 | 33 | 0 (1248), 2501000 (1), 9790000 (1), 1057000 (1), 1675000 (1) |
