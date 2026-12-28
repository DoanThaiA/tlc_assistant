"""Trang "Hướng dẫn sử dụng": nội dung theo vai trò + ảnh minh hoạ + thông tin liên hệ.

Nội dung mặc định nằm ở content.py. Khi admin sửa trên trang, toàn bộ nội dung được lưu ở app_settings và thay cho bản
mặc định (tới khi bấm "Khôi phục mặc định"). Thông tin riêng của công ty (Gmail, tài khoản Zalo, người hỗ trợ) KHÔNG để
trong mã nguồn mà do admin nhập trên trang.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import re
import secrets
from importlib import resources
from typing import Any

from PIL import Image

from .. import db
from . import markup
from .content import _SIZES, CHAPTERS

_INFO_KEY, _GUIDE_KEY = "guide_info", "guide_chapters"
INFO_FIELDS = {
    "gmail": "Gmail nhận báo cáo",
    "zalo": "Tài khoản Zalo của trợ lý",
    "support": "Người hỗ trợ kỹ thuật (tên, điện thoại)",
}
_MAX_TITLE, _MAX_TEXT, _MAX_PARTS, _MAX_IMAGES = 150, 50_000, 200, 200
_MAX_IMAGE_BYTES, _MAX_PIXELS, _IMAGE_WIDTH = 10 * 1024 * 1024, 40_000_000, 1400


# ---------------------------------------------------------------------------
# Nội dung
# ---------------------------------------------------------------------------
def _part(src: dict, text: str) -> dict:
    out = {"id": src["id"], "title": src["title"], "text": text}
    return {**out, "role": "admin"} if src.get("role") == "admin" else out


def _default() -> list[dict]:
    return [{**_part(ch, markup.to_text(ch["blocks"])),
             "sections": [_part(s, markup.to_text(s["blocks"])) for s in ch.get("sections", [])]} for ch in CHAPTERS]


def _stored() -> list[dict] | None:
    return db.get_setting(_GUIDE_KEY, None) or None


def _version(chapters: list[dict]) -> str:
    return hashlib.sha256(json.dumps(chapters, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _size(name: str) -> tuple[int, int] | None:
    if name.removesuffix(".webp") in _SIZES:
        return _SIZES[name.removesuffix(".webp")]
    with db.connect() as conn:
        row = conn.execute("SELECT width, height FROM guide_images WHERE name=?", (name,)).fetchone()
    return (row["width"], row["height"]) if row else None


def preview(text: Any) -> list[dict]:
    return markup.parse(_clean_text(text), _size)


def _render(chapters: list[dict], role: str, with_text: bool = False) -> list[dict]:
    out = []
    for part in chapters:
        if part.get("role", role) != role:
            continue
        blocks = [b for b in markup.parse(part["text"], _size) if b.get("role", role) == role]
        item = {"id": part["id"], "title": part["title"], "blocks": blocks}
        if with_text:
            item |= {"text": part["text"], "role": part.get("role")}
        if "sections" in part:
            item["sections"] = _render(part["sections"], role, with_text)
        out.append(item)
    return out


def content(role: str) -> dict:
    return {"chapters": _render(_stored() or _default(), role), "info": info()}


def editable() -> dict:
    stored = _stored()
    chapters = stored or _default()
    return {"chapters": _render(chapters, "admin", with_text=True), "info": info(),
            "version": _version(chapters), "customized": bool(stored)}


def _clean_text(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Nội dung phải là chữ")
    text = db.nfc(value).replace("\r\n", "\n").strip()
    if len(text) > _MAX_TEXT:
        raise ValueError(f"Nội dung một mục tối đa {_MAX_TEXT} ký tự")
    return text


def _clean_part(src: Any, seen: set[str]) -> dict:
    if not isinstance(src, dict):
        raise ValueError("Mục không hợp lệ")
    title = " ".join(db.nfc(str(src.get("title") or "")).split())
    if not title:
        raise ValueError("Tên mục không được để trống")
    if len(title) > _MAX_TITLE:
        raise ValueError(f"Tên mục tối đa {_MAX_TITLE} ký tự")
    pid = str(src.get("id") or "")
    if not re.fullmatch(r"[a-z0-9-]{1,40}", pid):
        pid = "m-" + secrets.token_hex(4)
    if pid in seen:
        raise ValueError(f"Trùng mã mục: {pid}")
    seen.add(pid)
    if len(seen) > _MAX_PARTS:
        raise ValueError(f"Tối đa {_MAX_PARTS} mục")
    return _part({"id": pid, "title": title, "role": src.get("role")}, _clean_text(src.get("text") or ""))


def save(data: dict[str, Any]) -> dict:
    chapters = data.get("chapters")
    if not isinstance(chapters, list) or not chapters:
        raise ValueError("Hướng dẫn phải có ít nhất một chương")
    if data.get("version") != _version(_stored() or _default()):
        raise db.Conflict("Hướng dẫn vừa được sửa ở nơi khác. Tải lại trang rồi sửa lại.")
    seen: set[str] = set()
    clean = []
    for ch in chapters:
        part = _clean_part(ch, seen)
        sections = ch.get("sections") or []
        if not isinstance(sections, list):
            raise ValueError("Danh sách mục không hợp lệ")
        part["sections"] = [_clean_part(s, seen) for s in sections]
        clean.append(part)
    db.set_setting(_GUIDE_KEY, clean)
    return editable()


def reset() -> dict:
    db.set_setting(_GUIDE_KEY, None)
    return editable()


# ---------------------------------------------------------------------------
# Thông tin truy cập
# ---------------------------------------------------------------------------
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


# ---------------------------------------------------------------------------
# Ảnh
# ---------------------------------------------------------------------------
def _image_names(role: str) -> set[str]:
    return {b["name"] for ch in _render(_stored() or _default(), role)
            for part in (ch, *ch["sections"]) for b in part["blocks"] if b["kind"] == "img"}


def image(name: str, role: str) -> bytes | None:
    if not re.fullmatch(r"[a-z0-9-]+\.webp", name):
        return None
    if role != "admin" and name not in _image_names(role):
        return None
    if name.removesuffix(".webp") in _SIZES:
        return resources.files(__package__).joinpath(name).read_bytes()
    with db.connect() as conn:
        row = conn.execute("SELECT data FROM guide_images WHERE name=?", (name,)).fetchone()
    return row["data"] if row else None


def add_image(data: Any) -> dict:
    """Nhận ảnh base64, thu nhỏ và mã hoá lại thành WebP (bỏ luôn dữ liệu ẩn trong ảnh gốc)."""
    try:
        raw = base64.b64decode(str(data or ""), validate=True)
    except (binascii.Error, ValueError) as e:
        raise ValueError("Ảnh không hợp lệ") from e
    if len(raw) > _MAX_IMAGE_BYTES:
        raise ValueError("Ảnh tối đa 10 MB")
    try:
        with Image.open(io.BytesIO(raw), formats=("PNG", "JPEG", "WEBP")) as im:
            if im.width * im.height > _MAX_PIXELS:
                raise ValueError("Ảnh quá lớn")
            im = im.convert("RGBA" if im.has_transparency_data else "RGB")
            if im.width > _IMAGE_WIDTH:
                im = im.resize((_IMAGE_WIDTH, max(1, round(im.height * _IMAGE_WIDTH / im.width))), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, "WEBP", quality=82)
            size = im.size
    except (OSError, SyntaxError, Image.DecompressionBombError) as e:
        raise ValueError("Không đọc được ảnh. Dùng ảnh PNG, JPG hoặc WebP.") from e
    name = f"anh-{secrets.token_hex(6)}.webp"
    with db.connect() as conn:
        if conn.execute("SELECT COUNT(*) FROM guide_images").fetchone()[0] >= _MAX_IMAGES:
            raise ValueError(f"Đã đủ {_MAX_IMAGES} ảnh")
        conn.execute("INSERT INTO guide_images(name, width, height, data) VALUES(?,?,?,?)", (name, *size, buf.getvalue()))
    return {"name": name, "width": size[0], "height": size[1]}
