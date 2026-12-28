"""Lưu, sửa, duyệt và xoá email báo cáo."""

from __future__ import annotations

import json
import sqlite3
from datetime import timedelta
from typing import Any

from .. import clock
from .core import _check_date, _now, categories, connect
from .employees import _EMAIL_OK
from .rows import _att_brief, _index_fts, _JOIN, _out, get_report
from .schema import STATUSES
from .text import nfc, norm_tags


def _split_ocr(atts: list[dict]) -> tuple[list[dict], list[tuple[int, str, str, bytes]]]:
    """Tách nội dung file cần OCR (khoá "_ocr") khỏi danh sách đính kèm sẽ lưu JSON."""
    clean, blobs = [], []
    for i, a in enumerate(atts or []):
        a = dict(a)
        data = a.pop("_ocr", None)
        if data:
            blobs.append((i, a.get("name") or "", a.get("mime_type") or "", data))
        clean.append(a)
    return clean, blobs


def _enqueue_ocr(conn: sqlite3.Connection, rid: int, blobs: list[tuple[int, str, str, bytes]]) -> None:
    from .. import ocr

    for i, name, mime, data in blobs:
        ocr.enqueue(conn, rid, i, name, mime, data)


def insert_report(r: dict[str, Any]) -> int | None:
    """Lưu 1 email. Trả về id mới, hoặc None nếu đã tồn tại (trùng message_id)."""
    status = r.get("status") or "kept"
    if status not in STATUSES:
        raise ValueError(f"status không hợp lệ: {status}")
    atts, blobs = _split_ocr(r.get("attachments") or [])
    with connect() as conn:
        cur = conn.execute(
            """INSERT OR IGNORE INTO reports
               (message_id, source, sender_email, sender_name, subject, report_date, sent_at,
                body_text, attachments, to_addrs, cc_addrs, status, category, tags, summary,
                thread_id, labels, reviewed_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                r["message_id"],
                r.get("source"),
                r["sender_email"].lower(),
                nfc(r.get("sender_name")) or None,
                nfc(r.get("subject")),
                r["report_date"],
                r.get("sent_at"),
                nfc(r.get("body_text")),
                json.dumps(atts, ensure_ascii=False),
                r.get("to_addrs"),
                r.get("cc_addrs"),
                status,
                r.get("category") or None,
                norm_tags(r.get("tags")),
                nfc(r.get("summary")) or None,
                r.get("thread_id") or None,
                r.get("labels") or None,
                _now() if status == "kept" and r.get("category") else None,
            ),
        )
        if cur.rowcount == 0:
            return None
        rid = cur.lastrowid
        _index_fts(conn, rid)
        _enqueue_ocr(conn, rid, blobs)
        return rid


def merge_attachments(rid: int, new: list[dict]) -> bool:
    """Bổ sung văn bản file đính kèm cho email đã có (email gửi lại kèm nội dung file).
    Chỉ thay file chưa có văn bản; email đã loại thì bỏ qua. Trả về True nếu có thay đổi."""
    with connect() as conn:
        row = conn.execute("SELECT status, attachments FROM reports WHERE id=?", (rid,)).fetchone()
        if not row or row["status"] == "discarded":
            return False
        old = json.loads(row["attachments"] or "[]")
        new, blobs = _split_ocr(new)
        data_of = {i: (name, mime, data) for i, name, mime, data in blobs}
        changed = False
        queued: list[tuple[int, str, str, bytes]] = []
        for k, a in enumerate(new):
            if not a.get("text") and k not in data_of:
                continue
            same = next((o for o in old if o.get("name") == a.get("name") and not o.get("text")
                         and o.get("status") != "ocr_pending"), None)
            if same is not None:
                pos = old.index(same)
                old[pos] = a
            elif not any(o.get("name") == a.get("name") for o in old):
                pos = len(old)
                old.append(a)
            else:
                continue
            changed = True
            if k in data_of:
                queued.append((pos, *data_of[k]))
        if changed:
            conn.execute("UPDATE reports SET attachments=? WHERE id=?", (json.dumps(old, ensure_ascii=False), rid))
            _index_fts(conn, rid)
            _enqueue_ocr(conn, rid, queued)
        return changed


def refresh_content(rid: int, body: str | None, sender_email: str | None = None,
                    sender_name: str | None = None) -> bool:
    """Email được gửi lại (Apps Script backfillEmails): cập nhật nội dung nếu bản mới ĐẦY ĐỦ HƠN bản đã lưu
    (vd thư chuyển tiếp trước đây bị cắt mất thư gốc), sửa địa chỉ người gửi trước đây lưu kèm dấu nháy.
    Email đã loại thì bỏ qua. Trả về True nếu có thay đổi."""
    body = nfc(body) or ""
    with connect() as conn:
        row = conn.execute("SELECT status, body_text, sender_email, sender_name FROM reports WHERE id=?",
                           (rid,)).fetchone()
        if not row or row["status"] == "discarded":
            return False
        fields: dict[str, Any] = {}
        old = row["body_text"] or ""
        if body and body != old and len(body) > len(old):
            fields["body_text"] = body
        old_sender = row["sender_email"] or ""
        if sender_email and old_sender != sender_email and old_sender.strip("\"'<> ").lower() == sender_email:
            fields["sender_email"] = sender_email
            if sender_name is not None and (row["sender_name"] or "").strip("\"' ").lower() in ("", sender_email):
                fields["sender_name"] = nfc(sender_name) or None
        if not fields:
            return False
        sets = ", ".join(f"{k}=?" for k in fields)
        conn.execute(f"UPDATE reports SET {sets} WHERE id=?", (*fields.values(), rid))
        _index_fts(conn, rid)
        return True


def find_by_message_id(message_id: str) -> int | None:
    with connect() as conn:
        row = conn.execute("SELECT id FROM reports WHERE message_id=?", (message_id,)).fetchone()
    return row[0] if row else None


# Các trường được phép sửa từ trang quản trị
EDITABLE_REPORT_FIELDS = ("sender_email", "sender_name", "subject", "report_date", "sent_at", "body_text",
                          "source", "to_addrs", "cc_addrs", "category", "tags", "summary", "review_note")


def update_report(report_id: int, data: dict[str, Any]) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT id FROM reports WHERE id=?", (report_id,)).fetchone()
        if not row:
            return None
        new = {k: data[k] for k in EDITABLE_REPORT_FIELDS if k in data}
        if "sender_email" in new:
            email = (new["sender_email"] or "").strip().lower()
            if not _EMAIL_OK.match(email):
                raise ValueError(f"Email người gửi không hợp lệ: {email!r}")
            new["sender_email"] = email
        if "report_date" in new:
            new["report_date"] = _check_date(new["report_date"], "report_date")
            if not new["report_date"]:
                raise ValueError("Ngày không được để trống")
        if "tags" in new:
            new["tags"] = norm_tags(new["tags"])
        if "category" in new:
            new["category"] = (new["category"] or "").strip() or None
        for k in ("sender_name", "subject", "body_text", "summary", "review_note"):
            if k in new:
                new[k] = nfc(new[k]) or (None if k in ("summary", "review_note") else "")
        if new:
            sets = ", ".join(f"{k}=?" for k in new)
            conn.execute(f"UPDATE reports SET {sets} WHERE id=?", [*new.values(), report_id])
            _index_fts(conn, report_id)
    return get_report(report_id)


def review(decisions: list[dict[str, Any]]) -> dict:
    """Áp dụng quyết định duyệt: keep (giữ + phân loại), discard (loại, xoá nội dung), pending (đưa về chờ)."""
    valid_cats = {c["code"] for c in categories()}
    results = []
    counts = {"kept": 0, "discarded": 0, "pending": 0, "error": 0}
    with connect() as conn:
        for d in decisions:
            rid = d.get("id")
            action = (d.get("action") or "").strip().lower()
            try:
                row = conn.execute("SELECT id, status FROM reports WHERE id=?", (rid,)).fetchone()
                if not row:
                    raise ValueError("không tồn tại")
                note = nfc(d.get("note")) or None
                if action == "keep":
                    cat = (d.get("category") or "khac").strip()
                    if cat not in valid_cats:
                        raise ValueError(f"category '{cat}' không có trong danh mục: {sorted(valid_cats)}")
                    if row["status"] == "discarded":
                        raise ValueError("email đã bị loại, nội dung đã xoá nên không thể giữ lại")
                    fields: dict[str, Any] = {"status": "kept", "category": cat, "reviewed_at": _now(),
                                              "review_note": note}
                    if d.get("summary") is not None:
                        fields["summary"] = nfc(d["summary"]).strip() or None
                    if d.get("tags") is not None:
                        fields["tags"] = norm_tags(d["tags"])
                    if d.get("report_date"):
                        fields["report_date"] = _check_date(d["report_date"], "report_date")
                    if d.get("important") is not None:
                        fields["important"] = int(bool(d["important"]))
                    status = "kept"
                elif action == "discard":
                    conn.execute("DELETE FROM ocr_queue WHERE report_id=?", (rid,))
                    fields = {"status": "discarded", "body_text": "", "attachments": "[]", "summary": None,
                              "category": None, "tags": None, "to_addrs": None, "cc_addrs": None, "important": 0,
                              "reviewed_at": _now(), "review_note": note}
                    status = "discarded"
                elif action == "pending":
                    if row["status"] == "discarded":
                        raise ValueError("email đã bị loại, không thể đưa về chờ duyệt")
                    fields = {"status": "pending", "reviewed_at": None}
                    status = "pending"
                else:
                    raise ValueError("action phải là keep / discard / pending")
                sets = ", ".join(f"{k}=?" for k in fields)
                conn.execute(f"UPDATE reports SET {sets} WHERE id=?", [*fields.values(), rid])
                _index_fts(conn, rid)
                counts[status] += 1
                results.append({"id": rid, "status": status})
            except Exception as e:  # noqa: BLE001
                counts["error"] += 1
                results.append({"id": rid, "status": "error", "error": str(e)})
        remaining = conn.execute("SELECT COUNT(*) FROM reports WHERE status='pending'").fetchone()[0]
    return {**counts, "pending_remaining": remaining, "results": results}


def delete_report(report_id: int) -> bool:
    with connect() as conn:
        cur = conn.execute("DELETE FROM reports WHERE id=?", (report_id,))
        conn.execute("DELETE FROM reports_fts WHERE rowid=?", (report_id,))
        return cur.rowcount > 0


def delete_reports(ids: list[int]) -> int:
    ids = [int(i) for i in ids][:1000]
    if not ids:
        return 0
    marks = ",".join("?" * len(ids))
    with connect() as conn:
        n = conn.execute(f"DELETE FROM reports WHERE id IN ({marks})", ids).rowcount
        conn.execute(f"DELETE FROM reports_fts WHERE rowid IN ({marks})", ids)
    return n


def purge_discarded(older_than_days: int = 0) -> int:
    """Xoá hẳn dấu vết email đã loại (khi đó nếu Apps Script gửi lại, email sẽ vào chờ duyệt lần nữa)."""
    cutoff = (clock.now() - timedelta(days=older_than_days)).isoformat(timespec="seconds")
    with connect() as conn:
        return conn.execute(
            "DELETE FROM reports WHERE status='discarded' AND COALESCE(reviewed_at,'') <= ?", (cutoff,)
        ).rowcount


def pending_emails(limit: int = 20, max_chars_each: int = 2000) -> dict:
    limit = max(1, min(limit, 50))
    with connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM reports WHERE status='pending'").fetchone()[0]
        rows = conn.execute(
            f"""SELECT r.id, r.sent_at, r.report_date, r.sender_email, r.sender_name, r.subject, r.body_text,
                       r.attachments, r.to_addrs, r.cc_addrs, r.labels, r.thread_id,
                       e.name AS employee_name, e.department,
                       (SELECT COUNT(*) FROM reports k WHERE k.sender_email = r.sender_email
                          AND k.status='kept') AS sender_kept_before,
                       (SELECT COUNT(*) FROM reports k WHERE k.sender_email = r.sender_email
                          AND k.status='discarded') AS sender_discarded_before
                {_JOIN} WHERE r.status='pending' ORDER BY r.sent_at LIMIT ?""",
            (limit,),
        ).fetchall()
    emails = []
    for row in rows:
        d = _out(row)
        body = d.pop("body_text") or ""
        d["body"] = body if len(body) <= max_chars_each else body[:max_chars_each] + "\n…[đã cắt]"
        d["body_length"] = len(body)
        d["attachments"] = _att_brief(d["attachments"], min(1500, max_chars_each))
        d["is_employee"] = d["employee_name"] is not None
        emails.append(d)
    return {"total_pending": total, "returned": len(emails), "emails": emails}
