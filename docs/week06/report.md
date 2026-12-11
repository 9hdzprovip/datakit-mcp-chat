# BÁO CÁO TUẦN 6

Chat app hỏi đáp dữ liệu quảng cáo bằng LLM tool calling và MCP

Lê Đức Chính | Ngày 11/12/2026

---

Tuần 6 đã hoàn thành: bộ công cụ AI (skills, agents, rules, hook) cho mọi phần việc của dự án, và dùng nó dựng
chatbot hỏi đáp số liệu cho 3 dataset BigQuery mới chỉ bằng file mô tả YAML, không viết code riêng cho dataset nào.

## 1. Bộ công cụ AI

| Thành phần | Số | Vai trò |
|---|---|---|
| Skill | 8 | Quy trình từng bước cho một loại việc, gọi bằng lệnh (vd. `/dataset-onboard thelook`); dừng hỏi người dùng ở các điểm cần quyết định |
| Agent | 7 | "Người kiểm độc lập": chỉ đọc đúng phần được giao, tìm lỗi mà người làm dễ bỏ qua |
| Rule | 5 | Luật bằng lời, có lý do: chi phí BigQuery, dữ liệu cá nhân, lõi dùng chung, tính trung thực của eval, Docker |
| Hook | 1 | Luật ép bằng máy: hỏi duyệt query tính tiền và xóa volume, chặn đưa `.env` vào git, tự chạy test sau khi sửa lõi |

## 2. Luồng chính: dựng chatbot cho một dataset mới

Gõ `/dataset-onboard <tên> <bảng BigQuery>`; skill ghi lại đang ở bước nào nên có thể làm tiếp ở phiên khác.
(Agent/skill kiểm từng bước trong ngoặc; ✋ = dừng chờ người duyệt.)

```text
1. Profile nguồn → 2. Viết model.yaml ✋ → 3. Tải + nạp → 4. Kiểm dữ liệu → 5. Đối chiếu số
   (miễn phí)        (model-reviewer)       (0 byte)       (data-auditor)     (reconcile-writer)
                                                                                    ↓
   Chatbot trên  ←đạt— 7. Eval LibreChat ✋ ← 6. Deploy
   LibreChat             (eval-analyst)        (local-deploy, stack-doctor)
                              ↓
                   8. Tìm câu chưa trả lời được ✋ → 9. Mở rộng model.yaml / lõi → lặp lại 5–7
                      (dataset-discover)               (datakit-extend)
```

- **Mô hình không viết SQL:** chỉ chọn số đo, chiều, bộ lọc có trong `model.yaml`; code lõi sinh SQL. Code lõi không
  chứa tên bảng/cột của dataset nào (có test kiểm).
- **Số liệu được kiểm 2 lần độc lập:** đối chiếu với SQL viết tay (agent viết SQL không được đọc code lõi), rồi eval
  qua LibreChat có bộ holdout chỉ dùng để đo, không dùng để sửa.
- **Cải tiến theo nhu cầu thật:** agent đóng vai người dùng tự đặt câu hỏi; câu chưa trả lời được thì sửa
  `model.yaml` hoặc thêm khả năng chung cho mọi dataset.

## 3. Các skill cho phần việc khác

| Phần việc | Skill / agent | Làm gì |
|---|---|---|
| Crawl dữ liệu ads | `crawl-data` | pilot, dry run, snapshot, nạp, đối chiếu; dừng trước mọi bước tính tiền |
| Thêm/sửa tool MCP | `mcp-tool`, *mcp-tester* | thiết kế tham số, SQL, test, đo thời gian, gọi thử thật |
| Cải tiến chatbot | `librechat-tune` | đổi mô hình/cấu hình từng thứ một, đo trước và sau |
| Deploy local | `local-deploy`, *stack-doctor* | build lại đúng service, 4 phép kiểm; lỗi thì agent đọc log chẩn đoán |

## 4. Kết quả đạt được

| Dataset | Dữ liệu | Đối chiếu SQL tay | Eval main / holdout |
|---|---|---|---|
| `thelook_ecommerce` | bán hàng online: 7 bảng, 125 nghìn đơn, 2,4 triệu lượt web | 20/20 khớp | 14/15 · 6/6 |
| `google_political_ads` | quảng cáo chính trị: 4 bảng, 1,64 triệu quảng cáo, nhiều tiền tệ | 13/13 khớp | 17/17 · 6/6 |
| `san_francisco_bikeshare` | xe đạp công cộng: 3 bảng, 1,95 triệu chuyến | 17/17 khớp | 16/16 · 6/6 |

- **Dataset thứ 3 dựng hoàn toàn bằng `/dataset-onboard`** trong một phiên mới; tôi chỉ trả lời 4 câu ở điểm duyệt
  model. Tải dữ liệu cả 3 dataset tốn 0 byte BigQuery.
- **Chatbot trả lời được nhiều hơn nhờ luồng tìm câu thiếu:** trên 30 câu tự sinh mỗi dataset, số câu trả lời thẳng
  được tăng từ 13/12/10 lên 16/16/13 (sf_bikeshare / thelook / political_ads). Khả năng thêm vào lõi, dùng chung
  cho mọi dataset: giờ trong ngày và thứ trong tuần, xếp hạng khi nhóm 2 chiều, trung vị/phân vị.
- **Các agent kiểm tra tìm ra 6 lỗi mà test thông thường bỏ sót, đã sửa hết.** Ví dụ: số liệu theo tuần ghi sai
  ngày đầu tuần (dữ liệu tính tuần từ Chủ nhật nhưng chatbot ghi thứ Hai); một câu trả lời được chấm "đúng" nhưng
  thực ra sai ngày; một file đã đưa lên git còn tên người thật.
- **Bản thân bộ công cụ cũng được kiểm tra khi dùng thật.** Dùng nó làm dataset thứ 3 lộ ra 8 chỗ chưa tốt
  (issue #34), đã sửa 6. Ví dụ: trước đây chỉ chặn được lệnh tốn tiền khi gõ đúng một số cú pháp; nay có kiểm tra
  tự động để không đoạn code nào chạy truy vấn BigQuery mà thiếu giới hạn chi phí.
- 318 unit test chạy trên CI mỗi PR, không cần database, BigQuery hay khóa API.

## 5. Giới hạn còn lại

- Chưa có: so sánh hai kỳ (% thay đổi, hiện mô hình tự tính), cohort / khách quay lại.
- Bộ eval nhỏ (15–17 câu main + 6 holdout mỗi dataset), một mô hình; thelook có 1 câu mô hình lúc đúng lúc sai
  (đúng 2/3 lần chạy).
- Còn 2 lỗi của bộ công cụ chưa ép được bằng máy: tự nhận ra tên người trong profile, chặn hẳn agent đóng vai người
  dùng đọc file model.
