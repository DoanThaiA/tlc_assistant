"""Dòng email: cột trả về, bảng nối, chỉ mục toàn văn."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from .core import connect
from .text import norm, tags_list


def _index_fts(conn: sqlite3.Connection, rid: int) -> None:
    """Đánh chỉ mục lại 1 email (email đã loại thì chỉ xoá khỏi chỉ mục)."""
    conn.execute("DELETE FROM reports_fts WHERE rowid=?", (rid,))
    r = conn.execute("SELECT * FROM reports WHERE id=?", (rid,)).fetchone()
    if not r or r["status"] == "discarded":
        return
    atts = json.loads(r["attachments"] or "[]")
    att = " ".join(a.get("name", "") for a in atts)
    att_text = "\n".join(a["text"] for a in atts if a.get("text"))
    conn.execute(
        "INSERT INTO reports_fts(rowid, subject, body, sender) VALUES (?,?,?,?)",
        (
            rid,
            norm(" ".join(filter(None, [r["subject"], att, (r["tags"] or "").replace(",", " "),
                                        (r["category"] or "").replace("_", " ")]))),
            norm(" ".join(filter(None, [r["summary"], r["body_text"], att_text]))),
            norm(f"{r['sender_name'] or ''} {r['sender_email']}"),
        ),
    )


def _att_brief(atts: list[dict], max_chars: int) -> list[dict]:
    """Đính kèm rút gọn cho danh sách: tên, trạng thái đọc, văn bản (cắt bớt)."""
    from ..attachments import describe

    out = []
    for a in atts:
        d: dict[str, Any] = {"name": a.get("name"), "read_status": describe(a)}
        text = a.get("text") or ""
        if text:
            d["text"] = text if len(text) <= max_chars else text[:max_chars] + "\n…[đã cắt, xem đủ bằng get_report]"
            d["text_length"] = len(text)
        out.append(d)
    return out


_REPORT_COLS = """
    r.id, r.report_date, r.sent_at, r.sender_email,
    COALESCE(e.name, r.sender_name, r.sender_email) AS employee_name,
    e.department, r.subject, r.source, r.status, r.category, r.tags, r.summary, r.thread_id, r.important
"""

_JOIN = "FROM reports r LEFT JOIN employees e ON e.email = r.sender_email"


def _out(row: sqlite3.Row | dict) -> dict:
    d = dict(row)
    if "tags" in d:
        d["tags"] = tags_list(d["tags"])
    if "attachments" in d and isinstance(d["attachments"], str):
        d["attachments"] = json.loads(d["attachments"] or "[]")
    if "important" in d:
        d["important"] = bool(d["important"])
    return d


def get_report(report_id: int) -> dict | None:
    with connect() as conn:
        row = conn.execute(
            f"SELECT {_REPORT_COLS}, r.body_text, r.attachments, r.to_addrs, r.cc_addrs, r.message_id, "
            f"r.sender_name, r.created_at, r.labels, r.reviewed_at, r.review_note {_JOIN} WHERE r.id = ?",
            (report_id,),
        ).fetchone()
    if not row:
        return None
    d = _out(row)
    from ..attachments import describe

    for a in d.get("attachments") or []:
        a["read_status"] = describe(a)
    return d
