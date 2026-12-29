"""Tài liệu đính kèm cuộc họp: giữ file gốc để mở lại, đọc chữ bên trong để tìm theo ô "Cần chốt" và đưa cho trợ lý.

Đọc được các loại file như đính kèm email (xem attachments.py). Ảnh, PDF scan chờ OCR ở luồng nền (ocr.py).
"""

from __future__ import annotations

import base64
import binascii
import re
import sqlite3
from typing import Any

from .. import attachments, db
from ..db import connect
from .common import delete as _delete, fetch, text, write

MAX_BYTES = 12 * 1024 * 1024       # base64 phình thêm 1/3, vẫn lọt giới hạn 20 MB mỗi lần gửi của nginx
MAX_FILES = 10
MAX_TEXT = 200_000
PART = 30_000                      # số ký tự đưa cho trợ lý mỗi lần đọc
_BRIEF = "id, meeting_id, name, size, status, note, created_at, length(coalesce(text, '')) AS chars"


def _out(r: sqlite3.Row) -> dict:
    return dict(r) | {"status_name": attachments.STATUS_LABEL.get(r["status"], r["status"])}


def _name(value: Any) -> str:
    """Bỏ đường dẫn và ký tự điều khiển, giữ đuôi file."""
    n = re.sub(r"[\x00-\x1f\x7f]", "", re.split(r"[\\/]", str(value or ""))[-1]).strip()
    return text(n, "tên file", 200, required=True)  # type: ignore[return-value]


def add(meeting_id: int, data: dict, actor: str = "") -> dict:
    """data: {"name", "mime_type", "data": base64}. File không đọc được chữ vẫn lưu, kèm lý do."""
    name = _name(data.get("name"))
    try:
        raw = base64.b64decode(str(data.get("data") or ""), validate=True)
    except (binascii.Error, ValueError) as e:
        raise ValueError("Nội dung file không hợp lệ") from e
    if not raw:
        raise ValueError(f"{name} là file trống")
    if len(raw) > MAX_BYTES:
        raise ValueError(f"{name} quá lớn, tối đa {MAX_BYTES // 1024 // 1024} MB mỗi file")

    def room(conn: sqlite3.Connection) -> None:
        fetch(conn, "ceo_meetings", meeting_id, "cuộc họp")
        names = [r[0] for r in conn.execute("SELECT name FROM ceo_meeting_files WHERE meeting_id=?", (meeting_id,))]
        if name in names:
            raise db.Conflict(f"Cuộc họp đã có file {name}. Xoá bản cũ trước, hoặc đổi tên file.")
        if len(names) >= MAX_FILES:
            raise ValueError(f"Mỗi cuộc họp tối đa {MAX_FILES} tài liệu")

    with connect() as conn:            # xem trước cho đỡ công đọc file
        room(conn)
    mime = str(data.get("mime_type") or "")[:200]
    first, *inside = attachments.process_list([{"name": name, "mime_type": mime, "data": data["data"]}])
    parts = [first.get("text") or "", *(f"[{a['name']}]\n{a['text']}" for a in inside if a.get("text"))]
    body = "\n\n".join(p for p in parts if p)
    pending = first["status"] == "ocr_pending"
    values = {"meeting_id": meeting_id, "name": name, "mime_type": mime, "size": len(raw), "data": raw, "text": body[:MAX_TEXT] or None,
              "status": "ok" if body and not pending else first["status"], "note": first.get("note"), "created_by": actor,
              "next_try_at": db._now() if pending else None}
    with connect() as conn:
        room(conn)
        fid = write(conn, "ceo_meeting_files", values, None)
        return _out(conn.execute(f"SELECT {_BRIEF} FROM ceo_meeting_files WHERE id=?", (fid,)).fetchone())


def listing(meeting_id: int) -> list[dict]:
    with connect() as conn:
        return [_out(r) for r in conn.execute(f"SELECT {_BRIEF} FROM ceo_meeting_files WHERE meeting_id=? ORDER BY id", (meeting_id,))]


def get(file_id: int) -> dict | None:
    """Kèm chữ đã đọc, không kèm file gốc."""
    with connect() as conn:
        r = conn.execute(f"SELECT {_BRIEF}, text FROM ceo_meeting_files WHERE id=?", (file_id,)).fetchone()
        return _out(r) if r else None


def content(file_id: int) -> tuple[str, bytes] | None:
    with connect() as conn:
        r = conn.execute("SELECT name, data FROM ceo_meeting_files WHERE id=?", (file_id,)).fetchone()
        return (r["name"], bytes(r["data"])) if r else None


def remove(file_id: int) -> bool:
    return _delete("ceo_meeting_files", file_id)


def read(file_id: int, offset: int = 0, limit: int = PART) -> dict:
    """Một đoạn chữ của file, cho trợ lý. next_offset: còn nữa thì đọc tiếp từ đây."""
    f = get(file_id)
    if not f:
        raise ValueError(f"Không có tài liệu #{file_id}")
    whole = f.pop("text") or ""
    end = max(0, offset) + limit
    return {k: f[k] for k in ("id", "name", "status_name", "note", "chars")} | {
        "text": whole[max(0, offset):end], "next_offset": end if end < len(whole) else None}


def with_text(meeting_id: int) -> list[dict]:
    """Mọi tài liệu của cuộc họp, chia đều phần chữ để vừa một lần đọc."""
    rows = listing(meeting_id)
    return [read(f["id"], 0, PART // len(rows)) for f in rows]
