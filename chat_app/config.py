"""Cấu hình app chat: danh sách model, địa chỉ MCP, câu hỏi gợi ý.

Key của model đọc từ biến môi trường, bổ sung từ `.env` gốc rồi `librechat/.env` (dùng chung key với
LibreChat, không phải khai báo hai lần). Cả 3 nguồn đều có API tương thích OpenAI nên chỉ khác
`base_url`, tên biến chứa key và tên model.
"""

import os

from crawler.settings import ROOT, load_env

load_env(ROOT / ".env")
load_env(ROOT / "librechat" / ".env")

MCP_URL = os.environ.get("CHAT_MCP_URL", "http://127.0.0.1:8000/mcp")
CHATS_DIR = ROOT / "data" / "chats"
PROJECTS_DIR = ROOT / "data" / "projects"

# Avatar chatbot: ưu tiên ảnh gốc avatar.png nếu có, không thì dùng bản vẽ lại avatar.svg.
ASSETS = ROOT / "chat_app" / "assets"
BOT_AVATAR = str(next((p for p in (ASSETS / "avatar.png", ASSETS / "avatar.svg") if p.exists()), "📊"))

DEEPSEEK = {"base_url": "https://api.deepseek.com/v1", "key_env": "DEEPSEEK_API_KEY"}
OPENROUTER = {"base_url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_KEY"}

# Chỉ liệt kê model gọi được tool (lấy từ librechat/librechat.yaml; app không dùng GitHub Models).
MODELS = [
    {**DEEPSEEK, "label": "DeepSeek Flash", "model": "deepseek-flash", "icon": ":material/bolt:",
     "note": "Nhanh, rẻ. Mặc định, đã thử 40 câu: đúng tool 35/35."},
    {**DEEPSEEK, "label": "DeepSeek V4 Pro", "model": "deepseek-v4-pro", "icon": ":material/psychology:",
     "note": "Suy luận kỹ hơn, chậm hơn."},
    {**OPENROUTER, "label": "Nemotron 3 Ultra", "model": "nvidia/nemotron-3-ultra-550b-a55b:free",
     "icon": ":material/rocket_launch:", "note": "OpenRouter, miễn phí: 50 lượt/ngày, có lúc báo hết lượt (429)."},
    {**OPENROUTER, "label": "Nemotron 3.5 Super", "model": "nvidia/nemotron-3.5-super-vl:free",
     "icon": ":material/auto_awesome:", "note": "OpenRouter, miễn phí: 50 lượt/ngày."},
]

# Câu hỏi gợi ý khi cuộc chat còn trống: mỗi câu một kiểu hỏi khác nhau (icon Material của Streamlit).
SUGGESTIONS = [
    (":material/public:", "Mỗi nước DE, FR, ES có bao nhiêu creative?"),
    (":material/leaderboard:", "Top 10 nhà quảng cáo nhiều creative nhất ở Đức?"),
    (":material/smart_display:", "Quảng cáo video chiếm bao nhiêu phần trăm ở Pháp?"),
    (":material/search:", "Zalando có bao nhiêu creative tại Đức?"),
    (":material/calendar_month:", "Tuần nào trong tháng 10 có nhiều creative mới nhất ở Tây Ban Nha?"),
    (":material/hub:", "Có bao nhiêu creative chạy ở cả 3 nước?"),
]


def model_key(model):
    return os.environ.get(model["key_env"], "").strip()
