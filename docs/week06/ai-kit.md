# Bộ công cụ AI: từ một dataset mới tới một chatbot

Mục tiêu (mentor, tuần 6): xây skills, agents, workflows, rules để từ một dataset BigQuery khác dựng được một chatbot
hỏi đáp số liệu mới (MCP + LibreChat) với ít hướng dẫn tay nhất. Nguyên tắc: thứ gì thiết kế ra cũng phải được
chứng minh là dùng được trên việc thật, không chỉ viết ra.

## Tổng quan

```text
người dùng: /dataset-onboard <tên> <project.dataset>
  │
  ├─ skill dataset-onboard (workflow 9 bước, trạng thái trong datasets/<tên>/status.md)
  │    1 profile ──► 2 nháp model.yaml ──► [agent model-reviewer] ──► DỪNG HỎI người dùng
  │    3 estimate ──► DỪNG HỎI nếu tính tiền
  │    4 snapshot + load
  │    5 [agent data-auditor] (SQL chỉ đọc: python -m datakit sql)
  │    6 [agent reconcile-writer] (SQL tay độc lập với compiler)
  │    7 compose + LibreChat
  │    8 questions.yaml + eval ──► [agent eval-analyst] ──► báo kết quả
  │
  ├─ skill datakit-extend   (dataset cần thứ engine chưa có: viết tổng quát + test + reconcile mọi dataset)
  ├─ skill dataset-eval     (chấm lại, phân tích, xoay vòng holdout)
  │
  ├─ rules (.claude/rules/*.md): luật bằng chữ, nạp khi làm việc ở file liên quan
  └─ hook  (.claude/hooks/guard.py): ép bằng máy những luật kiểm được
```

| Loại | Là gì | Khi nào dùng |
|---|---|---|
| Skill | quy trình nhiều bước, Claude đọc và làm theo trong phiên chính | việc lặp lại có thứ tự: dựng dataset, mở rộng engine, chấm |
| Agent | một phiên con có system prompt và bộ tool riêng, trả về báo cáo | việc cần góc nhìn độc lập hoặc đọc nhiều mà phiên chính chỉ cần kết luận |
| Rule | luật bằng chữ, giải thích VÌ SAO | điều cần phán đoán (định nghĩa nghiệp vụ là của người dùng, không sửa prompt cho một câu test) |
| Hook | script chạy trước/sau mỗi lời gọi tool, có thể chặn | điều kiểm được bằng máy và hậu quả lớn nếu quên (query tính tiền, lộ khóa bí mật) |

Rule và hook bổ sung nhau: rule nói lý do và bao cả trường hợp máy không kiểm được; hook bảo đảm trường hợp kiểm
được không bao giờ bị quên, kể cả khi mô hình đọc sót rule.

## Skills

| Skill | Nội dung | Bằng chứng dùng được |
|---|---|---|
| `dataset-onboard` | 9 bước, 3 điểm dừng hỏi (duyệt model, query tính tiền, kết quả eval), trạng thái lưu để làm tiếp phiên sau | dataset 2 `political_ads` dựng từ đầu bằng skill: 4 bảng, 2 triệu dòng, reconcile 10/10, main 13/15, holdout 5/6; 8 chỗ skill phải sửa được ghi lại và đã đưa vào skill (bên dưới) |
| `datakit-extend` | thiết kế tổng quát → test trước → check + reconcile MỌI dataset → ghi lại | quy trình này là cách đã làm khóa nhiều cột cho political_ads (spec/load/compiler/tools + test, thelook reconcile vẫn 10/10) |
| `dataset-eval` | chạy main/holdout, agent eval-analyst phân loại, sửa theo thứ tự tool > model > bộ chấm, xoay vòng holdout | dùng các bước của thelook (sửa tool M10, sửa bộ chấm H05 ghi điểm trước/sau) và political_ads lần 1 |

Bài học từ dataset 2 đã đưa vào `dataset-onboard`: che tay cột cá nhân profile không nhận ra; mỗi đơn vị/tiền tệ
một measure; khóa nhiều cột; snapshot bảng lớn chạy nền; kiểm giá trị giữ chỗ theo nhóm ở bước 5; gọi agent ở bước
2, 5, 6, 8.

## Agents (`.claude/agents/`)

| Agent | Bước | Tool | Vì sao là agent riêng |
|---|---|---|---|
| `model-reviewer` | 2 | đọc + `datakit check` | người viết nháp model khó tự thấy lỗi của mình; soát độc lập theo checklist (cá nhân, cộng lẫn đơn vị, quan hệ, mô tả) |
| `data-auditor` | 5 | đọc + `datakit sql` (chỉ đọc) | chạy hàng chục câu SQL; phiên chính chỉ cần danh sách phát hiện |
| `reconcile-writer` | 6 | đọc + ghi reconcile.yaml + `datakit reconcile` | bị CẤM đọc compiler → SQL tay độc lập thật (phiên chính đã đọc compiler nên không độc lập được) |
| `eval-analyst` | 8 | đọc + `datakit sql` | đọc JSON kết quả lớn, kiểm số, phân loại lỗi, gom nguyên nhân |

Agent chỉ đọc (trừ reconcile-writer ghi đúng một file). Lệnh `python -m datakit sql` mở phiên PostgreSQL
`default_transaction_read_only=on` + `statement_timeout` + `search_path=ds_<tên>`: thử `DELETE` bị PostgreSQL từ
chối ("cannot execute DELETE in a read-only transaction").

### Thử agent trên đáp án đã biết (political_ads, test mù)

Lúc thử, agent chưa được nạp nên chạy bằng agent general-purpose đọc đúng file agent làm system prompt (sau đó Claude
Code đã nạp cả bốn thành agent thật, gọi bằng tên). Agent không được đọc `status.md`, `docs/`, file ghi chú; `data-auditor` đọc bản `model.yaml` đã xóa mọi gợi ý về
giá trị giữ chỗ.

| Agent | Đáp án đã biết | Kết quả | Tìm thêm (đã tự kiểm lại bằng SQL) |
|---|---|---|---|
| `data-auditor` | khoảng chi USD ngoài Mỹ là giá trị giữ chỗ 0–100 | ✅ tìm ra (664.140/664.140 quảng cáo ngoài Mỹ), 65 câu SQL, ~7 phút | 11 điểm khác, vd. khoảng "≥ 3 triệu USD" ghi max = 0 nên cận trên không phải cận trên (22 quảng cáo) ✔; tuần Chủ nhật bị gắn nhãn thứ Hai ✔; nguồn chỉ giữ 7 năm nên 2018–2019 thiếu |
| `eval-analyst` | M01/M11/H02 trượt vì "lọc ad_region thừa, số vẫn đúng" | ✅ phân loại đúng cả ba, ~8 phút | M13 chấm ĐẠT nhưng trả lời sai ngày (lỗi grain tuần) ✔; **lỗi compiler**: trộn ≥ 3 entity gốc → `UNION types text and bigint cannot be matched` ✔ (đã sửa + test); file eval không lưu output tool (đã sửa) |
| `reconcile-writer` | viết SQL tay khớp compiler mà không đọc compiler (không xem bản reconcile có sẵn) | ✅ 12/12 khớp, ~3,5 phút; phủ thêm kiểu bản có sẵn chưa có: entity khóa nhiều cột `geo_spend`, `ne` giữ NULL, chiều boolean, lọc phía "nhiều" viết bằng `EXISTS` (cách khác hẳn compiler vẫn khớp) | câu chi USD theo định dạng 41,8 s, sát timeout 45 s; SQL tay DISTINCT trước rồi mới join nhanh hơn nhiều → bằng chứng cho hướng tối ưu fan-out |
| `model-reviewer` | 2 lỗi cài sẵn: measure cộng USD + INR; tên nhà quảng cáo bỏ `searchable` | ✅ bắt cả hai (cộng tiền tệ: "lỗi phải sửa"; thiếu `searchable`: "nên sửa"), ~2,5 phút | **profile.md/json đã commit còn tên người thật** ở cột tên nhà quảng cáo, vi phạm `privacy.md` ✔ (đã che tay); từ đồng nghĩa "chi tiêu" chỉ trỏ về USD; 4 câu hỏi nghiệp vụ trùng với các câu đã hỏi người dùng thật. **Báo sai 1 chỗ**: cho rằng giá trị "GB, US" là bịa (có thật, 1 quảng cáo; mẫu profile không thấy) |

Giới hạn của đối chiếu: SQL tay viết theo "hợp đồng" ghi trong file agent, nên lỗi nằm ngay trong hợp đồng thì
đối chiếu không thấy. Ví dụ nhãn tuần: hợp đồng ghi `date_trunc('week')` giống compiler, nên lỗi tuần bắt đầu Chủ
nhật chỉ được data-auditor/eval-analyst tìm ra. Vì vậy cần cả bốn agent, không agent nào đủ một mình.

Hai agent data-auditor và eval-analyst tìm được nhiều hơn phiên chính đã tìm khi làm tay: phiên chính chỉ thấy điểm (1) và bỏ sót lỗi
compiler vì mô hình tự gọi lại theo cách khác và bộ chấm chấm đạt khi có ít nhất một lời gọi đúng. Đây là lý do chính để tách thành agent: một phiên chuyên kiểm,
có checklist, không bị ngữ cảnh "đã xong rồi" của phiên dựng.

## Rules (`.claude/rules/`)

| File | Phạm vi | Nội dung chính |
|---|---|---|
| `cost-safety.md` | luôn nạp | cái gì miễn phí / tính tiền; được duyệt một lần không phải mãi; không lách hook |
| `privacy.md` | luôn nạp | cột cá nhân mặc định không nạp; che giá trị mẫu; không in `.env` |
| `datakit-core.md` | `datakit/**`, `datasets/**`, test datakit | lõi không chứa tên dataset; mở rộng qua `datakit-extend`; định nghĩa nghiệp vụ là của người dùng |
| `eval-integrity.md` | questions.yaml, evaluate.py, kết quả eval | holdout chỉ để đo; phân loại lỗi; sửa tool/dữ liệu/bộ chấm, không sửa prompt cho một câu |

## Hook (`.claude/hooks/guard.py`, đăng ký trong `.claude/settings.json`)

| Lúc | Điều kiện | Hành động |
|---|---|---|
| trước Bash | có `--execute` hoặc `bq query` không kèm `--dry_run` | hỏi người dùng duyệt |
| trước Bash | `git add` một file `.env*` (trừ `.env.example`), hoặc `git commit` khi file đó đang staged | chặn |
| trước Edit/Write | file trong `mcp_server/`, `crawler/` (code ads) hoặc file `.env*` | hỏi người dùng duyệt |
| sau Edit/Write | file `datakit/*.py` | chạy test rò tên dataset; trượt → báo lại cho mô hình kèm chỗ rò |

Lệnh được tách thành từng đoạn (bỏ nội dung heredoc và chuỗi trong nháy) trước khi kiểm, để chữ "git add .env"
nằm trong văn bản không bị tính là lệnh. Bằng chứng: `tests/test_guard_hook.py` (paid query cần duyệt, khóa bí mật
không bao giờ được stage, văn bản không phải lệnh); khi đang viết chính file rule này, hook bản đầu đã chặn thật một
lệnh heredoc chứa chữ `git add`/`.env` → sửa bộ tách lệnh + thêm test hồi quy.

## Đo bộ công cụ: dataset 3 trong phiên mới

Kiểm cuối cùng là chạy cả bộ trên một dataset chưa từng làm, trong một phiên Claude Code MỚI (không có ngữ cảnh
của phiên xây bộ công cụ):

1. Chọn dataset 3 (khác kiểu hai cái trước; ưu tiên bảng không có `where` để 0 byte tính tiền).
2. Chỉ gõ `/dataset-onboard <tên> <project.dataset>`; trả lời các câu hỏi ở điểm dừng.
3. Đếm: số lần phải hướng dẫn tay NGOÀI các điểm dừng (mục tiêu 0), số lần hook chặn/hỏi, thời gian từng bước,
   reconcile khớp, điểm main/holdout.
4. Mỗi lần phải hướng dẫn tay → một mục sửa skill/agent/engine (như 8 mục đã sửa sau dataset 2).
