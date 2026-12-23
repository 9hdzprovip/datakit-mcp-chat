---
name: crawl-data
description: Crawl dữ liệu quảng cáo từ BigQuery (Google Ads Transparency Center) về PostgreSQL local an toàn chi phí — pilot, dry run, snapshot (tính tiền, phải duyệt), nạp, dựng ad_facts, đối chiếu. Dùng khi người dùng muốn "crawl", "tải lại dữ liệu", "đổi phạm vi vùng/ngày", "nạp snapshot", hoặc gõ /crawl-data [pilot|snapshot|load|check]. Dataset khác (datakit) dùng /dataset-onboard.
---

# Crawl dữ liệu ads (BigQuery → PostgreSQL)

Luật: `.claude/rules/cost-safety.md`. Nguồn ~73 GB mỗi lần quét, không partition: lọc vùng/ngày KHÔNG giảm tiền.
Hook bắt người bấm duyệt mọi lệnh `--execute`.

## Phạm vi

`sql/source_scope.sql` là nguồn sự thật duy nhất (vùng, khoảng ngày). Đổi phạm vi → sửa file này VÀ khối SQL chung
trong `docs/week01/business-questions.md` (script kiểm sẽ báo lỗi nếu lệch).

## Các bước (dừng ở bước có ⚠)

1. **Pilot (miễn phí)**: `.\.venv\Scripts\python.exe -m scripts.ads.crawl --pilot 1000 --dry-run` — preview API, kiểm
   biến đổi (`ads/crawler/transform.py`), xem số dòng ngày lỗi được đếm.
2. **Dry run snapshot (miễn phí)**: `.\.venv\Scripts\python.exe -m scripts.ads.crawl --snapshot` → số GB sẽ quét.
3. ⚠ **Snapshot (TÍNH TIỀN)**: báo người dùng số GB từ bước 2 và hỏi rõ. Chỉ khi được đồng ý trong cuộc trò chuyện
   này: `... --snapshot --execute` (`maximum_bytes_billed` 80 GB). Ghi ra `data/snapshots/scope_.../` + manifest;
   có manifest rồi thì script từ chối quét lại — không xóa manifest để "chạy lại cho nhanh".
4. **Nạp (local, ~1,5 giờ)**: `... --load-snapshot [--truncate-first]` → COPY vào bảng tạm, kiểm xung đột khóa
   (dừng, không tự chọn), UPSERT, `crawl_log` running → success/failed. Chạy nền; thử trước với `--limit 10000`.
5. **Dựng ad_facts (~22 phút)**: `... --refresh-facts` (bảng MCP đọc).
6. **Đối chiếu**:
   - `.\.venv\Scripts\python.exe -m scripts.ads.reconcile --parquet` (miễn phí: so với Parquet local),
   - `.\.venv\Scripts\python.exe -m scripts.ads.check_facts` (ads_stats so với bảng tổng hợp, kèm thời gian),
   - ⚠ `python -m scripts.ads.reconcile --execute` so thẳng với BigQuery: tính tiền, hỏi trước.
7. **Deploy**: dữ liệu đổi thì cache MCP tự hết hạn theo lần dựng `ad_facts`; đổi code thì skill `local-deploy`.

## Kiểm sau mỗi lần nạp

- `crawl_log` dòng mới nhất `success`, số dòng khớp manifest.
- Không key nào có nhiều bản ghi khác nhau (crawler đã dừng nếu có).
- Số dòng ngày không hợp lệ được ghi lại (không lặng lẽ bỏ).

## Ghi lại

`docs/<tuần>/progress.md`: phạm vi, GB đã quét (nếu có), số dòng, thời gian từng bước, kết quả đối chiếu.
