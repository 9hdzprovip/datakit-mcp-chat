"""Trang hướng dẫn sử dụng cho người dùng app chat."""

import streamlit as st

from chat_app import config

EXAMPLES = {
    "Tổng quan": [
        "Có bao nhiêu nhà quảng cáo trong phạm vi?",
        "Mỗi nước DE, FR, ES có bao nhiêu creative? Nước nào nhiều nhất?",
        "Bao nhiêu creative thuộc chương trình Google Ad Grants?",
    ],
    "Nhà quảng cáo": [
        "Top 10 nhà quảng cáo nhiều creative nhất ở Đức?",
        "Zalando có bao nhiêu creative tại Đức? Đăng ký ở đâu, đã xác minh chưa?",
        "Top 5 nhà quảng cáo có trụ sở ở Việt Nam?",
        "Phân bố nhà quảng cáo theo nước đăng ký?",
    ],
    "Định dạng, chủ đề, tài trợ": [
        "Quảng cáo video chiếm bao nhiêu phần trăm ở Pháp?",
        "Chủ đề nào có nhiều quảng cáo video nhất?",
        "Top 10 chủ đề nhiều creative nhất?",
    ],
    "So sánh các nước": [
        "So sánh số creative VIDEO giữa DE, FR và ES.",
        "Có bao nhiêu creative chạy ở cả 3 nước? Bao nhiêu chỉ chạy ở Đức?",
        "Top chủ đề của từng nước?",
    ],
    "Theo thời gian": [
        "Mỗi ngày tháng 10 có bao nhiêu creative mới ở Pháp?",
        "Tuần nào trong tháng 10 có nhiều creative mới nhất ở Đức?",
        "Ngày 15/10 có bao nhiêu quảng cáo đang chạy ở Đức?",
    ],
    "Lượt hiển thị": [
        "Phân bố creative theo nhóm lượt hiển thị ở Đức?",
        "Nhà quảng cáo nào có nhiều creative trên 100.000 lượt hiển thị nhất ở Pháp?",
    ],
    "Xem chi tiết": [
        "Cho tôi xem 3 quảng cáo video mới nhất của Booking ở Pháp, kèm link.",
        "Dữ liệu cập nhật lần cuối khi nào? Tôi có thể hỏi những gì?",
    ],
}


def render():
    st.title(":material/menu_book: Hướng dẫn sử dụng")

    st.header(":material/dataset: Dữ liệu có gì")
    st.markdown("""
Dữ liệu lấy từ **Google Ads Transparency Center** (Google công khai trên BigQuery), đã nạp về database nội bộ.

- **Phạm vi:** quảng cáo hiển thị tại **Đức (DE), Pháp (FR), Tây Ban Nha (ES)** và có thời gian chạy
  **giao với 01–31/10/2026**. Quảng cáo bắt đầu từ 2023 nhưng vẫn chạy trong tháng 10 cũng được tính.
- **Nhà quảng cáo:** tên, nước đăng ký, đã được Google xác minh hay chưa.
- **Creative** (một mẫu quảng cáo): định dạng TEXT / IMAGE / VIDEO, chủ đề, đơn vị tài trợ, link xem quảng cáo.
- **Theo từng nước:** ngày Google ghi nhận lần đầu / lần cuối, khoảng lượt hiển thị (cận dưới – cận trên).
""")

    st.header(":material/lightbulb: Câu hỏi mẫu")
    st.caption("Có thể hỏi bằng tiếng Việt hoặc tiếng Anh, văn nói cũng được. Hỏi tiếp kiểu “còn ở Pháp thì sao?” "
               "trong cùng cuộc chat.")
    columns = st.columns(2)
    for i, (group, questions) in enumerate(EXAMPLES.items()):
        with columns[i % 2]:
            st.markdown(f"**{group}**")
            st.markdown("\n".join(f"- {q}" for q in questions))

    st.header(":material/calculate: Cách đọc số")
    st.markdown("""
- **Creative / nhà quảng cáo** được đếm **không trùng**. Một creative chạy ở nhiều nước nên **tổng toàn phạm vi
  nhỏ hơn tổng 3 nước cộng lại** (37,4 triệu creative so với 45,5 triệu lượt creative × nước).
- **“Creative mới” theo ngày/tuần** là ngày Google *ghi nhận lần đầu*, không phải số lượt hiển thị trong ngày.
- **“Đang chạy ngày X”** là con số tối đa: nguồn chỉ có ngày ghi nhận đầu và cuối, không có lịch chạy từng ngày.
- **“Gần nhất”, “tuần này”** tính theo dữ liệu (đến 31/10/2026), không theo ngày hôm nay.
- **Lượt hiển thị** chỉ có **khoảng** cho cả kỳ thống kê (ví dụ 1.000–2.000 lượt), nên không có số chính xác
  hay trung bình.
- Mỗi câu trả lời có ô **🔧 Đã gọi tool**: mở ra để xem chính xác đã tra gì và số liệu gốc.
""")

    st.header(":material/block: Không hỏi được")
    st.markdown("""
- Chi phí, ngân sách, click, CTR, doanh thu: nguồn không công bố.
- Các nước khác ngoài DE/FR/ES; quảng cáo không chạy trong tháng 10/2026.
- Nội dung, hình ảnh, đối tượng nhắm của quảng cáo (chỉ có link để tự mở xem).
- Sửa hoặc xóa dữ liệu: app chỉ đọc.
""")

    st.header(":material/folder: Dự án")
    st.markdown("""
Dự án gom các cuộc chat cùng chủ đề, giống thư mục. Bấm biểu tượng thư mục cạnh chữ **Dự án** ở thanh bên để tạo.

- **Hướng dẫn riêng** của dự án được gửi kèm cho model trong mọi cuộc chat của dự án. Ví dụ: *“Chỉ phân tích vùng
  DE, luôn trả lời bằng bảng”* — khi đó hỏi “top 5 chủ đề?” sẽ tự hiểu là ở Đức.
- **Chat mới trong dự án**: mở thư mục dự án ở thanh bên rồi bấm *Chat mới trong dự án*.
- **Chuyển cuộc chat** vào hoặc ra khỏi dự án: bấm **⋮** cạnh cuộc chat.
- **Sửa hoặc xóa dự án**: bấm biểu tượng bánh răng trong thư mục dự án. Khi xóa, có thể chọn xóa luôn các cuộc chat
  hoặc chuyển chúng ra ngoài.
""")

    st.header(":material/smart_toy: Chọn model")
    st.markdown("Bấm nút tên model ngay dưới ô nhập câu hỏi. **Đổi model bất cứ lúc nào**: model mới đọc lại "
                "toàn bộ cuộc chat nên hỏi tiếp được ngay. Nếu một model báo hết lượt hoặc lỗi mạng, chọn model "
                "khác rồi gửi lại.\n\nThanh bên trái là **lịch sử chat**: bấm để mở lại, biểu tượng thùng rác để "
                "xóa. Cuộc chat được lưu tự động sau mỗi câu trả lời (trên máy chạy app).")
    st.table([{"Model": m["label"], "Ghi chú": m["note"]} for m in config.MODELS])
    st.caption("Câu hỏi và kết quả tra cứu được gửi tới nhà cung cấp model đang chọn (DeepSeek, OpenRouter hoặc "
               "GitHub). Không nhập thông tin nhạy cảm.")
