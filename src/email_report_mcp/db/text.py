"""Chuẩn hoá tiếng Việt: bỏ dấu để tìm kiếm, khớp tên người, tag."""

from __future__ import annotations

import re
import unicodedata
from typing import Any


def _fold_char(c: str) -> str:
    if c in "đĐ":
        return "d"
    base = unicodedata.normalize("NFD", c)[0]
    if unicodedata.combining(base):
        return " "
    return base.lower()


def norm(text: str | None) -> str:
    """Bỏ dấu + chữ thường, GIỮ NGUYÊN độ dài so với chuỗi NFC (để cắt snippet)."""
    if not text:
        return ""
    text = unicodedata.normalize("NFC", text)
    return "".join(_fold_char(c) for c in text)


def nfc(text: str | None) -> str:
    return unicodedata.normalize("NFC", text or "")


def person_match(query: str | None, name: str | None, email: str | None, department: str | None = None) -> bool:
    """Người gửi khớp bộ lọc: email (hoặc một phần có '@' / '.'), phòng ban, hoặc TỪ trong tên.
    'an' khớp 'Lê An' nhưng không khớp 'Lan' / 'Thanh'; từ >= 3 ký tự khớp cả phần đầu ('ngu' -> 'Nguyễn')."""
    q = norm(query).strip()
    if not q:
        return True
    mail = (email or "").lower()
    if "@" in q or "." in q:
        return q in mail
    if q == norm(department).strip():
        return True
    text = " ".join(re.findall(r"\w+", norm(name)))
    hay = [f" {text} ", " " + re.sub(r"[^a-z0-9]+", " ", mail.split("@")[0]) + " "]
    words = " ".join(re.findall(r"\w+", q))
    needle = f" {words}" if len(words.split()[-1] if words else "") >= 3 else f" {words} "
    return bool(words) and any(needle in h for h in hay)


def norm_tags(tags: Any) -> str | None:
    """['Hợp đồng ABC', 'gấp'] hoặc 'a, b' -> ',hop-dong-abc,gap,' (không dấu, gạch nối)."""
    if tags is None:
        return None
    items = tags.split(",") if isinstance(tags, str) else list(tags)
    out: list[str] = []
    for t in items:
        slug = re.sub(r"[^a-z0-9]+", "-", norm(str(t)).strip()).strip("-")
        if slug and slug not in out:
            out.append(slug)
    return ("," + ",".join(out) + ",") if out else None


def tags_list(raw: str | None) -> list[str]:
    return [t for t in (raw or "").split(",") if t]


def fts_term(token: str) -> str:
    """Từ ngắn (âm tiết tiếng Việt: gia, bao, tien...) khớp CHÍNH XÁC để 'gia' không khớp 'giai',
    'tien' không khớp 'tieng'; từ dài (tiếng Anh, mã số) khớp tiền tố ('report' khớp 'reports')."""
    return f'"{token}"*' if len(token) >= 5 else f'"{token}"'


def _phrases(keywords: list[str]) -> list[str]:
    out: list[str] = []
    for k in keywords:
        p = " ".join(re.findall(r"\w+", norm(k)))
        if p and p not in out:
            out.append(p)
    return out
