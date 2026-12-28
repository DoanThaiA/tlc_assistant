"""Gọi Claude qua SDK chính thức của Anthropic (Messages API, streaming, công cụ tự chạy ở máy chủ này).

Dùng vòng lặp tự viết thay vì Managed Agents vì hành động gửi tin / sửa dữ liệu phải chờ người dùng duyệt và dữ liệu
nằm trong CSDL tại chỗ.
"""

from __future__ import annotations

import logging
from typing import Any, AsyncIterator

import anthropic

from ..config import settings
from .provider import ProviderError, Reply, Status, TextDelta

log = logging.getLogger("email_report_mcp.assistant")

BETAS = ["server-side-fallback-2026-07-01", "thinking-display-titles-2026-12-01"]
MAX_TOKENS = 64_000
JSON_RETRIES = 2


def has_credentials() -> bool:
    """Có khoá trong môi trường hoặc phiên `ant auth login` không (chỉ xem, không gọi mạng)."""
    try:
        c = anthropic.AsyncAnthropic()
    except Exception:  # noqa: BLE001 - hồ sơ đăng nhập hỏng
        return False
    return bool(c.api_key or c.auth_token or getattr(c, "credentials", None))


class ClaudeProvider:
    name = "anthropic"

    def __init__(self, model: str | None = None, client: anthropic.AsyncAnthropic | None = None):
        self.model = model or settings.llm_model
        self._client = client or anthropic.AsyncAnthropic()

    async def stream(self, system: str, tools: list[dict],
                     messages: list[dict]) -> AsyncIterator[TextDelta | Status | Reply]:
        request: dict[str, Any] = {
            "model": self.model, "max_tokens": MAX_TOKENS, "messages": messages, "betas": BETAS,
            "system": [{"type": "text", "text": system}],
            "tools": [t | {"eager_input_streaming": True} for t in tools],
            "cache_control": {"type": "ephemeral"},
            "thinking": {"type": "adaptive", "display": "titles"},
            "output_config": {"effort": settings.llm_effort},
            "fallbacks": "default",   # bộ lọc an toàn từ chối thì API tự thử mô hình dự phòng
        }
        for attempt in range(JSON_RETRIES + 1):
            try:
                async with self._client.beta.messages.stream(**request) as stream:
                    async for event in stream:
                        if event.type == "text":
                            yield TextDelta(event.text)
                        elif event.type == "thinking" and event.thinking.strip():
                            yield Status(event.thinking.strip().splitlines()[-1])
                    final = await stream.get_final_message()
                yield Reply([b.to_dict(mode="json") for b in final.content], final.stop_reason or "end_turn",
                            {"input": final.usage.input_tokens, "output": final.usage.output_tokens,
                             "cached": final.usage.cache_read_input_tokens or 0})
                return
            except anthropic.APIError as e:
                raise ProviderError(explain(e)) from e
            except anthropic.AnthropicError as e:
                raise ProviderError(f"Chưa đăng nhập được Claude: {e}") from e
            except ValueError as e:   # tham số công cụ không phải JSON hợp lệ
                log.warning("Claude trả tham số công cụ hỏng, gọi lại (%s): %s", attempt + 1, str(e)[:200])
        raise ProviderError("Claude trả dữ liệu lỗi nhiều lần liên tiếp. Thử hỏi lại.")


def explain(e: anthropic.APIError) -> str:
    """Lỗi API -> câu tiếng Việt nói rõ phải làm gì."""
    if isinstance(e, anthropic.APITimeoutError):
        return "Claude phản hồi quá lâu. Thử lại sau ít phút."
    if isinstance(e, anthropic.APIConnectionError):
        return "Không kết nối được tới Claude. Kiểm tra mạng của máy chủ."
    if isinstance(e, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        return "Khoá Anthropic sai, hết hạn hoặc không có quyền. Kiểm tra ANTHROPIC_API_KEY hoặc đăng nhập lại."
    if isinstance(e, anthropic.RateLimitError):
        return "Đang gọi Claude quá nhanh. Đợi khoảng một phút rồi thử lại."
    if isinstance(e, anthropic.OverloadedError):
        return "Claude đang quá tải. Thử lại sau ít phút."
    text = str(getattr(e, "message", e))
    if "credit balance" in text.lower() or isinstance(e, anthropic.PaymentRequiredError):
        return "Tài khoản Anthropic hết tiền. Nạp thêm trong Console rồi thử lại."
    log.warning("Lỗi Claude API: %s", text[:500])
    return f"Claude báo lỗi: {text[:300]}"
