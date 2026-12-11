# BÁO CÁO TUẦN 6

Chat app hỏi đáp dữ liệu quảng cáo bằng LLM tool calling và MCP

Lê Đức Chính | Ngày 11/12/2026

---

Tuần 6 đã hoàn thành: bộ công cụ `datakit` dựng chatbot hỏi đáp số liệu cho một dataset bất kỳ chỉ từ một file
YAML, chạy thật trên 3 dataset BigQuery; và bộ công cụ AI (skills, agents, rules, hook) cho mọi phần việc của dự án.

## 1. `datakit`: từ một file YAML ra một chatbot

```text
BigQuery → Parquet snapshot → PostgreSQL (schema ds_<tên>) → compiler SQL → 4 tool MCP → LibreChat
                                         ↑                         ↑
                           datasets/<tên>/model.yaml + source.yaml (mô tả dataset)
```

- Mỗi dataset chỉ có `model.yaml` (bảng, quan hệ, measure, dimension) và `source.yaml` (bảng nguồn). Code lõi
  `datakit/` không chứa tên bảng/cột của dataset nào (có test kiểm, hook tự chạy test này mỗi lần sửa lõi).
- Mô hình không viết SQL: chỉ chọn measure × nhóm × bộ lọc có trong YAML; compiler sinh SQL, giá trị đi qua tham số.
- 4 tool chung: `describe` (dataset có gì), `query` (số liệu), `records` (xem từng dòng), `values` (giá trị của một chiều).
- Giữ bài học từ ads: không trả `share_percent` khi một dòng có thể nằm ở nhiều nhóm (join phía "nhiều"), phân trang,
  timeout, tài khoản chỉ đọc.
- Tải bảng không có điều kiện lọc bằng `tabledata.list` (không tạo query job) → cả 3 dataset tốn **0 byte** tính tiền.
- Mỗi lần nạp kiểm khóa trùng/NULL, đếm khóa ngoại "mồ côi", ghi `load_log`; nạp lại (upsert) cho cùng số dòng.

## 2. Ba dataset đã chạy

| Dataset | Dữ liệu | Đặc điểm khó | Đối chiếu SQL tay | Eval main / holdout |
|---|---|---|---|---|
| `thelook_ecommerce` | 7 bảng, 125 nghìn đơn, 2,4 triệu lượt web | join nhiều tầng, lợi nhuận = doanh thu − giá vốn | 17/17 khớp | 15/15 · 6/6 |
| `google_political_ads` | 4 bảng, 1,64 triệu quảng cáo | khóa nhiều cột, nhiều tiền tệ (không cộng lẫn), chi tiêu là khoảng | 13/13 khớp | 17/17 · 6/6 |
| `san_francisco_bikeshare` | 3 bảng, 1,95 triệu chuyến | hai thời kỳ ghi dữ liệu, mã trạm bị dùng lại | 17/17 khớp | 16/16 · 6/6 |

- **Đối chiếu:** câu SQL viết tay độc lập với compiler (agent `reconcile-writer` bị cấm đọc compiler), so từng số.
- **Eval** qua LibreChat, mô hình `deepseek-flash`, chấm lại ngày 10/12. Holdout viết trước lần chạy đầu và chỉ dùng
  để đo, không dùng để sửa. Bộ chấm kiểm cả tham số gọi tool lẫn số trong câu trả lời (so với SQL tính đáp án).
- Thời gian trả lời trung bình 4–11 giây/câu.
- Dataset 3 dựng trong một phiên Claude Code mới chỉ bằng lệnh `/dataset-onboard`; tôi chỉ trả lời 4 câu ở điểm dừng
  duyệt model, không phải hướng dẫn tay lần nào.

## 3. Mở rộng engine theo nhu cầu thật

Mỗi khả năng mới xuất phát từ câu hỏi chatbot trả lời sai/không được, viết **chung** cho mọi dataset (không code
riêng), có test, chạy lại đối chiếu cả 3 dataset; model cũ không phải sửa.

| Khả năng | Xuất phát từ | Kết quả |
|---|---|---|
| Khóa nhiều cột | political_ads (chi tiêu theo tuần × nhà quảng cáo) | spec, nạp, compiler, tool đều hỗ trợ |
| `scope` của measure | mô hình lọc thừa "nước = Mỹ" vào chi tiêu USD | bỏ bộ lọc thừa: 21,6 s → 0,1 s; đối chiếu bắt được 3 khai báo sai |
| Giờ trong ngày, thứ trong tuần | sf_bikeshare: "giờ cao điểm?" trả lời "không có" | đỉnh 8h và 17h; bật cho cả thelook |
| Xếp hạng khi nhóm 2 chiều | "tuyến phổ biến nhất" trả sai ý (sắp theo tên trạm) | `rank: overall`, `per_group: N`; trả lời thêm 4 câu ở 2 dataset kia |
| Trung vị / phân vị | 6 câu ở cả 3 dataset; trung bình bị giá trị cực lớn kéo lệch | trung vị chuyến xe 9,05 phút (trung bình 16,8) |

Cách tìm nhu cầu là skill `dataset-discover`: agent `user-questions` đóng vai người dùng, viết 30 câu chỉ từ mô tả
nguồn (không biết tool làm được gì) → gọi thật tool (không tốn token mô hình) → xếp loại: trả lời được / thiếu khai
báo model / thiếu engine / dữ liệu không có → người dùng duyệt rồi mới mở rộng engine.

| Dataset (30 câu) | Trả lời được | Mô hình phải tự tính | Thiếu khai báo model | Thiếu engine | Dữ liệu không có |
|---|---|---|---|---|---|
| sf_bikeshare | 13 → 16 | 6 → 6 | 0 → 0 | 8 → 4 | 3 → 4 |
| thelook | 12 → 13 | 9 → 10 | 2 → 0 | 5 → 5 | 2 → 2 |
| political_ads | 10 → 13 | 7 → 7 | 2 → 0 | 5 → 4 | 6 → 6 |

(Lúc chạy discover → sau khi sửa model, thêm xếp hạng và trung vị/phân vị. 4 câu "thiếu khai báo" và 4 câu "thiếu
engine" đã trả lời được; 1 câu sf chuyển từ "thiếu engine" sang "dữ liệu không có". Số đếm bằng
`scripts/discovery_count.py`, có test so với bảng từng câu.)

## 4. Bộ công cụ AI cho mọi phần việc

| Phần việc | Skill (quy trình) | Agent (người kiểm độc lập) | Rule / hook (luật) |
|---|---|---|---|
| Crawl dữ liệu ads | `crawl-data` | — | `cost-safety`; hook hỏi duyệt query tính tiền |
| Dựng chatbot cho dataset mới | `dataset-onboard` | `model-reviewer`, `data-auditor`, `reconcile-writer` | `privacy`, `datakit-core` |
| Tìm câu chưa trả lời được | `dataset-discover` → `datakit-extend` | `user-questions` | `datakit-core`, `eval-integrity` |
| Viết/sửa tool MCP | `mcp-tool`, `datakit-extend` | `mcp-tester` | hook hỏi khi sửa code ads, tự chạy test sau khi sửa lõi |
| Cải tiến chatbot trên LibreChat | `librechat-tune`, `dataset-eval` | `eval-analyst` | `eval-integrity` |
| Deploy và test local (Docker) | `local-deploy` | `stack-doctor` | `docker-local`; hook hỏi trước khi xóa volume |

Tổng: 8 skill, 7 agent, 5 rule, 1 hook. Rule giải thích lý do (vd. holdout chỉ để đo); hook ép bằng máy những điều
kiểm được và hậu quả lớn nếu quên (query tính tiền, đưa `.env` vào git).

Bằng chứng đã dùng thật (agent kiểm trên đáp án biết trước, rồi tìm thêm lỗi mà unit test và eval không bắt):

- `data-auditor`: tìm đúng giá trị giữ chỗ trong khoảng chi tiêu, thêm 11 phát hiện, vd. tuần bắt đầu Chủ nhật bị gắn
  nhãn thứ Hai → đã sửa engine.
- `eval-analyst`: phát hiện một câu được chấm ĐẠT nhưng trả lời sai ngày, và một lỗi compiler khi trộn ≥ 3 bảng gốc
  → đã sửa kèm test.
- `model-reviewer`: phát hiện file profile đã commit còn tên người thật → đã che.
- `mcp-tester`: 3 lỗi tool thật (vd. lọc trùng scope vẫn hiện các nước khác với số 0) → đã sửa, deploy lại.
- Hook: đã chặn thật một lệnh trong lúc làm (báo nhầm → sửa + test hồi quy).

Chạy thật cũng lộ 8 lỗi của chính bộ công cụ (issue #34): 6 đã sửa, vd. thêm dataset phải sửa tay 4 file cấu hình →
test CI báo file thiếu; script gọi thẳng API BigQuery không đặt trần byte (hook không thấy) → test quét code báo;
đếm tay sai số câu theo loại → script đếm + test. 2 còn mở: tự nhận ra và che tên người trong profile, chặn hẳn agent
`user-questions` đọc file model.

Kiểm thử: 318 unit test (CI chạy mỗi PR), không cần database, BigQuery hay khóa API.

## 5. Giới hạn còn lại

- Chưa có: so sánh hai kỳ (% thay đổi, hiện mô hình tự tính), cohort / khách quay lại, phân vị hai tầng (trung vị
  của tổng theo nhà quảng cáo) (issue #32).
- political_ads: vài câu nặng (chi tiêu USD theo định dạng) gần giới hạn thời gian khi máy bận.
- Eval mỗi bộ chỉ 15–17 câu main + 6 câu holdout, một mô hình; chưa so sánh nhiều mô hình.
