"""Câu hỏi trên Zalo: nhận câu hỏi (kiểm tra quyền), ghi câu trả lời."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from .. import db
from ..db import connect, nfc
from .conversations import _find_conv
from .text import _iso, _now_dt, _squash, LAYOUT_RULE, message_key, parse_dt


CLAIM_TIMEOUT_MINUTES = 30   # câu hỏi "đang soạn" quá lâu (lượt trước bị gián đoạn) thì cho nhận lại

SAME_QUESTION_MINUTES = 15   # cùng nội dung, giờ hỏi lệch trong khoảng này = cùng một câu hỏi (giờ đọc trên Zalo lệch)


def _minutes_apart(a: str | None, b: str | None) -> float:
    if not a or not b:
        return 0.0
    return abs((datetime.fromisoformat(a) - datetime.fromisoformat(b)).total_seconds()) / 60


def asker_allowed(allowed: str | None, sender: str | None) -> bool:
    if not allowed or not allowed.strip():
        return True
    # Khớp theo TỪ: mọi từ của tên được phép phải có trong tên người gửi ("Thái" khớp "Doãn Quốc Thái",
    # nhưng "An" không khớp "Doãn Quốc Thái" vì không cắt giữa từ)
    words = set(_squash(sender).split())
    names = [set(_squash(a).split()) for a in allowed.split(",") if _squash(a)]
    return bool(words) and any(n <= words for n in names)


def same_name(a: str | None, b: str | None) -> bool:
    x = _squash(a).split()
    return bool(x) and sorted(x) == sorted(_squash(b).split())


def claim_question(conversation: str, sender: str | None, sent_at: str | None, text: str) -> dict:
    """Nhận một câu hỏi để trả lời. Chỉ khi allowed=true mới được soạn và gửi trả lời."""
    text = nfc(text).strip()
    if not text:
        raise ValueError("Câu hỏi rỗng")
    sent_at = parse_dt(sent_at, "sent_at")
    now = _now_dt()
    with connect() as conn:
        row = _find_conv(conn, conversation)
        if row is None:
            raise ValueError(f"Chưa đăng ký hội thoại Zalo {conversation!r}")
        if not row["reply"]:
            return {"allowed": False, "reason": "Hội thoại này chỉ đọc (reply=false). Không gửi tin."}
        askers = (row["allowed_askers"] or "").strip()
        if row["kind"] == "direct" and not askers:
            return {"allowed": False, "reason": "Hội thoại riêng chưa khai báo allowed_askers (tên CEO). "
                                                "Không gửi tin."}
        # Nhóm trợ lý không khai báo allowed_askers = mọi thành viên được hỏi
        if askers and not asker_allowed(askers, sender):
            return {"allowed": False, "reason": f"{sender!r} không nằm trong danh sách được hỏi ({askers}). "
                                                "Không gửi tin."}
        base = message_key(row["id"], sender, sent_at, text)
        # Cùng nội dung có thể được hỏi lại nhiều lần trong ngày ("có gì mới không em?") -> chỉ coi là trùng khi
        # giờ hỏi gần nhau; hỏi lại lúc khác là câu hỏi mới.
        same = conn.execute("SELECT * FROM zalo_replies WHERE msg_key=? OR msg_key LIKE ? ORDER BY id DESC",
                            (base, base + "|%")).fetchall()
        old = next((r for r in same if _minutes_apart(r["asked_at"], sent_at) <= SAME_QUESTION_MINUTES), None)
        key = base if not same else f"{base}|{sent_at}"
        if old:
            limit = _iso(now - timedelta(minutes=CLAIM_TIMEOUT_MINUTES))
            if not (old["status"] == "claimed" and old["created_at"] < limit):
                return {"allowed": False, "reply_id": old["id"], "status": old["status"],
                        "reason": "Câu hỏi này đã được trả lời / đang được xử lý. Không gửi lại.",
                        "reply_text": old["reply_text"]}
            conn.execute("UPDATE zalo_replies SET created_at=? WHERE id=?", (_iso(now), old["id"]))
            return {"allowed": True, "reply_id": old["id"], "conversation": row["name"], "note": row["note"]}
        cur = conn.execute(
            "INSERT INTO zalo_replies(conversation_id, msg_key, asker, asked_at, question, created_at) "
            "VALUES (?,?,?,?,?,?)", (row["id"], key, nfc(sender).strip() or None, sent_at, text, _iso(now)))
        return {"allowed": True, "reply_id": cur.lastrowid, "conversation": row["name"], "note": row["note"],
                "next_step": "Tra cứu email + Zalo, gửi câu trả lời trong hội thoại này rồi gọi record_zalo_reply.",
                "layout": LAYOUT_RULE}


def record_reply(reply_id: int, status: str, reply_text: str | None = None,
                 source_report_ids: list[int] | None = None, source_zalo_ids: list[int] | None = None,
                 note: str | None = None) -> dict:
    if status not in ("sent", "skipped"):
        raise ValueError("status phải là sent hoặc skipped")
    if status == "sent" and not (reply_text or "").strip():
        raise ValueError("status=sent cần reply_text (nguyên văn đã gửi)")
    now = _iso(_now_dt())
    with connect() as conn:
        old = conn.execute("SELECT status FROM zalo_replies WHERE id=?", (reply_id,)).fetchone()
        if not old:
            raise ValueError(f"Không có câu hỏi reply_id={reply_id}")
        # Câu trả lời còn nằm trong hàng đợi thì chưa phải "đã gửi": mark_outbox(sent) mới chốt trạng thái
        waiting = status == "sent" and old["status"] != "sent" and conn.execute(
            "SELECT 1 FROM zalo_outbox WHERE reply_id=? AND kind='reply' AND status<>'sent' AND NOT EXISTS (SELECT 1 "
            "FROM zalo_outbox o2 WHERE o2.reply_id=zalo_outbox.reply_id AND o2.kind='reply' AND o2.status='sent')",
            (reply_id,)).fetchone()
        saved = "claimed" if waiting else status
        conn.execute(
            "UPDATE zalo_replies SET status=?, reply_text=?, source_report_ids=?, source_zalo_ids=?, note=?, "
            "replied_at=? WHERE id=?",
            (saved, nfc(reply_text).strip() or None, json.dumps(sorted(set(source_report_ids or []))),
             json.dumps(sorted(set(source_zalo_ids or []))), nfc(note).strip() or None,
             now if saved == "sent" else None, reply_id))
    if waiting:
        return {"reply_id": reply_id, "status": saved,
                "note": "Đã lưu câu trả lời; máy chủ ghi 'đã gửi' khi tin trong hàng đợi gửi xong."}
    return {"reply_id": reply_id, "status": saved}


def list_replies(conversation: str | None = None, date_from: str | None = None, date_to: str | None = None,
                 limit: int = 50) -> dict:
    where: list[str] = []
    params: list[Any] = []
    if conversation:
        where.append("c.name_norm LIKE ?")
        params.append(f"%{_squash(conversation)}%")
    df = db._check_date(date_from, "date_from")
    dt = db._check_date(date_to, "date_to")
    if df:
        where.append("substr(r.created_at,1,10) >= ?")
        params.append(df)
    if dt:
        where.append("substr(r.created_at,1,10) <= ?")
        params.append(dt)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    with connect() as conn:
        rows = conn.execute(
            "SELECT r.id, c.name AS conversation, r.asker, r.asked_at, r.question, r.status, r.reply_text, "
            "r.source_report_ids, r.source_zalo_ids, r.note, r.replied_at FROM zalo_replies r "
            f"JOIN zalo_conversations c ON c.id = r.conversation_id{w} ORDER BY r.id DESC LIMIT ?",
            [*params, max(1, min(limit, 200))]).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["source_report_ids"] = json.loads(d["source_report_ids"] or "[]")
        d["source_zalo_ids"] = json.loads(d["source_zalo_ids"] or "[]")
        items.append(d)
    return {"count": len(items), "replies": items}
