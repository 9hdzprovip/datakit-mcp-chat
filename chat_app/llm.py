"""Vòng lặp tool calling với API chat kiểu OpenAI (DeepSeek, OpenRouter, GitHub Models).

Lịch sử chat là danh sách message chuẩn OpenAI (user / assistant kèm tool_calls / tool), dùng chung cho
mọi model. Vì vậy đổi model giữa chừng vẫn giữ nguyên ngữ cảnh: lượt sau chỉ gửi cùng lịch sử đó
cho model mới.
"""

import json
import time

from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI, RateLimitError

from chat_app.config import model_key

MAX_ROUNDS = 6           # số lần mô hình được gọi tool trong một câu hỏi
TOOL_RESULT_LIMIT = 30_000  # ký tự kết quả tool gửi lại cho mô hình


class ChatError(Exception):
    """Lỗi hiển thị được cho người dùng (thiếu key, hết lượt, mạng chặn...)."""


def _client(model):
    key = model_key(model)
    if not key:
        raise ChatError(f"Chưa có key cho {model['label']}: đặt {model['key_env']} trong .env hoặc librechat/.env.")
    return OpenAI(api_key=key, base_url=model["base_url"], timeout=120, max_retries=1)


def _create(client, model, messages, tools):
    try:
        return client.chat.completions.create(model=model["model"], messages=messages, tools=tools)
    except RateLimitError:
        raise ChatError(f"{model['label']} đang hết lượt hoặc bị giới hạn (429). Chọn model khác ở thanh bên "
                        "rồi gửi lại; cuộc chat vẫn giữ nguyên.") from None
    except APITimeoutError:
        raise ChatError(f"{model['label']} không trả lời trong 120 giây. Thử lại hoặc chọn model khác.") from None
    except APIConnectionError:
        raise ChatError(f"Không kết nối được {model['base_url']} (mạng chặn hoặc mất mạng). "
                        "Chọn model khác ở thanh bên.") from None
    except APIStatusError as exc:
        raise ChatError(f"{model['label']} báo lỗi {exc.status_code}: {str(exc)[:300]}") from None


def run_turn(model, system_prompt, history, tools, call_tool, on_tool=None):
    """Trả lời câu hỏi cuối trong `history`; gọi tool khi mô hình yêu cầu.

    history: các message trước đó (không gồm system), câu hỏi mới ở cuối. Hàm không sửa history mà
    trả về các message mới để nơi gọi nối vào.
    call_tool(name, args) -> (text, is_error, seconds); on_tool(record) được gọi sau mỗi lần gọi tool.
    Trả (new_messages, answer, tool_records).
    """
    client = _client(model)
    messages = [{"role": "system", "content": system_prompt}, *history]
    new_messages, records = [], []
    for _ in range(MAX_ROUNDS):
        message = _create(client, model, messages, tools).choices[0].message
        if not message.tool_calls:
            final = {"role": "assistant", "content": message.content or ""}
            new_messages.append(final)
            return new_messages, final["content"], records

        assistant = {"role": "assistant", "content": message.content or "",
                     "tool_calls": [{"id": c.id, "type": "function",
                                     "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                    for c in message.tool_calls]}
        # Model suy luận của DeepSeek cần nhận lại reasoning_content trong cùng một lượt có gọi tool.
        # Chỉ gửi kèm trong lượt này, không lưu vào lịch sử (model khác có thể không nhận trường này).
        reasoning = (message.model_extra or {}).get("reasoning_content")
        messages.append({**assistant, "reasoning_content": reasoning} if reasoning else assistant)
        new_messages.append(assistant)

        for call in message.tool_calls:
            started = time.monotonic()
            try:
                args = json.loads(call.function.arguments or "{}")
                text, is_error, seconds = call_tool(call.function.name, args)
            except json.JSONDecodeError:
                args, is_error = call.function.arguments, True
                text = "Tham số không phải JSON hợp lệ; hãy gọi lại với JSON đúng."
                seconds = round(time.monotonic() - started, 1)
            record = {"name": call.function.name, "args": args, "seconds": seconds,
                      "error": is_error, "result": text}
            records.append(record)
            if on_tool:
                on_tool(record)
            tool_message = {"role": "tool", "tool_call_id": call.id, "content": text[:TOOL_RESULT_LIMIT]}
            messages.append(tool_message)
            new_messages.append(tool_message)

    answer = (f"Đã gọi tool {MAX_ROUNDS} lần mà chưa có câu trả lời. Hãy hỏi cụ thể hơn "
              "(ví dụ nêu rõ vùng, khoảng ngày hoặc nhóm cần xem).")
    new_messages.append({"role": "assistant", "content": answer})
    return new_messages, answer, records
