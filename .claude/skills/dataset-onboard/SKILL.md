---
name: dataset-onboard
description: Dựng chatbot hỏi đáp số liệu (MCP + LibreChat) cho một dataset mới bằng datakit, hoặc làm tiếp một dataset đang dở. Dùng khi người dùng muốn "làm chatbot cho dataset X", thêm dataset mới, hoặc gõ /dataset-onboard <tên> [<project.dataset>]. Đọc datasets/<tên>/status.md để biết đang ở bước nào.
---

# Dựng chatbot cho một dataset (datakit)

Đầu vào: `<tên>` (chữ thường, số, gạch dưới) và, với dataset mới, nguồn `<project>.<dataset>` trên BigQuery.
Mọi thứ riêng của dataset nằm trong `datasets/<tên>/`; lõi `datakit/` dùng chung, KHÔNG thêm tên bảng/cột của
dataset nào vào đó. Ví dụ đầy đủ đã làm xong: `datasets/thelook/` (đọc khi cần mẫu).

## Bắt đầu: đọc trạng thái

1. Nếu `datasets/<tên>/status.md` có rồi: đọc nó, báo người dùng một dòng "đang ở bước N", làm tiếp từ bước chưa
   xong. Không hỏi lại những gì status ghi là đã duyệt.
2. Nếu chưa có: tạo `datasets/<tên>/status.md` theo mẫu cuối file, rồi làm từ bước 1.
3. Sau MỖI bước: cập nhật status.md (đánh dấu ✅, ghi ngày, ghi quyết định người dùng đã chọn kèm lý do).

## Các bước

### 1. Khảo sát nguồn (tự làm, miễn phí)

```
.\.venv\Scripts\python.exe -m datakit profile <tên> --source <project.dataset> [--tables a,b]
```
Đọc `datasets/<tên>/profile.md`. Chỉ dùng metadata + tabledata.list; KHÔNG chạy query. Profile tự che giá trị mẫu
của cột cá nhân nó nhận ra; cột cá nhân nó không nhận ra (vd. tên người trong cột "tên nhà quảng cáo") thì che tay
trong profile.json/md trước khi commit. Đọc kỹ phần "khóa ứng viên" (có cả khóa nhiều cột) và "khóa ngoại ứng viên".

### 2. Viết nháp source.yaml + model.yaml (tự làm) → DỪNG HỎI

Theo `model-guide.md` (cùng thư mục skill này). Kiểm tra bằng:
```
.\.venv\Scripts\python.exe -m datakit check <tên>
```
cho tới khi "Spec hợp lệ" và "Cột và kiểu khớp với nguồn".

Kinh nghiệm: nhiều cột cùng nghĩa khác đơn vị (vd. tiền mỗi nước một loại) → mỗi đơn vị một measure, không cộng;
bảng không có khóa một cột → dùng khóa nhiều cột (`key: [a, b]`); cột mà mẫu cho thấy luôn trống hoặc lệch nhãn →
không nạp, ghi lý do trong comment đầu model.yaml.

Giao agent `model-reviewer` soát bản nháp (truyền tên dataset). Sửa các "lỗi phải sửa" nó báo; gộp "câu hỏi cho
người dùng" của nó vào danh sách hỏi dưới đây.

Rồi hỏi người dùng (AskUserQuestion, tối đa 4 câu một lần; mỗi câu có phương án đề xuất ghi "(Recommended)"),
chỉ những điểm máy không tự quyết được:
- Lấy những bảng nào (bảng nào bỏ và vì sao).
- Mỗi vòng "nhiều đường nối" trong profile: bỏ quan hệ nào.
- Định nghĩa các measure chính có điều kiện (vd. doanh thu có bỏ đơn hủy/hoàn không).
- Mốc thời gian mặc định khi có nhiều cột ngày; phạm vi thời gian (lấy hết hay một khoảng).
- Cột nghi là thông tin cá nhân mà có ích (mặc định KHÔNG nạp; chỉ nạp nếu người dùng đồng ý).
Ghi quyết định vào status.md. Không sang bước 3 khi chưa được duyệt.

### 3. Ước chi phí (tự làm) → DỪNG HỎI nếu có byte tính tiền

```
.\.venv\Scripts\python.exe -m datakit estimate <tên>
```
Bảng không có `where` tải bằng tabledata.list (0 byte tính tiền). Nếu tổng byte tính tiền > 0: báo con số, hỏi rõ
"chạy query tính tiền X GB?". Chưa được đồng ý thì KHÔNG dùng `--execute`. Bảng nguồn > 10 GB hoặc không
partition: nói rõ mỗi lần quét tốn trọn bảng.

### 4. Tải và nạp (tự làm)

```
.\.venv\Scripts\python.exe -m datakit snapshot <tên> [--execute nếu đã được duyệt ở bước 3]
.\.venv\Scripts\python.exe -m datakit load <tên> [--replace khi model đổi cột]
```
Bảng lớn (> 1 triệu dòng) thì chạy snapshot ở nền (`run_in_background`; snapshot chưa in tiến độ, có thể mất
hàng chục phút) và làm tiếp việc khác (viết nháp questions.yaml, reconcile.yaml). Tiến trình nền chết khi phiên
Claude kết thúc: còn sót thư mục `data/datakit/<tên>/<thời điểm>.partial` (không có manifest nên `load` bỏ qua) →
xóa nó rồi chạy lại snapshot. Xong thì kiểm: số dòng = manifest, khóa ngoại mồ côi = 0
(khác 0 thì ghi lại và hỏi người dùng có chấp nhận không), load_log success, đã cấp quyền cho tài khoản chỉ đọc.

### 5. Kiểm dữ liệu sau khi nạp (agent data-auditor)

Giao agent `data-auditor` (truyền tên dataset). Nó chạy SQL CHỈ ĐỌC bằng
`.\.venv\Scripts\python.exe -m datakit sql <tên> "<SELECT...>"` theo checklist (giá trị giữ chỗ theo nhóm, đơn vị
lẫn lộn, thời gian, null, khóa/quan hệ, đối chiếu nội bộ, câu nặng) và trả danh sách phát hiện kèm SQL và đề xuất.
Tự chạy lại SQL của mỗi phát hiện quan trọng trước khi tin. Ghi kết quả vào status.md mục "Đặc điểm dữ liệu".
Tối thiểu phải có:
- Hai bảng có quan hệ mà cùng có cột ngày: lệch nhau bao nhiêu (phân vị 1/50/99%), bao nhiêu % rơi sang tháng khác
  → chọn mốc thời gian, ghi vào `description` của model.
- Ngày ở tương lai, ngày quá sớm bất thường; tỷ lệ null của các dimension chính.
- Mọi ý `(chưa kiểm)` trong `model.yaml` (viết từ profile ở bước 2): chạy SQL, thay bằng số/mốc thật, bỏ nhãn.
  Còn nhãn này thì chưa sang bước 6 (`grep -n "chưa kiểm" datasets/<tên>/model.yaml` phải rỗng).
- Khi bỏ một quan hệ trong vòng: kiểm hai đường cho cùng kết quả (0 dòng lệch) trước khi bỏ hẳn.
- Giá trị giữ chỗ: một nhóm (nước, loại...) mà gần như mọi dòng có cùng một giá trị số → measure vô nghĩa ở nhóm
  đó; thêm `where` cho measure (hỏi người dùng nếu đổi định nghĩa đã duyệt) và ghi vào `description`.
Phát hiện quan trọng thì đưa vào `model.yaml` (description / where / not_available) để chatbot biết; đổi định nghĩa
measure đã duyệt → hỏi người dùng.

### 6. Đối chiếu compiler với SQL viết tay (agent reconcile-writer)

Giao agent `reconcile-writer` viết `datasets/<tên>/reconcile.yaml` (agent không đọc compiler, nên SQL tay độc lập
thật), ít nhất 8 câu phủ: tổng đi lên bảng cha, đếm qua fan-out, lọc ở phía "nhiều", derived, hai entity gốc, nhóm
thời gian + lọc ngày, bucket, count_distinct, entity khóa nhiều cột. Nó chạy:
```
.\.venv\Scripts\python.exe -m datakit reconcile <tên>
```
Lệch thì tìm nguyên nhân: lỗi compiler → sửa trong `datakit/` theo skill `datakit-extend` (tổng quát, kèm unit
test, chạy lại reconcile của MỌI dataset); lỗi SQL tay → sửa SQL tay và ghi lý do. Không sửa SQL tay chỉ để cho khớp.

### 7. Đưa lên LibreChat (tự làm)

- `compose.yaml`: chép khối service `thelook-mcp`, đổi tên service/container, `DATASET`, `MCP_ALLOWED_HOSTS` và cổng
  máy (8002, 8003...); thêm vào `depends_on` của librechat.
- `librechat/librechat.yaml`: thêm tên service vào `mcpSettings.allowedDomains`, thêm mục `mcpServers.<tên>`.
- `scripts/ops/mcp_smoke.py` (`SERVERS`) và bảng service của skill `local-deploy`: thêm server mới với cổng máy.
- Kiểm đủ các file trên: `.\.venv\Scripts\python.exe -m unittest tests.test_repo.test_deploy_config` (báo file nào còn thiếu).
- `docker compose --profile chat up -d --build <service>` rồi `docker restart dac-librechat`; kiểm log LibreChat có
  `[MCP][<tên>] Tools: describe, query, export, records, values`.

### 8. Bộ câu hỏi và đánh giá → báo kết quả

Tùy chọn trước bước này: skill `dataset-discover` tìm kiểu câu người dùng sẽ hỏi mà chatbot chưa trả lời được
(thiếu khai báo model / thiếu khả năng engine) và lấp sau khi người dùng duyệt.


Viết `datasets/<tên>/questions.yaml` (mẫu: thelook): `main` ~15 câu, `holdout` ~6 câu khác kiểu, viết CẢ HAI trước
lần chạy đầu. Phủ: tổng, top N, chuỗi thời gian có lọc ngày, lọc theo giá trị phải tra (values), so sánh 2 nhóm, tỷ
lệ, records, câu hỏi về thứ dữ liệu không có.
```
.\.venv\Scripts\python.exe -m datakit eval <tên> --set main --output data/datakit/eval/<tên>_main_1.json
.\.venv\Scripts\python.exe -m datakit eval <tên> --set holdout --output data/datakit/eval/<tên>_holdout_1.json
```
(tốn token mô hình; cần `librechat/.env.test`). Giao agent `eval-analyst` hai file kết quả để phân loại câu trượt
(tool / dữ liệu / mô hình / bộ chấm). Các lần chấm sau: skill `dataset-eval`. Câu trượt: đọc câu trả lời thật trước
khi kết luận — có thể bộ chấm quá chặt. Sửa ở tool/dữ liệu, KHÔNG thêm câu vào hướng dẫn cho riêng một câu test. Câu holdout đã dùng để sửa thì
chuyển sang main và viết câu holdout mới. Báo người dùng điểm main/holdout và các câu trượt kèm lý do.

### 9. Kết thúc

Cập nhật status.md (mọi bước ✅) và ghi tóm tắt vào `docs/<tuần hiện tại>/progress.md` (tiếng Việt). Viết trang mô tả
`datasets/<tên>/README.md` cho người dùng (mẫu: `datasets/sf_bikeshare/README.md`) và thêm một dòng vào bảng ở
`docs/guides/chatbot.md`. Chạy
`python -m unittest discover -s tests`. Commit trên nhánh làm việc (không commit lên main; hỏi trước khi push).

## Quy tắc luôn giữ

- Chi phí: chỉ metadata, dry run, tabledata.list là miễn phí. Mọi query thật cần người dùng đồng ý, luôn có
  `maximum_bytes_billed`.
- Thông tin cá nhân: mặc định không nạp (không liệt kê cột trong model.yaml). Không gửi dữ liệu ra dịch vụ ngoài.
- Mô hình không viết SQL: chatbot chỉ chọn measure/dimension/filter có trong model.yaml.
- Lõi `datakit/` tổng quát: cần thêm khả năng cho dataset mới thì viết tổng quát + unit test; test
  `test_core_does_not_mention_thelook` phải vẫn qua. Dataset cần thứ engine không có (vd. cột mảng lồng nhau, so
  sánh hai kỳ trong một câu) → dừng, báo người dùng, đề xuất cách làm, không chắp vá.
- Docs, comment, thông báo viết tiếng Việt.
- Luật chi tiết ở `.claude/rules/` (chi phí, cá nhân, lõi datakit, đánh giá); hook `.claude/hooks/guard.py` ép
  những luật kiểm được bằng máy. Bị hook chặn/hỏi thì đó là gate thật: báo người dùng, không lách.

## Mẫu status.md

```markdown
# Trạng thái dataset <tên>

Nguồn: <project.dataset>. Bắt đầu <ngày>.

| Bước | Trạng thái | Ngày | Ghi chú |
|---|---|---|---|
| 1. Khảo sát nguồn | ☐ | | |
| 2. model.yaml (duyệt) | ☐ | | |
| 3. Ước chi phí | ☐ | | |
| 4. Tải và nạp | ☐ | | |
| 5. Kiểm dữ liệu | ☐ | | |
| 6. Đối chiếu (reconcile) | ☐ | | |
| 7. LibreChat | ☐ | | |
| 8. Đánh giá main/holdout | ☐ | | |

## Quyết định đã duyệt

## Đặc điểm dữ liệu

## Việc còn mở
```
