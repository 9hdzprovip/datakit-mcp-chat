"""App chat DAC Ads: hỏi đáp dữ liệu quảng cáo DE/FR/ES tháng 10/2026 qua MCP dac-ads.

Chạy từ thư mục gốc repo (cần container ads-mcp đang chạy, xem compose.yaml profile `chat`):
  .venv\\Scripts\\python.exe -m streamlit run chat_app/app.py
Mở http://localhost:8501. LibreChat vẫn chạy song song ở cổng 3080, không bị ảnh hưởng.

Bố cục kiểu app chat: thanh bên là lịch sử chat; khung chat hẹp ở giữa; ô nhập ghim ở đáy, nút chọn model
dạng viên ngay dưới ô nhập, đổi được giữa chừng (lượt sau gửi cùng lịch sử cho model mới).
Giao diện: theme ở .streamlit/config.toml, CSS ở chat_app/assets/style.css.
"""

import html
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from chat_app import config, guide, history, llm, mcp_client  # noqa: E402

st.set_page_config(page_title="DAC Ads Chat", page_icon=config.BOT_AVATAR, layout="wide",
                   initial_sidebar_state="expanded")
st.markdown(f"<style>{(config.ASSETS / 'style.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


@st.cache_resource(ttl=300, show_spinner=False)
def load_server(url):
    """Đọc instructions và danh sách tool của MCP (giữ 5 phút để không hỏi lại mỗi lượt)."""
    instructions, tools = mcp_client.server_info(url)
    return instructions, mcp_client.openai_tools(tools), [t.name for t in tools]


def server_or_none():
    try:
        return load_server(config.MCP_URL), None
    except Exception as exc:  # noqa: BLE001 - báo lỗi kết nối trên giao diện
        return None, exc


# --- Trạng thái cuộc chat -------------------------------------------------------------------

def new_chat(project_id=None):
    st.session_state.chat_id = history.new_id()
    st.session_state.project_id = project_id  # dự án của cuộc chat (None: ngoài dự án)
    st.session_state.history = []   # message chuẩn OpenAI, gửi cho mô hình
    st.session_state.turns = []     # những gì hiển thị: câu hỏi, câu trả lời, model, tool đã gọi


def ensure_chat():
    if "chat_id" not in st.session_state:
        new_chat()


def open_chat(chat_id):
    st.session_state.turns, st.session_state.history, st.session_state.project_id = history.load(chat_id)
    st.session_state.chat_id = chat_id


def current_project():
    return history.load_project(st.session_state.get("project_id"))


# --- Dự án ----------------------------------------------------------------------------------

@st.dialog("Dự án")
def project_dialog(project=None):
    """Tạo dự án mới hoặc sửa/xóa dự án có sẵn."""
    st.caption("Dự án gom các cuộc chat cùng chủ đề. Hướng dẫn riêng được gửi kèm cho model trong mọi cuộc chat "
               "của dự án.")
    name = st.text_input("Tên dự án", value=(project or {}).get("name", ""), max_chars=60,
                         placeholder="Ví dụ: Thị trường Đức Q4")
    instructions = st.text_area(
        "Hướng dẫn riêng cho trợ lý (không bắt buộc)", value=(project or {}).get("instructions", ""), height=140,
        placeholder="Ví dụ: Tập trung vào thị trường Đức, luôn so sánh với Pháp; trả lời ngắn, ưu tiên bảng.")
    if st.button("Lưu dự án" if project else "Tạo dự án", type="primary", icon=":material/check:",
                 use_container_width=True):
        try:
            project_id = history.save_project(name, instructions, (project or {}).get("id"))
        except ValueError as exc:
            st.error(str(exc))
            return
        if not project:  # dự án mới: mở luôn một cuộc chat trong dự án
            new_chat(project_id)
        st.rerun()
    if project:
        with st.expander("Xóa dự án", icon=":material/delete:"):
            delete_chats = st.checkbox("Xóa cả các cuộc chat trong dự án",
                                       help="Không chọn thì các cuộc chat được chuyển ra ngoài dự án.")
            if st.button("Xóa dự án này", type="secondary", use_container_width=True):
                history.delete_project(project["id"], delete_chats)
                if st.session_state.get("project_id") == project["id"]:
                    new_chat()
                st.rerun()


def chat_row(chat, projects):
    """Một dòng trong danh sách chat: tiêu đề (bấm để mở) và menu ⋮ (chuyển dự án, xóa)."""
    current = chat["id"] == st.session_state.chat_id
    title, menu = st.columns([7, 1], vertical_alignment="center")
    if title.button(chat["title"], key=f"open_{chat['id']}", use_container_width=True,
                    type="secondary" if current else "tertiary",
                    help=chat["updated"].strftime("%d/%m/%Y %H:%M")):
        open_chat(chat["id"])
        st.switch_page(CHAT_PAGE)
    with menu.popover("", icon=":material/more_vert:", key=f"menu_{chat['id']}"):
        # "" = ngoài dự án (selectbox coi None là chưa chọn nên không dùng None làm giá trị)
        options = ["", *(p["id"] for p in projects)]
        names = {"": "Không thuộc dự án", **{p["id"]: p["name"] for p in projects}}
        here = chat["project_id"] or ""
        target = st.selectbox("Chuyển vào dự án", options, index=options.index(here) if here in options else 0,
                              format_func=names.get, key=f"move_{chat['id']}") or None
        if target != chat["project_id"]:
            history.move(chat["id"], target)
            if current:
                st.session_state.project_id = target
            st.rerun()
        if st.button("Xóa cuộc chat", icon=":material/delete:", key=f"del_{chat['id']}", use_container_width=True):
            history.delete(chat["id"])
            if current:
                new_chat()
            st.rerun()


# --- Thanh bên ------------------------------------------------------------------------------

def sidebar():
    ensure_chat()
    with st.sidebar:
        with st.container(key="brand"):
            logo, text = st.columns([1, 4], vertical_alignment="center")
            logo.image(config.BOT_AVATAR, width=44)
            text.markdown("**DAC Ads Chat**")
            text.caption("Quảng cáo DE · FR · ES")
        if st.button("Cuộc chat mới", icon=":material/edit_square:", use_container_width=True, type="primary"):
            new_chat()
            st.switch_page(CHAT_PAGE)

        projects = history.projects()
        with st.container(key="projects"):
            head, add = st.columns([7, 1], vertical_alignment="center")
            head.caption("Dự án")
            if add.button("", icon=":material/create_new_folder:", key="new_project", type="tertiary",
                          help="Tạo dự án mới"):
                project_dialog()
            if not projects:
                st.caption("Chưa có dự án. Bấm biểu tượng thư mục để tạo.")
            for project in projects:
                is_current = project["id"] == st.session_state.get("project_id")
                with st.expander(project["name"], icon=":material/folder_open:" if is_current else ":material/folder:",
                                 expanded=is_current):
                    new, edit = st.columns([5, 1], vertical_alignment="center")
                    if new.button("Chat mới trong dự án", icon=":material/add:", key=f"newin_{project['id']}",
                                  type="tertiary", use_container_width=True):
                        new_chat(project["id"])
                        st.switch_page(CHAT_PAGE)
                    if edit.button("", icon=":material/settings:", key=f"edit_{project['id']}", type="tertiary",
                                   help="Sửa hoặc xóa dự án"):
                        project_dialog(project)
                    with st.container(key=f"history_{project['id']}"):
                        for chat in history.recent(project_id=project["id"]):
                            chat_row(chat, projects)

        with st.container(key="history"):
            chats = history.recent(project_id=None)
            group = None
            for chat in chats:
                label = history.group_label(chat["updated"])
                if label != group:
                    st.caption(label)
                    group = label
                chat_row(chat, projects)

        st.divider()
        st.page_link(CHAT_PAGE, label="Chat", icon=":material/chat:")
        st.page_link(GUIDE_PAGE, label="Hướng dẫn sử dụng", icon=":material/menu_book:")
        server, _ = server_or_none()
        if server:
            st.badge("MCP dac-ads đã kết nối", icon=":material/check_circle:", color="green")
        else:
            st.badge("MCP dac-ads chưa kết nối", icon=":material/error:", color="red")


# --- Tin nhắn -------------------------------------------------------------------------------

def show_tools(records):
    if not records:
        return
    total = sum(r["seconds"] or 0 for r in records)
    with st.expander(f"Đã tra cứu {len(records)} lần · {total:.1f} s", icon=":material/database:"):
        for r in records:
            icon = "❌" if r["error"] else "✅"
            st.markdown(f"{icon} **`{r['name']}`** · {r['seconds']} s")
            st.code(json.dumps(r["args"], ensure_ascii=False, indent=1), language="json")
            try:
                st.json(json.loads(r["result"]), expanded=False)
            except (TypeError, ValueError):
                st.text(r["result"][:2000])


def show_turn(turn):
    if turn["role"] == "user":  # bong bóng bên phải, tự vẽ bằng HTML (chữ người dùng được escape)
        text = html.escape(turn["text"]).replace("\n", "<br>")
        st.markdown(f'<div class="user-row"><div class="user-bubble">{text}</div></div>', unsafe_allow_html=True)
        return
    with st.chat_message("assistant", avatar=config.BOT_AVATAR):
        st.markdown(turn["text"])
        show_tools(turn.get("tools"))
        icon = next((m["icon"] for m in config.MODELS if m["label"] == turn["model"]), ":material/smart_toy:")
        st.caption(f"{icon} {turn['model']}   :material/schedule: {turn['seconds']} s")


def model_picker():
    """Nút chọn model dạng viên dưới ô nhập (giống Claude): bấm để mở danh sách."""
    if "model_index" not in st.session_state:
        st.session_state.model_index = 0
    model = config.MODELS[st.session_state.model_index]
    with st.popover(model["label"], icon=model["icon"], key="model_picker",
                    help="Chọn model trả lời các câu tiếp theo; đổi giữa chừng vẫn giữ ngữ cảnh."):
        st.markdown("**Chọn model**")
        st.radio("Model", range(len(config.MODELS)), key="model_index", label_visibility="collapsed",
                 format_func=lambda i: f"{config.MODELS[i]['icon']} {config.MODELS[i]['label']}",
                 captions=[m["note"] + ("" if config.model_key(m) else f" ⚠️ Chưa có key {m['key_env']}.")
                           for m in config.MODELS])
    return config.MODELS[st.session_state.model_index]


def welcome():
    """Màn hình chào khi cuộc chat còn trống; trả câu gợi ý nếu người dùng bấm."""
    picked = None
    project = current_project()
    with st.container(key="welcome"):
        st.image(config.BOT_AVATAR, width=96)
        if project:
            st.markdown(f"## :material/folder_open: {project['name']}")
            st.caption(project["instructions"] or "Dự án chưa có hướng dẫn riêng.")
        else:
            st.markdown("## Xin chào! Bạn muốn xem số liệu gì?")
            st.caption("Hỏi bằng tiếng Việt hoặc tiếng Anh về quảng cáo tại Đức, Pháp, Tây Ban Nha trong "
                       "tháng 10/2026.")
    with st.container(key="suggestions"):
        columns = st.columns(2)
        for i, (icon, text) in enumerate(config.SUGGESTIONS):
            if columns[i % 2].button(text, icon=icon, use_container_width=True, key=f"suggest_{i}"):
                picked = text
    return picked


# --- Trả lời --------------------------------------------------------------------------------

def system_prompt(server_instructions):
    """Hướng dẫn của MCP server, cộng hướng dẫn riêng của dự án (nếu có)."""
    project = current_project()
    if not project or not project.get("instructions"):
        return server_instructions
    return (f"{server_instructions}\n\nHướng dẫn riêng của dự án «{project['name']}» (áp dụng thêm, không thay "
            f"các quy tắc trên):\n{project['instructions']}")


def answer(question, model, server):
    instructions, tools, _ = server
    instructions = system_prompt(instructions)
    st.session_state.turns.append({"role": "user", "text": question})
    show_turn(st.session_state.turns[-1])
    messages = [*st.session_state.history, {"role": "user", "content": question}]
    started = time.monotonic()
    with st.chat_message("assistant", avatar=config.BOT_AVATAR):
        with st.status(f"{model['label']} đang suy nghĩ…", expanded=False) as status:
            def on_tool(record):
                status.update(label=f"Đã tra `{record['name']}` ({record['seconds']} s), đang soạn trả lời…")
            try:
                new_messages, text, records = llm.run_turn(
                    model, instructions, messages, tools,
                    lambda name, args: mcp_client.call_tool(config.MCP_URL, name, args), on_tool)
            except llm.ChatError as exc:
                status.update(label="Lỗi", state="error")
                st.error(str(exc))
                st.session_state.turns.pop()  # bỏ câu hỏi chưa trả lời để người dùng gửi lại
                return
            status.update(label="Xong", state="complete")
    st.session_state.history = messages + new_messages
    st.session_state.turns.append({"role": "assistant", "text": text or "_(mô hình không trả lời)_",
                                   "model": model["label"], "tools": records,
                                   "seconds": round(time.monotonic() - started, 1)})
    history.save(st.session_state.chat_id, st.session_state.turns, st.session_state.history,
                 st.session_state.get("project_id"))
    st.rerun()


# --- Trang ----------------------------------------------------------------------------------

def chat_page():
    sidebar()
    server, error = server_or_none()
    if error:
        st.error(f"Không nối được MCP tại {config.MCP_URL}. Kiểm tra container ads-mcp (compose profile "
                 f"`chat`).\n\n{error}", icon="🔴")

    # Ô nhập (ghim ở đáy) vẽ trước để biết đã có câu hỏi chưa: có rồi thì bỏ màn hình chào.
    with st.bottom:
        question = st.chat_input("Hỏi về quảng cáo DE/FR/ES tháng 10/2026…", disabled=server is None)
        with st.container(key="composer_bar"):
            left, right = st.columns([2, 3], vertical_alignment="center")
            with left:
                model = model_picker()
            with right, st.container(key="composer_note"):
                st.caption(":material/lock: Dữ liệu nội bộ · câu hỏi gửi tới nhà cung cấp model")

    project = current_project()
    if project and st.session_state.turns:
        st.caption(f":material/folder_open: Dự án **{project['name']}**")
    picked = welcome() if not st.session_state.turns and not question else None
    for turn in st.session_state.turns:
        show_turn(turn)

    question = question or picked
    if question and server:
        answer(question, model, server)


def guide_page():
    sidebar()
    guide.render()


CHAT_PAGE = st.Page(chat_page, title="Chat", icon=":material/chat:", default=True)
GUIDE_PAGE = st.Page(guide_page, title="Hướng dẫn", icon=":material/menu_book:", url_path="huong-dan")
st.navigation([CHAT_PAGE, GUIDE_PAGE], position="hidden").run()
