"""Giao diện chung của "bộ não": Claude thật (claude.py) hoặc mô phỏng không cần khoá (offline.py).

Vòng lặp trợ lý (engine.py) chỉ biết các kiểu ở đây, nên thêm nhà cung cấp LLM khác chỉ cần thêm một lớp Provider.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Protocol


@dataclass
class TextDelta:
    """Một mẩu câu trả lời, hiện ngay lên màn hình."""
    text: str


@dataclass
class Status:
    """Dòng trạng thái ngắn trong lúc suy nghĩ ("Đang đối chiếu email và Zalo...")."""
    text: str


@dataclass
class Reply:
    """Lượt trả lời hoàn chỉnh: khối nội dung nguyên bản (gửi lại y nguyên ở lượt sau) + lý do dừng."""
    content: list[dict[str, Any]]
    stop_reason: str
    usage: dict[str, int] = field(default_factory=dict)


class ProviderError(Exception):
    """Lỗi gọi LLM, thông báo đã viết cho người dùng đọc."""


class Provider(Protocol):
    name: str       # lưu theo hội thoại: anthropic | offline
    model: str

    def stream(self, system: str, tools: list[dict], messages: list[dict]) -> AsyncIterator[TextDelta | Status | Reply]:
        ...
