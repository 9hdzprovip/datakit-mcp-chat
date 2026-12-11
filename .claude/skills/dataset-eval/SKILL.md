---
name: dataset-eval
description: Chạy và phân tích bộ câu hỏi đánh giá chatbot datakit của một dataset (main + holdout) qua LibreChat, phân loại câu trượt, sửa tổng quát, xoay vòng holdout. Dùng khi người dùng muốn "chấm lại chatbot X", "eval dataset X", sau khi sửa tool/model.yaml, hoặc gõ /dataset-eval <tên>.
---

# Đánh giá chatbot của một dataset

Đầu vào: `<tên>` (đã qua bước 7 của /dataset-onboard: MCP chạy, LibreChat thấy tool). Luật: `.claude/rules/eval-integrity.md`.
Mỗi lần chạy tốn token mô hình (cần `librechat/.env.test`); báo người dùng trước khi chạy lại cả bộ nhiều lần.

## 1. Chuẩn bị

- `datasets/<tên>/questions.yaml` có `main` (~15) và `holdout` (~6). Chưa có thì viết CẢ HAI trước lần chạy đầu
  (phủ: tổng, top N, chuỗi thời gian có lọc ngày, lọc theo giá trị phải tra, so sánh 2 nhóm, tỷ lệ, records, câu
  hỏi về thứ dữ liệu không có). Số kỳ vọng lấy bằng `python -m datakit sql <tên> "..."`, không lấy từ chatbot.
- Container đang chạy code mới nhất: `docker compose --profile chat up -d --build <service>` nếu vừa sửa `datakit/`.
- Số lần chạy trước: đếm file `data/datakit/eval/<tên>_<set>_<n>.json`, lần này là n+1.

## 2. Chạy

```
.\.venv\Scripts\python.exe -m datakit eval <tên> --set main --output data/datakit/eval/<tên>_main_<n>.json
.\.venv\Scripts\python.exe -m datakit eval <tên> --set holdout --output data/datakit/eval/<tên>_holdout_<n>.json
```
Chỉ chạy lại vài câu: `--only M03,M07` (ghi file riêng, không ghi đè lần chạy đủ).
Đo độ ổn định (mô hình không tất định, một lần chạy 15/15 chưa nói được nhiều): `--repeat 3` chạy cả bộ 3 lần, in tỷ
lệ đạt và các câu lúc đạt lúc trượt; mỗi dòng trong file kết quả có `run`. Báo số này (vd. 44/45) thay cho điểm một lần.

## 3. Phân tích (agent eval-analyst)

Giao agent `eval-analyst` hai file kết quả. Nhận lại: bảng từng câu + vấn đề đã gom + đề xuất sửa. Tự xem lại ít
nhất một câu trong mỗi vấn đề (đọc câu trả lời thật) trước khi tin phân loại.

## 4. Sửa (→ DỪNG HỎI trước khi sửa)

Báo người dùng: điểm main/holdout, các vấn đề, đề xuất. Người dùng chọn sửa cái nào. Thứ tự ưu tiên:
- **tool** (`datakit/tools.py`, `compiler.py`...): theo skill `datakit-extend` (tổng quát + test + reconcile mọi
  dataset).
- **model.yaml** (mô tả, where, not_available): chỉ ghi điều đúng về dữ liệu, không viết câu trả lời mẫu cho câu
  test.
- **bộ chấm** (`datakit/evaluate.py`): ghi điểm trước và sau khi sửa.
- **mô hình** chọn sai mà tool/dữ liệu đúng: không sửa bằng prompt riêng cho câu đó; ghi vào "Việc còn mở".

## 5. Chạy lại và xoay vòng holdout

- Sau khi sửa: chạy lại main (và các câu bị ảnh hưởng). Holdout chỉ chạy lại để ĐO, không dùng để sửa tiếp.
- Câu holdout đã được dùng để phân tích/sửa → chuyển sang `main`, viết câu holdout mới cùng kiểu (khác giá trị,
  khác cách hỏi). Ghi việc xoay vòng vào `status.md`.

### Viết câu holdout mới (đề và đáp án độc lập với chatbot)

Phiên chính đã đọc `model.yaml` và compiler nên câu nó tự viết dễ "vừa vặn" với tool. Tách ba vai:

1. **Đề**: agent `user-questions` ("viết 20 câu hỏi cho <tên>, ghi vào `data/datakit/eval_drafts/<tên>_questions.json`").
   Không dùng file `data/datakit/discover/`: câu ở đó đã dùng để tìm và sửa lỗ hổng.
2. **Chọn câu**: phiên chính chọn K câu (thường 6) theo độ đa dạng kiểu (`kind`), bỏ câu trùng ý với `questions.yaml`.
   KHÔNG chọn theo "chatbot có trả lời được không"; giữ ít nhất 1 câu về thứ dữ liệu không có.
3. **Đáp án**: agent `eval-writer` ("viết đáp án cho <tên>, câu ở <file đã lọc>") → `answer_sql` chạy thử trên dữ liệu
   thật, hoặc `answer_has` cho câu dữ liệu không có. Giả định nghĩa nghiệp vụ chưa chốt → hỏi người dùng.
4. **Đường gọi tool** (`expect`): phiên chính viết, vì phải biết `model.yaml`. Viết TRƯỚC khi chạy chatbot; nhận mọi
   cách gọi đúng nghĩa (`any:`). Sau khi đã chạy thì không nới `expect` cho vừa câu trả lời.
5. Thêm vào `holdout` kèm comment nguồn (`# sinh <ngày>: user-questions + eval-writer`), chạy
   `datakit eval <tên> --set holdout --only <mã mới>` để đo. Câu trượt phân tích như bước 3, nhưng không sửa theo câu
   holdout (luật eval-integrity).

## 6. Ghi lại

`datasets/<tên>/status.md` mục bước 8: lần chạy n, điểm main/holdout, câu trượt + nhóm lỗi, đã sửa gì, điểm trước
và sau. Tóm tắt vào `docs/<tuần>/progress.md`.
