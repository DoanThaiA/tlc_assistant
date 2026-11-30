"""Trang "Hướng dẫn sử dụng": nội dung theo vai trò + ảnh minh hoạ + thông tin liên hệ.

Nội dung nằm ở content.py. Thông tin riêng của công ty (Gmail, tài khoản Zalo, người hỗ trợ) KHÔNG để trong mã nguồn
mà do admin nhập trên trang, lưu ở app_settings.
"""

from __future__ import annotations

import re
from importlib import resources
from typing import Any

from .. import db
from .content import CHAPTERS

_INFO_KEY = "guide_info"
INFO_FIELDS = {
    "gmail": "Gmail nhận báo cáo",
    "zalo": "Tài khoản Zalo của trợ lý",
    "support": "Người hỗ trợ kỹ thuật (tên, điện thoại)",
}


def _visible(items: list[dict], role: str) -> list[dict]:
    """Bỏ mục / khối không dành cho vai trò này, và bỏ khoá "role" khỏi dữ liệu trả về."""
    out = []
    for it in items:
        if it.get("role", role) != role:
            continue
        it = {k: v for k, v in it.items() if k != "role"}
        for key in ("sections", "blocks"):
            if key in it:
                it[key] = _visible(it[key], role)
        out.append(it)
    return out


def info() -> list[dict]:
    saved = db.get_setting(_INFO_KEY, {}) or {}
    return [{"key": k, "label": label, "value": saved.get(k, "")} for k, label in INFO_FIELDS.items()]


def save_info(data: dict[str, Any]) -> list[dict]:
    saved = db.get_setting(_INFO_KEY, {}) or {}
    for k in INFO_FIELDS:
        if k in data:
            value = db.nfc(str(data[k] or "")).strip()
            if len(value) > 200:
                raise ValueError(f"{INFO_FIELDS[k]}: tối đa 200 ký tự")
            saved[k] = value
    db.set_setting(_INFO_KEY, saved)
    return info()


def content(role: str) -> dict:
    return {"chapters": _visible(CHAPTERS, role), "info": info()}


def _image_names(role: str) -> set[str]:
    return {b["name"] for ch in _visible(CHAPTERS, role)
            for part in (ch, *ch.get("sections", [])) for b in part.get("blocks", []) if b["kind"] == "img"}


def image(name: str, role: str) -> bytes | None:
    if not re.fullmatch(r"[a-z-]+\.webp", name) or name not in _image_names(role):
        return None
    return resources.files(__package__).joinpath(name).read_bytes()
