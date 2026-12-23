---
name: librechat-tune
description: Cải tiến chatbot trên LibreChat (chọn mô hình, cấu hình librechat.yaml, giới hạn bước, hướng dẫn server MCP) và chứng minh bằng số đo trước/sau trên bộ câu hỏi. Dùng khi người dùng muốn "chatbot trả lời tốt hơn", "thử mô hình khác", "LibreChat chậm/gọi tool vòng vòng", hoặc gõ /librechat-tune <vấn đề>.
---

# Cải tiến chatbot trên LibreChat (đo được)

Luật: `.claude/rules/eval-integrity.md` (holdout chỉ để đo; sửa tổng quát, không vá cho một câu).
Mỗi lần chạy bộ câu hỏi tốn token mô hình → nói trước với người dùng số câu sẽ chạy.

## Những gì chỉnh được (từ rẻ tới đắt)

| Chỗ chỉnh | File | Cần deploy gì |
|---|---|---|
| Mô hình/endpoint, `titleModel` | `librechat/librechat.yaml` (`endpoints.custom`) | restart LibreChat |
| Số bước tối đa của agent (chống gọi tool vòng vòng) | `endpoints.agents.recursionLimit` | restart LibreChat |
| Timeout gọi MCP, đưa hướng dẫn server vào prompt | `mcpServers.<tên>.timeout`, `serverInstructions` | restart LibreChat |
| Hướng dẫn chung của server | `ads/mcp_server/instructions.py`, `datakit/instructions.py` (+ `model.yaml`: synonyms, description) | build MCP + restart |
| Tool (tham số, notes, lỗi) | skill `mcp-tool` | build MCP + restart |

## 1. Đo mốc trước khi sửa

- Ads: `.\.venv\Scripts\python.exe -m scripts.ads.eval_chatbot --set main --output data/librechat_test/<ngày>_before.json`
- datakit: `.\.venv\Scripts\python.exe -m datakit eval <tên> --set main --output data/datakit/eval/<tên>_main_<n>.json`
- Cần profile `chat` đang chạy và tài khoản test (`librechat/.env.test`). Lấy kết quả gần nhất nếu chưa đổi gì từ đó.

## 2. Chẩn đoán từ kết quả, không đoán

Giao agent `eval-analyst` (datakit) hoặc tự đọc file kết quả (ads): câu trượt do tool / dữ liệu / mô hình / bộ chấm?
Chỉ chỉnh LibreChat khi lỗi thuộc mô hình/cấu hình (vd. mô hình không gọi tool, gọi > 7 lượt, hết thời gian).
Lỗi tool → skill `mcp-tool`.

## 3. Sửa một thứ mỗi lần

Một thay đổi → deploy (skill `local-deploy`) → đo lại cùng bộ câu. Nhiều thay đổi một lúc thì không biết cái nào có
tác dụng. So mô hình: chạy cùng bộ với `--model`/`--provider` khác, giữ nguyên mọi thứ còn lại.

## 4. Xác nhận trên holdout

Main tăng → chạy `--set holdout` một lần. Holdout không tăng (hoặc giảm) → có thể đang "học tủ" bộ main; xem lại.

## 5. Ghi lại

Bảng trước/sau (main, holdout, thời gian trung bình, số lượt gọi tool) trong `docs/<tuần>/progress.md`, kèm cấu hình
đã đổi và lý do. Thay đổi không giúp gì → hoàn lại và vẫn ghi (kết quả âm cũng là kết quả).
