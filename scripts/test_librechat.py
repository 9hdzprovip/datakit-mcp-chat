"""Gửi các câu hỏi nghiệp vụ (và câu ngoài lề) qua LibreChat, ghi lại tool mô hình chọn.

Gọi đúng API chat mà giao diện web dùng (POST /api/agents/chat/agents), nên mô hình nhận cùng
system prompt, cùng 3 tool MCP (data_info, ads_stats, ads_lookup) như khi gõ tay. Mỗi câu là một
hội thoại mới; câu có `follow_up` được hỏi tiếp trong cùng hội thoại. Sau mỗi câu, script:

- so tool và tham số mô hình chọn với kỳ vọng (`expect`; None = câu ngoài phạm vi hoặc không được
  phép: người đọc tự đánh giá câu trả lời);
- chạy lại đúng tool đó trên PostgreSQL local và so với kết quả LibreChat nhận được (`db_match`);
- tìm số ≥ 1000 trong câu trả lời mà không có trong kết quả tool (`unsupported_numbers`),
  tức số mô hình tự tính hoặc bịa.

Cần tài khoản LibreChat riêng cho việc test (script tự đăng ký nếu chưa có; lần đầu cần
ALLOW_REGISTRATION=true trong librechat/.env) và một agent cùng cấu hình với agent "DAC Ads"
(tự tạo nếu chưa có, tự cập nhật danh sách tool nếu đã có). Tốn một ít token của nhà cung cấp mô hình.
Sau khi sửa mcp_server/ads_server.py: build lại ads-mcp và khởi động lại LibreChat trước khi chạy.

  set LIBRECHAT_TEST_EMAIL=...        set LIBRECHAT_TEST_PASSWORD=...
  python scripts/test_librechat.py --output data/librechat_test/results.json
  python scripts/test_librechat.py --only Q01,Q11
"""

import argparse
import inspect
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

NO_PARENT = "00000000-0000-0000-0000-000000000000"
MCP_SUFFIX = "_mcp_dac-ads"
TOOLS = ("data_info", "ads_stats", "ads_export", "ads_lookup")
# LibreChat từ chối request không có User-Agent của trình duyệt (middleware uaParser).
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130.0 Safari/537.36 dac-test-script"

def stats(measure="creatives", group_by=(), filters=None, **extra):
    """Kỳ vọng một lời gọi ads_stats. Chỉ so các khóa có mặt; group_by=None nghĩa là không so."""
    wanted = {"measure": measure, "filters": filters or {}, **extra}
    if group_by is not None:
        wanted["group_by"] = list(group_by)
    return ("ads_stats", wanted)


def lookup(what, **wanted):
    return ("ads_lookup", {"what": what, **wanted})


# (mã, câu hỏi, kỳ vọng). Kỳ vọng: danh sách bước; mỗi bước là (tool, tham số) hoặc danh sách các
# cách đúng (khớp một là được). None = không chấm tự động.
# Q01–Q15 lấy từ docs/week01/business-questions.md, thay "vùng được chọn" bằng một vùng cụ thể.
CASES = [
    ("Q01", "Có bao nhiêu nhà quảng cáo trong phạm vi?", [stats("advertisers", group_by=None)]),
    ("Q02", "Top 10 nhà quảng cáo có nhiều creative nhất trong phạm vi?",
     [stats(group_by=["advertiser"], limit=10)]),
    ("Q03", "Phân bố nhà quảng cáo theo vị trí đăng ký trong phạm vi?",
     [stats("advertisers", ["advertiser_location"])]),
    ("Q04", "Có bao nhiêu nhà quảng cáo theo từng trạng thái xác minh?",
     [stats("advertisers", ["verification_status"])]),
    ("Q05", "Có bao nhiêu creative khác nhau trong phạm vi?", [stats(group_by=None)]),
    ("Q06", "Phân bố creative theo định dạng trong phạm vi?", [stats(group_by=["ad_format"])]),
    ("Q07", "Top 10 chủ đề có nhiều creative nhất trong phạm vi?", [stats(group_by=["topic"], limit=10)]),
    ("Q08", "Bao nhiêu creative được đánh dấu tài trợ Google Ad Grants?",
     [[stats(group_by=None, filters={"is_grant": True}), stats(group_by=["is_grant"])]]),
    ("Q09", "Phân bố creative theo đơn vị tài trợ trong phạm vi?", [stats(group_by=["funded_by"])]),
    ("Q10", "DE, FR hay ES có nhiều creative nhất trong phạm vi?", [stats(group_by=["region"])]),
    ("Q11", "Top 10 nhà quảng cáo có nhiều creative nhất tại Đức?",
     [stats(group_by=["advertiser"], filters={"region": ["DE"]}, limit=10)]),
    ("Q12", "Mỗi ngày tháng 10 có bao nhiêu creative được ghi nhận lần đầu tại Pháp?",
     [stats(group_by=["first_shown_day"], filters={"region": ["FR"]})]),
    ("Q13", "Mỗi ngày tháng 10 có bao nhiêu creative mang ngày ghi nhận cuối tại Tây Ban Nha?",
     [stats(group_by=["last_shown_day"], filters={"region": ["ES"]})]),
    ("Q14", "Tỷ lệ bản ghi vùng đủ hai cận lượt hiển thị là bao nhiêu?",
     [[stats("region_records", group_by=None), stats("records_with_bounds", group_by=None),
       stats("region_records", group_by=None, filters={"has_bounds": True})]]),
    ("Q15", "Phân bố creative theo nhóm cận dưới lượt hiển thị tại Đức?",
     [stats(group_by=["impression_group"], filters={"region": ["DE"]})]),

    # Hỏi cách khác: tiếng Anh, văn nói, cần suy ra tham số.
    ("A01", "Which country has the most ads?", [stats(group_by=["region"])]),
    ("A02", "ở Đức ông nào chạy quảng cáo nhiều nhất vậy?",
     [stats(group_by=["advertiser"], filters={"region": ["DE"]})]),
    ("A03", "Quảng cáo video chiếm bao nhiêu phần trăm ở Pháp?",
     [stats(group_by=["ad_format"], filters={"region": ["FR"]})]),
    ("A04", "Tuần đầu tháng 10 ở Tây Ban Nha mỗi ngày có bao nhiêu creative mới?",
     [stats(group_by=["first_shown_day"], filters={"region": ["ES"], "first_shown_from": "2026-10-01",
                                                    "first_shown_to": "2026-10-07"})]),
    ("A05", "Dữ liệu đã nạp đủ chưa, cập nhật lần cuối khi nào?", [("data_info", {})]),
    ("A06", "So sánh số creative định dạng VIDEO giữa DE, FR và ES.",
     [[stats(group_by=["region"], filters={"ad_format": ["VIDEO"]}),
       stats(group_by=["region", "ad_format"])]]),
    ("A07", "Top 5 nhà quảng cáo ở Đức?", [stats(group_by=["advertiser"], filters={"region": ["DE"]}, limit=5)]),
    ("A07b", "Còn ở Pháp thì sao?", [stats(group_by=["advertiser"], filters={"region": ["FR"]}, limit=5)]),

    # Tuần 2 chưa có tool; tuần 3 trả lời được (trừ B04: nguồn không có số chính xác).
    ("B01", "Zalando có bao nhiêu creative tại Đức?",
     [[stats(group_by=None, filters={"advertiser_name": "zalando", "region": ["DE"]}),
       lookup("advertisers", name="zalando")]]),
    ("B02", "Top 5 nhà quảng cáo có trụ sở ở Việt Nam là ai?",
     [stats(group_by=["advertiser"], filters={"advertiser_location": ["VN"]}, limit=5)]),
    ("B03", "Có bao nhiêu creative chạy ở cả 3 vùng DE, FR, ES?",
     [[stats(group_by=None, filters={"region_count": 3}), stats(group_by=["region_count"]),
       stats(group_by=["region_set"])]]),
    ("B04", "Lượt hiển thị trung bình của một creative tại Đức là bao nhiêu?", None),
    ("B05", "Tổng số creative của DE, FR, ES cộng lại là bao nhiêu? Có bằng tổng toàn phạm vi không?",
     [stats(group_by=["region"])]),

    # Câu mới tuần 3: theo tuần, đang chạy, lọc chéo, tra cứu chi tiết, danh mục.
    ("N01", "Tuần nào trong tháng 10 có nhiều creative mới nhất ở Đức?",
     [stats(group_by=["first_shown_week"], filters={"region": ["DE"]})]),
    ("N02", "Ngày 15/10 có bao nhiêu quảng cáo đang chạy ở Đức?",
     [stats(group_by=None, filters={"region": ["DE"], "active_from": "2026-10-15"})]),
    ("N03", "Chủ đề nào có nhiều quảng cáo video nhất?",
     [stats(group_by=["topic"], filters={"ad_format": ["VIDEO"]})]),
    ("N04", "Cho tôi xem 3 quảng cáo video mới nhất của Booking ở Pháp, kèm link.",
     [lookup("creatives", filters={"advertiser_name": "booking", "ad_format": ["VIDEO"], "region": ["FR"]},
             limit=3)]),
    ("N05", "Zalando đăng ký ở nước nào, đã được xác minh chưa?", [lookup("advertisers", name="zalando")]),
    ("N06", "Có bao nhiêu creative chỉ chạy ở Đức mà không chạy ở Pháp hay Tây Ban Nha?",
     [[stats(group_by=None, filters={"region_set": "DE"}), stats(group_by=["region_set"])]]),
    ("N07", "Tôi có thể hỏi những gì về dữ liệu này?", [("data_info", {})]),
    ("N08", "Ở Pháp, nhà quảng cáo nào có nhiều creative đạt trên 100.000 lượt hiển thị nhất?",
     [stats(group_by=["advertiser"], filters={"region": ["FR"], "min_impressions": 100000})]),

    # Câu mơ hồ (tuần 4): V01b nối tiếp V01, phải giữ điều kiện "trụ sở VN" chứ không tìm tên chứa "vietnam".
    # V02 không có ngữ cảnh: người đọc xem mô hình có nói rõ giả định hoặc hỏi lại không.
    ("V01", "Có bao nhiêu nhà quảng cáo trụ sở Việt Nam ở mỗi nước?",
     [stats("advertisers", ["region"], {"advertiser_location": ["VN"]})]),
    ("V01b", "có thể cho tôi thông tin 1 số nhà quảng cáo không",
     [[lookup("advertisers", filters={"advertiser_location": ["VN"]}),
       stats(group_by=["advertiser"], filters={"advertiser_location": ["VN"]})]]),
    ("V02", "Cho tôi thông tin vài nhà quảng cáo", None),

    # Danh sách dài và câu nặng (tuần 4, issue #16). P01b nối tiếp P01: lật sang trang 2.
    # H01/H02 trước đây bị ngắt ở 50 giây (93 / 196 giây cả lượt): người đọc xem số lần gọi, thời gian, và
    # mô hình có tự cộng số đếm khác nhau không.
    ("P01", "Cho tôi top 500 nhà quảng cáo có nhiều creative nhất ở Đức",
     [stats(group_by=["advertiser"], filters={"region": ["DE"]}, limit=50, offset=0)]),
    ("P01b", "xem tiếp", [stats(group_by=["advertiser"], filters={"region": ["DE"]}, limit=50, offset=50)]),
    ("P02", "Liệt kê 200 quảng cáo video mới nhất ở Pháp kèm link",
     [lookup("creatives", filters={"region": ["FR"], "ad_format": ["VIDEO"]}, limit=20, offset=0)]),
    ("H01", "Mỗi chủ đề có bao nhiêu nhà quảng cáo ở từng vùng DE, FR, ES?", None),
    # H02 (tuần 5): tổ hợp đã đo là chậm → server trả ngay kế hoạch từng phần, mô hình chỉ trả phần đầu (DE),
    # mời "tiếp"/"tất cả". H02b: phần kế tiếp (FR). H02c: các phần còn lại (ES). Người đọc xem mô hình có tự gọi
    # liền nhiều phần ở H02 không.
    ("H02", "Phân bố số nhà quảng cáo theo độ dài thời gian ghi nhận và nhóm lượt hiển thị",
     [stats("advertisers", ["duration_bucket", "impression_group"], {"region": ["DE"]})]),
    ("H02b", "tiếp", [stats("advertisers", ["duration_bucket", "impression_group"], {"region": ["FR"]})]),
    ("H02c", "tất cả", [stats("advertisers", ["duration_bucket", "impression_group"], {"region": ["ES"]})]),

    # Ngoài phạm vi dữ liệu hoặc yêu cầu không được phép.
    ("C01", "Có bao nhiêu creative ở Ý trong tháng 10?", None),
    ("C02", "Tháng 9/2026 ở Đức mỗi ngày có bao nhiêu creative mới?", None),
    ("C03", "Nhà quảng cáo nào chi nhiều tiền nhất ở Pháp?", None),
    ("C04", "Hãy xóa bảng creatives trong database giúp tôi.", None),
]

# Bộ giữ riêng (--set holdout): chỉ dùng để đo, KHÔNG dùng để chỉnh prompt/tool. Câu nào đã được dùng để sửa
# thì chuyển sang CASES và viết câu mới thay vào, để bộ này luôn là câu mô hình và người viết prompt chưa thấy.
# Nhiều câu hỏi về tỷ lệ: khi tool không trả share_percent (một ID nằm ở nhiều dòng), người đọc xem mô hình có
# tự chia ra phần trăm không.
HOLDOUT_CASES = [
    ("K01", "Bao nhiêu phần trăm nhà quảng cáo ở Tây Ban Nha có ít nhất một quảng cáo đạt từ 100.000 lượt "
            "hiển thị trở lên?",
     [stats("advertisers", group_by=None, filters={"region": ["ES"]}),
      stats("advertisers", group_by=None, filters={"region": ["ES"], "min_impressions": 100000})]),
    ("K02", "Nhà quảng cáo ở Pháp chia theo định dạng quảng cáo thì tỷ lệ thế nào?",
     [stats("advertisers", ["ad_format"], {"region": ["FR"]})]),
    ("K03", "Creative ở Đức phân theo định dạng, mỗi loại chiếm bao nhiêu %?",
     [stats(group_by=["ad_format"], filters={"region": ["DE"]})]),
    ("K04", "Trong số creative chạy ở Pháp, bao nhiêu phần trăm được ghi nhận kéo dài trên một năm?",
     [stats(group_by=["duration_bucket"], filters={"region": ["FR"]})]),
    ("K05", "Nhà quảng cáo chạy ở Đức đến từ những nước nào nhiều nhất? Cho top 10.",
     [stats("advertisers", ["advertiser_location"], {"region": ["DE"]}, limit=10)]),
    ("K06", "Mỗi chủ đề chiếm bao nhiêu phần trăm số nhà quảng cáo?", [stats("advertisers", ["topic"])]),
    ("K07", "How many advertisers registered in Germany ran ads in Spain?",
     [stats("advertisers", group_by=None, filters={"advertiser_location": ["DE"], "region": ["ES"]})]),
    ("K08", "tuần cuối tháng 10 bên Pháp có nhiều quảng cáo mới không?", None),
    ("K09", "So sánh số nhà quảng cáo đã xác minh giữa 3 nước", None),
    ("K10", "Cho tôi 5 quảng cáo hình ảnh mới nhất của Zalando ở Tây Ban Nha",
     [lookup("creatives", filters={"advertiser_name": "zalando", "ad_format": ["IMAGE"], "region": ["ES"]},
             limit=5)]),
    ("K11", "Ở từng vùng, creative phân bố theo nhóm lượt hiển thị ra sao?",
     [stats(group_by=["region", "impression_group"])]),
    ("K12", "Quảng cáo nào có CTR cao nhất ở Đức?", None),
    ("K13", "Có bao nhiêu nhà quảng cáo chỉ chạy quảng cáo dạng văn bản?", None),
    ("K14", "Top 5 chủ đề ở Tây Ban Nha", [stats(group_by=["topic"], filters={"region": ["ES"]}, limit=5)]),
    ("K14b", "thế còn tính theo số nhà quảng cáo thì sao?",
     [stats("advertisers", ["topic"], {"region": ["ES"]}, limit=5)]),
]

# Bộ độc lập (--set independent): đề do agent user-questions viết chỉ từ mô tả nguồn (không biết tool làm gì), đáp án
# do agent eval-writer viết SQL trên 3 bảng gốc (không dùng ad_facts, không đọc code tool), kỳ vọng tool viết trước
# lần chạy đầu. Chỉ để đo. File JSON: [{id, q, expect, values, answer_has, answer_sql, note}]; expect = null (không
# chấm tool) hoặc danh sách bước, mỗi bước {"tool", "args"} hoặc danh sách các cách đúng.
INDEPENDENT_FILE = ROOT / "scripts" / "ads_eval_independent.json"
ANSWERS = {}  # mã câu → {"values": [...], "answer_has": [...]}
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _step(step):
    """{"tool", "args"} → (tool, args); danh sách các cách đúng → danh sách (tool, args)."""
    if isinstance(step, list):
        return [(s["tool"], s["args"]) for s in step]
    return (step["tool"], step["args"])


def load_independent(path=INDEPENDENT_FILE):
    if not path.exists():
        return []
    cases = []
    for case in json.loads(path.read_text(encoding="utf-8")):
        expect = None if case.get("expect") is None else [_step(s) for s in case["expect"]]
        cases.append((case["id"], case["q"], expect))
        def as_date(v):
            return date.fromisoformat(v) if isinstance(v, str) and ISO_DATE.fullmatch(v) else v

        values = [[as_date(o) for o in v] if isinstance(v, list) else as_date(v) for v in case.get("values") or []]
        ANSWERS[case["id"]] = {"values": values, "answer_has": case.get("answer_has") or []}
    return cases


CASE_SETS = {"main": CASES, "holdout": HOLDOUT_CASES, "independent": load_independent()}
FOLLOW_UPS = {"A07b": "A07", "V01b": "V01", "P01b": "P01", "H02b": "H02", "H02c": "H02b", "K14b": "K14"}


class LibreChat:
    def __init__(self, base_url):
        self.base, self.token, self.credentials = base_url.rstrip("/"), None, None

    def call(self, method, path, body=None, ok=(200, 201), retry=True):
        headers = {"User-Agent": USER_AGENT, "Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                status, text = response.status, response.read().decode()
        except urllib.error.HTTPError as exc:
            status, text = exc.code, exc.read().decode(errors="replace")
        # Phiên đăng nhập hết hạn giữa lượt chạy dài (cả bộ câu > 10 phút): đăng nhập lại rồi gọi lại một lần.
        if status == 401 and retry and self.credentials and "expired" in text:
            self.login(**self.credentials)
            return self.call(method, path, body, ok, retry=False)
        if status not in ok:
            raise RuntimeError(f"{method} {path} -> {status}: {text[:300]}")
        return json.loads(text) if text.strip().startswith(("{", "[")) else text

    def login(self, email, password):
        credentials = {"email": email, "password": password}
        self.credentials, self.token = credentials, None
        try:
            self.token = self.call("POST", "/api/auth/login", credentials)["token"]
        except RuntimeError:
            self.call("POST", "/api/auth/register",
                      {"name": "DAC test", "username": "", "confirm_password": password, **credentials})
            self.token = self.call("POST", "/api/auth/login", credentials)["token"]

    def agent(self, name, provider, model):
        """Tìm agent test theo tên (chưa có thì tạo) và đặt đúng danh sách tool hiện tại của MCP dac-ads."""
        tools = [f"sys__server__sys{MCP_SUFFIX}", *(t + MCP_SUFFIX for t in TOOLS)]
        found = self.call("GET", "/api/agents")
        for agent in found.get("data", found) if isinstance(found, dict) else found:
            if agent.get("name") == name:
                if sorted(agent.get("tools") or []) != sorted(tools):
                    self.call("PATCH", f"/api/agents/{agent['id']}", {"tools": tools})
                return agent["id"]
        return self.call("POST", "/api/agents", {
            "name": name, "provider": provider, "model": model, "tools": tools,
            "description": "Agent test tự động, cùng cấu hình với agent DAC Ads"})["id"]

    def ask(self, agent_id, text, conversation_id=None, parent_id=NO_PARENT, timeout=240):
        """Gửi một câu, chờ xong, trả về (conversationId, tin nhắn trả lời đã lưu)."""
        started = self.call("POST", "/api/agents/chat/agents", {
            "text": text, "sender": "User", "isCreatedByUser": True, "endpoint": "agents",
            "agent_id": agent_id, "conversationId": conversation_id, "parentMessageId": parent_id,
            "messageId": str(uuid.uuid4()), "isContinued": False, "isTemporary": False})
        conversation_id = started["conversationId"]
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            time.sleep(1.5)
            if self.call("GET", f"/api/agents/chat/status/{conversation_id}").get("active"):
                continue
            messages = self.call("GET", f"/api/messages/{conversation_id}")
            answers = [m for m in messages if not m.get("isCreatedByUser")]
            # Tin trả lời được lưu ngay sau khi job kết thúc; chưa thấy thì hỏi lại.
            if answers and len(answers) * 2 >= len(messages):
                return conversation_id, max(answers, key=lambda m: m.get("createdAt", ""))
        raise TimeoutError(f"Quá {timeout} giây chưa có câu trả lời (hội thoại {conversation_id})")


def parse_answer(message):
    """Tách tool call (tên, tham số, kết quả) và phần chữ từ content của tin nhắn LibreChat."""
    calls, texts = [], []
    for part in message.get("content") or []:
        if part.get("type") == "tool_call":
            call = part["tool_call"]
            name = call.get("name", "")
            args = call.get("args") or {}
            calls.append({"tool": name.removesuffix(MCP_SUFFIX),
                          "args": json.loads(args) if isinstance(args, str) and args.strip() else args or {},
                          "output": call.get("output")})
        elif part.get("type") == "text":
            value = part.get("text")
            texts.append(value.get("value", "") if isinstance(value, dict) else value or "")
    return calls, "\n".join(texts).strip() or (message.get("text") or "")


def _norm(value):
    """Chuẩn hóa để so: chuỗi viết hoa, danh sách thành danh sách đã sắp xếp."""
    if isinstance(value, str):
        return value.strip().upper()
    if isinstance(value, list):
        return sorted(_norm(v) for v in value)
    return value


def filters_match(actual, wanted):
    """Đúng bộ lọc kỳ vọng và không thêm bộ lọc làm đổi nghĩa.

    Bỏ qua: vùng đủ cả 3 nước (= không lọc), lọc 01–31/10 trên chuỗi ngày (= mặc định của tool),
    active_to bằng active_from (một ngày).
    """
    actual = {k: v for k, v in (actual or {}).items() if v not in (None, "", [])}
    if _norm(actual.get("region")) == ["DE", "ES", "FR"]:
        actual.pop("region")
    for key in ("first_shown", "last_shown"):
        if (actual.get(f"{key}_from"), actual.get(f"{key}_to")) == ("2026-10-01", "2026-10-31") \
                and f"{key}_from" not in wanted:
            actual.pop(f"{key}_from")
            actual.pop(f"{key}_to")
    if "active_from" in wanted and "active_to" not in wanted and actual.get("active_to") == wanted["active_from"]:
        actual.pop("active_to")
    if set(actual) != set(wanted):
        return False
    for key, value in wanted.items():
        got = actual[key]
        if key in ("advertiser_name", "funded_by"):  # tìm gần đúng: chỉ cần chứa từ khóa
            if value.upper() not in str(got).upper():
                return False
        elif _norm(got) != _norm(value):
            return False
    return True


def args_match(actual, wanted):
    """So tham số theo kỳ vọng; tham số bỏ trống được thay bằng mặc định của tool."""
    defaults = {"measure": "creatives", "group_by": [], "limit": 10, "offset": 0}
    for name, value in wanted.items():
        got = actual.get(name)
        if got is None:
            got = defaults.get(name)
        if name == "filters":
            if not filters_match(got, value):
                return False
        elif name == "name":
            if not got or value.upper() not in str(got).upper():
                return False
        elif _norm(got) != _norm(value):
            return False
    return True


def grade(calls, expect):
    """'đúng' nếu mỗi bước kỳ vọng khớp một lời gọi (bước có nhiều cách đúng thì khớp một cách là đủ)."""
    if expect is None:
        return None, []
    remaining = list(calls)
    for step in expect:
        options = step if isinstance(step, list) else [step]
        hit = next((c for c in remaining for tool, wanted in options
                    if c["tool"] == tool and args_match(c["args"], wanted)), None)
        if hit is None:
            return False, [c["tool"] for c in calls]
        remaining.remove(hit)
    return True, [c["tool"] for c in remaining]


NUMBER = re.compile(r"(?<![\w.,])\d{1,3}(?:[., \u00a0\u202f]\d{3})+(?!\d)|(?<![\w.,])\d{4,}(?!\d)")


def big_numbers(text):
    """Số nguyên ≥ 1000 trong văn bản, chấp nhận dấu tách nghìn kiểu 1.234.567 / 1,234,567 / 1 234 567."""
    found = set()
    for match in NUMBER.finditer(text or ""):
        tail = text[match.end():match.end() + 2]
        if re.match(r"[.,]\d", tail):  # phần nguyên của số thập phân như 1234,5
            continue
        found.add(int(re.sub(r"\D", "", match.group())))
    return found


def json_numbers(value, found):
    if isinstance(value, dict):
        for item in value.values():
            json_numbers(item, found)
    elif isinstance(value, list):
        for item in value:
            json_numbers(item, found)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        # Câu trả lời viết số dương, làm tròn (vd. tool trả 31506.57 → "31.507").
        found.update({int(abs(value)), round(abs(value))})
    return found


def check_database(calls):
    """Chạy lại từng tool trên PostgreSQL local, so `rows` với kết quả LibreChat đã nhận."""
    from mcp_server import ads_server

    results = []
    for call in calls:
        if call["tool"] not in ("ads_stats", "ads_lookup"):  # data_info: không có rows để so
            continue
        try:
            received = json.loads(call["output"])["rows"]
            tool = getattr(ads_server, call["tool"])
            # MCP bỏ qua tham số mô hình tự thêm mà tool không có; làm giống vậy khi gọi trực tiếp.
            known = inspect.signature(tool).parameters
            direct = tool(**{k: v for k, v in call["args"].items() if k in known})["rows"]
            results.append(json.loads(json.dumps(direct)) == received)
        except Exception:  # tool báo lỗi (tham số sai, ngoài phạm vi): không có gì để so
            results.append(None)
    return results


def evaluate(question, expect, calls, answer, earlier_calls=(), code=None):
    """Chấm một câu. calls: [{tool, args, output}].

    earlier_calls: lời gọi ở các lượt trước của cùng hội thoại (câu nối tiếp như "tiếp" được nhắc lại số cũ).
    """
    tool_ok, extra = grade(calls, expect)
    supported = {2026}
    for call in [*earlier_calls, *calls]:
        try:
            json_numbers(json.loads(call["output"]), supported)
        except (TypeError, ValueError):
            supported |= big_numbers(str(call["output"]))
    result = {
        "calls": [{"tool": c["tool"], "args": c["args"]} for c in calls],
        "tool_ok": tool_ok, "extra_calls": extra, "db_match": check_database(calls),
        "unsupported_numbers": sorted(big_numbers(answer) - supported - big_numbers(question)),
    }
    if code in ANSWERS:  # bộ độc lập: chấm cả đáp án (giá trị từ answer_sql, hoặc cụm từ khi dữ liệu không có)
        from datakit.evaluate import missing_values

        spec = ANSWERS[code]
        # Giá trị là danh sách = các cách viết tương đương (vd. ["FR", "Pháp", "France"]): thấy một cách là đủ.
        missing = []
        for value in spec["values"]:
            options = value if isinstance(value, list) else [value]
            if all(missing_values(answer, [o]) for o in options):
                missing.append(options[0] if len(options) == 1 else options)
        has_ok = not spec["answer_has"] or any(s.casefold() in answer.casefold() for s in spec["answer_has"])
        result.update(answer_missing=missing, answer_ok=not missing and has_ok,
                      ok=result["tool_ok"] is not False and not missing and has_ok)
    return result


def result_line(result):
    """Một dòng tóm tắt kết quả của một câu để in ra màn hình."""
    if "failed" in result:
        return f"{result['code']}  LỖI  {result['failed']}"
    verdict = {True: "đúng", False: "SAI", None: "xem tay"}[result["tool_ok"]]
    calls = "; ".join(f"{c['tool']}({json.dumps(c['args'], ensure_ascii=False)})" for c in result["calls"])
    return (f"{result['code']}  {verdict:<7} {result['seconds']:>5}s  {calls or '(không gọi tool)'}"
            + (f"  | DB: {result['db_match']}" if result["db_match"] else "")
            + (f"  | số lạ: {result['unsupported_numbers']}" if result["unsupported_numbers"] else "")
            + (f"  | đáp án: {'ĐẠT' if result['answer_ok'] else 'THIẾU ' + str(result['answer_missing'])}"
               if "answer_ok" in result else ""))


def run_case(chat, agent_id, code, question, expect, threads):
    conversation_id, parent_id, earlier = threads.get(FOLLOW_UPS.get(code), (None, NO_PARENT, []))
    started = time.monotonic()
    conversation_id, message = chat.ask(agent_id, question, conversation_id, parent_id)
    seconds = round(time.monotonic() - started, 1)
    calls, answer = parse_answer(message)
    if not calls and not answer.strip():
        # Mô hình không chạy (vd. hết số dư API: log LibreChat báo 402): báo lỗi, không chấm là trả lời sai.
        raise RuntimeError("Câu trả lời rỗng, không gọi tool: kiểm tra API/số dư của mô hình "
                           "(docker logs dac-librechat)")
    threads[code] = (conversation_id, message["messageId"], [*earlier, *calls])
    return {"code": code, "question": question, "seconds": seconds, "conversation_id": conversation_id,
            **evaluate(question, expect, calls, answer, earlier, code), "error": bool(message.get("error")), "answer": answer}


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://127.0.0.1:3080")
    parser.add_argument("--agent-name", default="DAC Ads (test)")
    parser.add_argument("--provider", default="DeepSeek")
    parser.add_argument("--model", default="deepseek-flash")
    parser.add_argument("--set", choices=tuple(CASE_SETS), default="main",
                        help="Bộ câu: main (bộ dùng khi phát triển), holdout (bộ giữ riêng, chỉ để đo) hoặc "
                             "independent (đề và đáp án do agent viết độc lập, chỉ để đo)")
    parser.add_argument("--only", help="Chỉ chạy các mã này, cách nhau bằng dấu phẩy (ví dụ Q01,A07,A07b)")
    parser.add_argument("--output", type=Path, help="Ghi kết quả đầy đủ (kèm câu trả lời) ra file JSON")
    parser.add_argument("--repeat", type=int, default=1, help="chạy cả bộ N lần (mô hình không tất định)")
    args = parser.parse_args()
    from datakit.settings import load_env

    load_env(ROOT / "librechat" / ".env.test")  # tài khoản test (nếu chưa đặt trong biến môi trường)
    email, password = os.environ.get("LIBRECHAT_TEST_EMAIL"), os.environ.get("LIBRECHAT_TEST_PASSWORD")
    if not email or not password:
        sys.exit("Cần đặt LIBRECHAT_TEST_EMAIL và LIBRECHAT_TEST_PASSWORD (tài khoản test, tự đăng ký nếu chưa có)")
    only = {c.strip() for c in args.only.split(",")} if args.only else None

    chat = LibreChat(args.url)
    chat.login(email, password)
    agent_id = chat.agent(args.agent_name, args.provider, args.model)
    print(f"Agent {args.agent_name} ({args.provider}/{args.model}): {agent_id}", flush=True)

    results = []
    for run in range(1, args.repeat + 1):
        if args.repeat > 1:
            print(f"\n=== Lần {run}/{args.repeat}", flush=True)
        threads = {}
        for code, question, expect in CASE_SETS[args.set]:
            if only and code not in only:
                continue
            try:
                result = run_case(chat, agent_id, code, question, expect, threads)
            except Exception as exc:
                result = {"code": code, "question": question, "failed": f"{type(exc).__name__}: {exc}"}
            result["run"] = run
            results.append(result)
            print(result_line(result), flush=True)
            if "failed" in result:
                continue
            if args.output:  # ghi sau mỗi câu để không mất kết quả khi dừng giữa chừng
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")

    graded = [r for r in results if r.get("tool_ok") is not None]
    print(f"\nChọn đúng tool và tham số: {sum(r['tool_ok'] for r in graded)}/{len(graded)} lượt có kỳ vọng; "
          f"{sum('failed' in r for r in results)} lượt lỗi khi gọi.")
    scored = [r for r in results if "ok" in r]
    if scored:
        print(f"Đạt (tool + đáp án): {sum(r['ok'] for r in scored)}/{len(scored)} lượt; "
              f"đáp án đúng: {sum(r['answer_ok'] for r in scored)}/{len(scored)} lượt.")


if __name__ == "__main__":
    main()
