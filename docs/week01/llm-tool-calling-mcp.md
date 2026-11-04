# LLM, tool calling và MCP

## 1. Khái niệm

- **LLM** nhận hội thoại và sinh phản hồi. Token là đơn vị xử lý văn bản; context window giới hạn lượng thông tin model nhận trong một lượt.
- **System prompt** hướng dẫn vai trò và cách trả lời. Phản hồi vẫn cần đối chiếu dữ liệu thực.
- **Tool calling**: model đề xuất tên hàm và tham số; ứng dụng thực thi rồi gửi kết quả về cho model.
- **MCP** là giao thức kết nối ứng dụng AI với công cụ và dữ liệu, giúp dùng lại server ở nhiều ứng dụng.

## 2. Vai trò và luồng gọi tool

- **Host**: ứng dụng AI, ví dụ Claude Desktop.
- **Client**: thành phần trong host quản lý kết nối MCP tới server.
- **Server**: chương trình cung cấp tools, resources và prompts.
- **Tools** là hàm có thể gọi; **resources** cung cấp nội dung/ngữ cảnh; **prompts** là mẫu tương tác.
- **stdio** trao đổi qua đầu vào/đầu ra tiến trình; **Streamable HTTP** trao đổi qua HTTP.

```text
Người dùng hỏi → Host gửi câu hỏi và mô tả tool cho LLM
LLM đề xuất tool + tham số → Client gửi yêu cầu tới MCP server
Server chạy tool → trả kết quả → Host gửi lại LLM → câu trả lời
```

Trong DAC: crawler lấy BigQuery về PostgreSQL; MCP truy vấn PostgreSQL local để trả số liệu cho chat.

## 3. Thực hành

- Lịch sử học có bài gọi phép cộng bằng MCP Inspector và cấu hình filesystem trong Claude Desktop.
- Có bài Hello MCP riêng ở `D:\mcp-hello`; chưa đưa vào repo này.
- Cần lưu kết quả gọi tool và log minh họa filesystem.
- Cần chạy API với hàm giả `get_weather`, ghi model, độ trễ và số lần đúng/tổng số lần thử. Chưa có số đo để báo cáo.

Tham khảo: [MCP](https://modelcontextprotocol.io/docs/getting-started/intro).
