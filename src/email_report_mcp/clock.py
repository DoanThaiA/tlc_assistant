"""Đồng hồ chung (múi giờ cấu hình). Mọi nơi lấy giờ qua now() để test và dữ liệu demo đặt được thời điểm giả."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from typing import Iterator

from .config import settings

_frozen: datetime | None = None
_local: ContextVar[datetime | None] = ContextVar("clock_at", default=None)


def now() -> datetime:
    return _local.get() or _frozen or datetime.now(settings.timezone)


def freeze(at: datetime | None) -> None:
    """Chỉ dùng trong test: cố định giờ cho CẢ tiến trình (None = chạy lại bình thường)."""
    global _frozen
    _frozen = at


@contextmanager
def at(moment: datetime) -> Iterator[None]:
    """Đặt giờ giả cho riêng luồng đang chạy (dữ liệu demo ghi lùi về quá khứ), các luồng khác không ảnh hưởng."""
    token = _local.set(moment)
    try:
        yield
    finally:
        _local.reset(token)
