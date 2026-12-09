# Hướng dẫn thêm một dataset mới (chatbot mới) bằng bộ công cụ AI

Dành cho người làm tiếp dự án, có Claude Code mở trong repo này. Từ một dataset công khai trên BigQuery, workflow
dựng xong một chatbot hỏi đáp số liệu trên LibreChat: khảo sát nguồn, viết mô tả dữ liệu, tải về PostgreSQL, kiểm
dữ liệu, đối chiếu số, đưa lên LibreChat, chấm điểm. Bạn chỉ phải trả lời ở vài điểm dừng.

Chi tiết bộ công cụ (skill, agent, rule, hook là gì, vì sao thiết kế vậy): [docs/week06/ai-kit.md](../week06/ai-kit.md).
Ví dụ đã làm xong: `datasets/sf_bikeshare/` (status.md ghi lại từng bước, quyết định, phát hiện).

## 1. Cần có trước

- Hệ thống chạy local đã dựng theo [hướng dẫn cài đặt](install.md): PostgreSQL, Docker `--profile chat`, `.venv`.
- Đăng nhập Google Cloud: `gcloud auth application-default login` (tải dữ liệu bằng `tabledata.list` miễn phí nhưng
  vẫn cần tài khoản). Project trả tiền mặc định `bigquery-learning-513215`; dùng project khác thì đặt
  `DATAKIT_BQ_PROJECT` trong `.env`.
- Tài khoản test LibreChat trong `librechat/.env.test` (`LIBRECHAT_TEST_EMAIL`, `LIBRECHAT_TEST_PASSWORD`) để chấm
  điểm ở bước 8, và key DeepSeek trong `librechat/.env`.
- Chọn dataset: `bigquery-public-data.<tên>`. Hợp nhất: vài bảng có khóa rõ, dưới vài triệu dòng, có cột ngày và cột số.

## 2. Chạy

Trong Claude Code gõ:

```text
/dataset-onboard <tên> <project.dataset>
```

`<tên>` viết thường, số, gạch dưới (vd. `sf_bikeshare`); đó là tên thư mục `datasets/<tên>/`, schema
`ds_<tên>` và MCP server trong LibreChat. Ví dụ:

```text
/dataset-onboard sf_bikeshare bigquery-public-data.san_francisco_bikeshare
```

Đứt giữa chừng (tắt máy, hết phiên): gõ lại `/dataset-onboard <tên>`; Claude đọc `datasets/<tên>/status.md` và làm
tiếp bước chưa xong, không hỏi lại điều đã duyệt.

## 3. Chín bước và những lúc bạn phải trả lời

| Bước | Claude làm | Bạn làm | Thời gian (sf_bikeshare, 1,95 triệu dòng) |
|---|---|---|---|
| 1. Khảo sát nguồn | `datakit profile`: metadata + mẫu, khóa, quan hệ, cột cá nhân | — | 1 phút |
| 2. Nháp model | Viết `source.yaml` + `model.yaml`; agent `model-reviewer` soát | **Trả lời 2–4 câu hỏi** (xem mục 4) | 5 phút |
| 3. Ước chi phí | `datakit estimate` | **Chỉ khi có byte tính tiền**: đồng ý hoặc không | vài giây |
| 4. Tải và nạp | `snapshot` (chạy nền nếu bảng lớn) + `load`; kiểm số dòng, mồ côi, quyền | — | 5 + 2 phút |
| 5. Kiểm dữ liệu | Agent `data-auditor` chạy SQL chỉ đọc, tìm điểm bất thường; đưa phát hiện vào mô tả | Chỉ khi phát hiện đòi đổi định nghĩa đã duyệt | 3 phút |
| 6. Đối chiếu | Agent `reconcile-writer` viết SQL tay độc lập, so với số chatbot tính | — | 2 phút |
| 7. LibreChat | Thêm service vào `compose.yaml`, server vào `librechat.yaml`, build, kiểm log | — | 2 phút |
| 8. Chấm điểm | Viết `questions.yaml` (main ~15, holdout ~6), chạy qua LibreChat, phân tích câu trượt | Đọc điểm | 5–10 phút (tốn token DeepSeek) |
| 9. Kết thúc | Cập nhật status, progress, chạy test, commit trên nhánh | **Đồng ý push** nếu muốn | 1 phút |

## 4. Trả lời câu hỏi ở bước 2 thế nào

Claude chỉ hỏi những điều là quyết định nghiệp vụ, mỗi câu có một phương án ghi "(Recommended)". Thường gặp:

- **Lấy bảng nào**: bỏ bảng rỗng, bảng ảnh chụp tức thời, bảng lỗi cột. Giữ bảng cho câu hỏi người dùng hay hỏi.
- **Định nghĩa thước đo**: vd. doanh thu có bỏ đơn hủy/hoàn không; thời lượng có bỏ chuyến dài bất thường không.
  Câu trả lời của bạn được ghi vào `status.md` mục "Quyết định đã duyệt" để giải thích về sau.
- **Cột nhạy cảm**: mặc định KHÔNG nạp tên người, email, địa chỉ, tọa độ, năm sinh... Chỉ nạp khi thật cần và có lý do.
- **Hai cột cùng nghĩa / mốc thời gian mặc định**: chọn cách đơn giản trước; cách cần sửa engine để "làm sau".

Không chắc thì chọn phương án đề xuất; mọi quyết định sửa lại được (sửa `model.yaml`, nạp lại).

## 5. Những gì được tạo ra

| File | Nội dung |
|---|---|
| `datasets/<tên>/profile.md`, `profile.json` | Kết quả khảo sát nguồn (giá trị mẫu cột cá nhân đã che) |
| `datasets/<tên>/source.yaml` | Lấy bảng nào từ BigQuery |
| `datasets/<tên>/model.yaml` | Mô tả dữ liệu cho chatbot: thực thể, quan hệ, thước đo, chiều, thứ không có, từ đồng nghĩa |
| `datasets/<tên>/status.md` | Trạng thái 9 bước, quyết định đã duyệt, đặc điểm dữ liệu, việc còn mở |
| `datasets/<tên>/reconcile.yaml` | Câu hỏi + SQL viết tay để đối chiếu |
| `datasets/<tên>/questions.yaml` | Bộ câu hỏi chấm điểm main/holdout |
| `compose.yaml`, `librechat/librechat.yaml` | Service `<tên>-mcp` (cổng máy 8001, 8002, ... tiếp theo), MCP server `<tên>` |
| `data/datakit/<tên>/<thời điểm>/` | Snapshot Parquet (không commit) |

Sau đó viết trang mô tả `datasets/<tên>/README.md` cho người dùng (mẫu: `datasets/sf_bikeshare/README.md`) và thêm một
dòng vào bảng ở [hướng dẫn dùng chatbot](chatbot.md).

## 6. Luật an toàn (máy tự ép)

- **Chi phí**: chỉ metadata, dry run, `tabledata.list` là miễn phí. Lệnh có `--execute` hoặc `bq query` luôn hiện hộp
  hỏi duyệt (hook `guard.py`); duyệt một lần không có nghĩa là duyệt mãi.
- **Bí mật**: không đưa `.env` vào git (hook chặn); sửa `.env` phải duyệt.
- **Lõi chung**: `datakit/` không được chứa tên bảng/cột của dataset nào (test tự chạy sau mỗi lần sửa).
- **Chấm điểm trung thực**: không sửa mô tả/tool dựa trên một câu holdout; câu holdout đã dùng để sửa thì chuyển
  sang main và viết câu mới.

Hộp hỏi duyệt hiện ra là gate thật: đọc lệnh, đồng ý hoặc từ chối; đừng tắt hook.

## 7. Khi dataset cần thứ engine chưa có

Claude dừng và báo (vd. "cần so sánh hai kỳ", "cần ghép hai cột thành một chiều"), kèm cách làm đề xuất.
Muốn làm: `/datakit-extend <mô tả>` — viết tổng quát trong `datakit/`, kèm unit test, đối chiếu lại MỌI dataset.
Không muốn: ghi vào `not_available` của model để chatbot nói rõ là không có.

## 8. Sau khi xong

- Tìm câu người dùng sẽ hỏi mà chatbot chưa trả lời được: `/dataset-discover <tên>`. Một agent viết ~30 câu chỉ
  từ profile nguồn, Claude thử từng câu với tool thật, xếp loại và đề xuất; khả năng engine mới chỉ làm khi bạn duyệt.
- Chấm lại sau khi sửa: `/dataset-eval <tên>`.
- Build lại sau khi sửa `model.yaml` (image MCP chép `datasets/` lúc build): `/local-deploy <tên>-mcp`.
- Chatbot trả lời kém, muốn thử mô hình khác: `/librechat-tune <vấn đề>`.
- Hệ thống trục trặc: agent `stack-doctor` (gõ "LibreChat không thấy tool của <tên>").

## 9. Lỗi thường gặp

| Lỗi | Cách xử lý |
|---|---|
| `DefaultCredentialsError` khi profile/snapshot | `gcloud auth application-default login` |
| Snapshot bị ngắt, còn thư mục `data/datakit/<tên>/<thời điểm>.partial` | Xóa thư mục `.partial` rồi chạy lại snapshot (chưa tự làm tiếp được) |
| `datakit check` báo cột/kiểu không khớp nguồn | Sửa `model.yaml` theo `profile.md`; kiểu DATETIME/GEOGRAPHY/mảng chưa hỗ trợ |
| Load báo khóa trùng | Khóa trong `model.yaml` không duy nhất: chọn khóa khác hoặc khóa nhiều cột `key: [a, b]` |
| Eval báo `401 jwt expired` ở các câu cuối | Lỗi script (phiên đăng nhập hết hạn), chạy lại các câu đó bằng `--only` |
| LibreChat không thấy server mới | `docker restart dac-librechat`; kiểm log có `[MCP][<tên>] Tools: ...` |
