"""Dữ liệu Zalo cho trang web: nhật ký trả lời, tin nhắn, cấu hình hội thoại."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta
from typing import Any

from .. import db
from ..db import connect, nfc, norm
from .conversations import _askers, _conv_out, _is_reply_conv, list_conversations
from .index import _index
from .query import _filters, _out
from .replies import CLAIM_TIMEOUT_MINUTES
from .text import _iso, _now_dt, _squash, KINDS


_ASKED_DAY = "substr(COALESCE(r.asked_at, r.created_at),1,10)"

REPLY_STATUSES = ("claimed", "sent", "skipped")


def _reply_where(conversation_id: int | None, status: str | None, q: str | None, date_from: str | None,
                 date_to: str | None, asker: str | None = None) -> tuple[str, list[Any]]:
    where: list[str] = []
    params: list[Any] = []
    if conversation_id:
        where.append("r.conversation_id = ?")
        params.append(int(conversation_id))
    if status:
        if status not in REPLY_STATUSES:
            raise ValueError(f"status phải là một trong {REPLY_STATUSES}")
        where.append("r.status = ?")
        params.append(status)
    df = db._check_date(date_from, "date_from")
    dt = db._check_date(date_to, "date_to")
    if df:
        where.append(f"{_ASKED_DAY} >= ?")
        params.append(df)
    if dt:
        where.append(f"{_ASKED_DAY} <= ?")
        params.append(dt)
    if asker:
        where.append("norm(COALESCE(r.asker,'')) LIKE ?")
        params.append(f"%{norm(asker.strip())}%")
    for word in re.findall(r"\w+", norm(q or "")):
        where.append("norm(r.question || ' ' || COALESCE(r.reply_text,'') || ' ' || COALESCE(r.asker,'') || ' ' "
                     "|| COALESCE(r.note,'')) LIKE ?")
        params.append(f"%{word}%")
    return (" WHERE " + " AND ".join(where)) if where else "", params


def _response_minutes(asked: str | None, created: str | None, replied: str | None) -> float | None:
    start = asked or created
    if not start or not replied:
        return None
    try:
        return round((datetime.fromisoformat(replied) - datetime.fromisoformat(start)).total_seconds() / 60, 1)
    except ValueError:
        return None


def admin_replies(conversation_id: int | None = None, status: str | None = None, q: str | None = None,
                  date_from: str | None = None, date_to: str | None = None, asker: str | None = None,
                  limit: int = 50, offset: int = 0) -> dict:
    w, params = _reply_where(conversation_id, status, q, date_from, date_to, asker)
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    with connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM zalo_replies r{w}", params).fetchone()[0]
        rows = conn.execute(
            "SELECT r.id, r.conversation_id, c.name AS conversation, c.kind, r.asker, r.asked_at, r.question, "
            "r.status, r.reply_text, r.note, r.created_at, r.replied_at, r.source_report_ids, r.source_zalo_ids "
            f"FROM zalo_replies r JOIN zalo_conversations c ON c.id = r.conversation_id{w} "
            "ORDER BY COALESCE(r.asked_at, r.created_at) DESC, r.id DESC LIMIT ? OFFSET ?",
            [*params, limit, offset]).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["sources"] = len(json.loads(d.pop("source_report_ids") or "[]")) + \
            len(json.loads(d.pop("source_zalo_ids") or "[]"))
        d["response_minutes"] = _response_minutes(d["asked_at"], d["created_at"], d["replied_at"])
        d["stale"] = d["status"] == "claimed" and d["created_at"] < _iso(
            _now_dt() - timedelta(minutes=CLAIM_TIMEOUT_MINUTES))
        items.append(d)
    return {"total": total, "offset": offset, "count": len(items), "replies": items}


def reply_detail(reply_id: int) -> dict | None:
    with connect() as conn:
        r = conn.execute(
            "SELECT r.*, c.name AS conversation, c.kind FROM zalo_replies r "
            "JOIN zalo_conversations c ON c.id = r.conversation_id WHERE r.id = ?", (reply_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        rids = json.loads(d.pop("source_report_ids") or "[]")
        zids = json.loads(d.pop("source_zalo_ids") or "[]")
        d["source_reports"] = []
        if rids:
            marks = ",".join("?" * len(rids))
            found = {x["id"]: dict(x) for x in conn.execute(
                "SELECT r.id, r.report_date, r.subject, r.status, r.summary, "
                "COALESCE(e.name, r.sender_name, r.sender_email) AS employee_name "
                f"FROM reports r LEFT JOIN employees e ON e.email = r.sender_email WHERE r.id IN ({marks})", rids)}
            d["source_reports"] = [found.get(i) or {"id": i, "missing": True} for i in rids]
        d["source_zalo"] = []
        if zids:
            marks = ",".join("?" * len(zids))
            found = {x["id"]: dict(x) for x in conn.execute(
                "SELECT m.id, c.name AS conversation, m.sender, m.sent_at, m.summary, substr(m.text,1,500) AS text "
                f"FROM zalo_messages m JOIN zalo_conversations c ON c.id = m.conversation_id WHERE m.id IN ({marks})",
                zids)}
            d["source_zalo"] = [found.get(i) or {"id": i, "missing": True} for i in zids]
    d["response_minutes"] = _response_minutes(d["asked_at"], d["created_at"], d["replied_at"])
    return d


def reply_stats(date_from: str, date_to: str) -> dict:
    w, params = _reply_where(None, None, None, date_from, date_to)
    with connect() as conn:
        by_status = {s: 0 for s in REPLY_STATUSES}
        for row in conn.execute(f"SELECT r.status, COUNT(*) FROM zalo_replies r{w} GROUP BY r.status", params):
            by_status[row[0]] = row[1]
        per_day = [dict(x) for x in conn.execute(
            f"SELECT {_ASKED_DAY} AS day, SUM(r.status='sent') AS sent, SUM(r.status='skipped') AS skipped, "
            f"SUM(r.status='claimed') AS claimed FROM zalo_replies r{w} GROUP BY day ORDER BY day", params)]
        by_conv = [dict(x) for x in conn.execute(
            "SELECT c.id, c.name, c.kind, COUNT(*) AS total, SUM(r.status='sent') AS sent, "
            "SUM(r.status='skipped') AS skipped, MAX(COALESCE(r.asked_at, r.created_at)) AS last_at "
            f"FROM zalo_replies r JOIN zalo_conversations c ON c.id = r.conversation_id{w} "
            "GROUP BY c.id ORDER BY total DESC", params)]
        askers = [dict(x) for x in conn.execute(
            f"SELECT COALESCE(r.asker,'(không rõ)') AS asker, COUNT(*) AS total, SUM(r.status='sent') AS sent "
            f"FROM zalo_replies r{w} GROUP BY COALESCE(r.asker,'(không rõ)') ORDER BY total DESC LIMIT 10", params)]
        times = [_response_minutes(a, c, rp) for a, c, rp in conn.execute(
            f"SELECT r.asked_at, r.created_at, r.replied_at FROM zalo_replies r{w}"
            + (" AND" if w else " WHERE") + " r.status='sent'", params)]
    times = sorted(t for t in times if t is not None and t >= 0)
    median = None
    if times:
        mid = len(times) // 2
        median = times[mid] if len(times) % 2 else round((times[mid - 1] + times[mid]) / 2, 1)
    return {
        "date_from": date_from, "date_to": date_to,
        "total": sum(by_status.values()), "by_status": by_status,
        "response_minutes": {"avg": round(sum(times) / len(times), 1) if times else None, "median": median,
                             "max": times[-1] if times else None, "count": len(times)},
        "per_day": per_day, "by_conversation": by_conv, "top_askers": askers,
    }


def _admin_msg_where(conversation_id: int | None, q: str | None, sender: str | None, category: str | None,
                     important_only: bool, date_from: str | None, date_to: str | None,
                     has_images: bool = False) -> tuple[str, list[Any]]:
    where: list[str] = []
    params: list[Any] = []
    if conversation_id:
        where.append("m.conversation_id = ?")
        params.append(int(conversation_id))
    _filters(where, params, sender=sender, date_from=date_from, date_to=date_to, category=category,
             important_only=important_only)
    tokens = re.findall(r"\w+", norm(q or ""))
    if tokens:  # tìm cả trong tóm tắt, nguyên văn, chữ trong ảnh, tên hội thoại, tag, người gửi
        where.append("m.id IN (SELECT rowid FROM zalo_messages_fts WHERE zalo_messages_fts MATCH ?)")
        params.append(" AND ".join(db.fts_term(t) for t in tokens))
    if has_images:
        where.append("EXISTS (SELECT 1 FROM zalo_images i WHERE i.message_id = m.id)")
    return (" WHERE " + " AND ".join(where)) if where else "", params


def admin_messages(conversation_id: int | None = None, q: str | None = None, sender: str | None = None,
                   category: str | None = None, important_only: bool = False, date_from: str | None = None,
                   date_to: str | None = None, has_images: bool = False, limit: int = 50, offset: int = 0) -> dict:
    w, params = _admin_msg_where(conversation_id, q, sender, category, important_only, date_from, date_to, has_images)
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    base = " FROM zalo_messages m JOIN zalo_conversations c ON c.id = m.conversation_id" + w
    with connect() as conn:
        total = conn.execute("SELECT COUNT(*)" + base, params).fetchone()[0]
        rows = conn.execute(
            "SELECT m.id, m.conversation_id, c.name AS conversation, c.kind, m.sender, m.sent_at, m.msg_date, "
            "m.category, m.summary, m.tags, m.important, substr(m.text,1,400) AS text, length(m.text) AS text_len, "
            "m.created_at, (SELECT COUNT(*) FROM zalo_images i WHERE i.message_id = m.id) AS images"
            + base + " ORDER BY m.sent_at DESC, m.id DESC LIMIT ? OFFSET ?", [*params, limit, offset]).fetchall()
    items = []
    for r in rows:
        d = _out(r)
        if d["text_len"] > 400:
            d["text"] = d["text"].rstrip() + "…"
        d.pop("text_len")
        items.append(d)
    return {"total": total, "offset": offset, "count": len(items), "messages": items}


def admin_message_detail(message_id: int) -> dict | None:
    with connect() as conn:
        r = conn.execute(
            "SELECT m.*, c.name AS conversation, c.kind FROM zalo_messages m "
            "JOIN zalo_conversations c ON c.id = m.conversation_id WHERE m.id = ?", (message_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d.pop("msg_key", None)
        d["tags"] = db.tags_list(d.get("tags"))
        d["important"] = bool(d["important"])
        d["images"] = [dict(i) for i in conn.execute(
            "SELECT id, url, description, status, text, source, note, created_at FROM zalo_images "
            "WHERE message_id = ? ORDER BY id", (message_id,))]
        # Câu trả lời của trợ lý đã dùng tin này làm nguồn
        d["used_in_replies"] = [dict(x) for x in conn.execute(
            "SELECT r.id, r.asker, r.asked_at, r.question, r.status FROM zalo_replies r, json_each(r.source_zalo_ids) j "
            "WHERE r.source_zalo_ids IS NOT NULL AND json_valid(r.source_zalo_ids) AND j.value = ? "
            "ORDER BY COALESCE(r.asked_at, r.created_at) DESC LIMIT 20", (message_id,))]
    return d


def admin_message_stats(date_from: str, date_to: str, conversation_id: int | None = None) -> dict:
    w, params = _admin_msg_where(conversation_id, None, None, None, False, date_from, date_to)
    base = " FROM zalo_messages m JOIN zalo_conversations c ON c.id = m.conversation_id" + w
    with connect() as conn:
        t = conn.execute("SELECT COUNT(*), COALESCE(SUM(m.important),0), COUNT(DISTINCT m.conversation_id), "
                         "COUNT(DISTINCT m.sender)" + base, params).fetchone()
        imgs = conn.execute("SELECT COUNT(*) FROM zalo_images i WHERE i.message_id IN (SELECT m.id" + base + ")",
                            params).fetchone()[0]
        per_day = [dict(x) for x in conn.execute(
            "SELECT m.msg_date AS day, COUNT(*) AS total, COALESCE(SUM(m.important),0) AS important"
            + base + " GROUP BY m.msg_date ORDER BY m.msg_date", params)]
        by_conv = [dict(x) for x in conn.execute(
            "SELECT c.id, c.name, c.kind, COUNT(*) AS total, COALESCE(SUM(m.important),0) AS important, "
            "MAX(m.sent_at) AS last_at" + base + " GROUP BY c.id ORDER BY total DESC", params)]
        by_cat = [dict(x) for x in conn.execute(
            "SELECT COALESCE(m.category,'khac') AS code, COUNT(*) AS total" + base
            + " GROUP BY COALESCE(m.category,'khac') ORDER BY total DESC", params)]
        senders = [dict(x) for x in conn.execute(
            "SELECT COALESCE(m.sender,'(không rõ)') AS sender, COUNT(*) AS total" + base
            + " GROUP BY COALESCE(m.sender,'(không rõ)') ORDER BY total DESC LIMIT 10", params)]
    return {"date_from": date_from, "date_to": date_to, "total": t[0], "important": t[1], "conversations": t[2],
            "senders": t[3], "images": imgs, "per_day": per_day, "by_conversation": by_conv, "by_category": by_cat,
            "top_senders": senders}


def admin_update_message(message_id: int, data: dict) -> dict | None:
    """Sửa phân loại / tóm tắt / tag / đánh dấu quan trọng của một tin đã lưu (không sửa nguyên văn)."""
    sets: dict[str, Any] = {}
    if "category" in data:
        cat = (data.get("category") or "khac").strip()
        if cat not in {c["code"] for c in db.categories()}:
            raise ValueError(f"category {cat!r} không có trong danh mục")
        sets["category"] = cat
    if "summary" in data:
        sets["summary"] = nfc(data.get("summary")).strip() or None
    if "tags" in data:
        sets["tags"] = db.norm_tags(data.get("tags"))
    if "important" in data:
        sets["important"] = int(bool(data.get("important")))
    with connect() as conn:
        if not conn.execute("SELECT 1 FROM zalo_messages WHERE id=?", (message_id,)).fetchone():
            return None
        if sets:
            conn.execute(f"UPDATE zalo_messages SET {', '.join(k + '=?' for k in sets)} WHERE id=?",
                         [*sets.values(), message_id])
            _index(conn, message_id)
    return admin_message_detail(message_id)


MODES = ("reply", "read", "off")


def conv_mode(c: dict) -> str:
    if not c["watch"]:
        return "off"
    return "reply" if _is_reply_conv(c) else "read"


def admin_conversations() -> list[dict]:
    """Mọi hội thoại + chế độ + số tin đã lưu + số câu đã trả lời / lần cuối trả lời."""
    convs = list_conversations()
    with connect() as conn:
        stats = {r[0]: (r[1], r[2], r[3]) for r in conn.execute(
            "SELECT conversation_id, COUNT(*), SUM(status='sent'), MAX(replied_at) FROM zalo_replies "
            "GROUP BY conversation_id")}
    for c in convs:
        total, sent, last = stats.get(c["id"], (0, 0, None))
        c.update(mode=conv_mode(c), questions=total, replies_sent=sent or 0, last_replied_at=last)
    return convs


def _mode_fields(mode: str) -> tuple[int, int]:
    if mode not in MODES:
        raise ValueError(f"mode phải là một trong {MODES}")
    return {"reply": (1, 1), "read": (1, 0), "off": (0, 0)}[mode]


def _admin_values(data: dict, old: sqlite3.Row | None) -> dict:
    name = nfc(str(data.get("name") if data.get("name") is not None else (old["name"] if old else ""))).strip()
    if not name:
        raise ValueError("Cần tên hội thoại (đúng như hiển thị trên Zalo)")
    if len(name) > 200:
        raise ValueError("Tên hội thoại quá dài")
    kind = data.get("kind") or (old["kind"] if old else "group")
    if kind not in KINDS:
        raise ValueError("Loại phải là group (nhóm) hoặc direct (nhắn riêng)")
    if data.get("mode") is not None:
        watch, reply = _mode_fields(str(data["mode"]))
    else:
        watch = int(bool(data["watch"])) if data.get("watch") is not None else (old["watch"] if old else 1)
        reply = int(bool(data["reply"])) if data.get("reply") is not None else (old["reply"] if old else 0)
    if reply and not watch:
        raise ValueError("Hội thoại được trả lời phải đang theo dõi")
    if "allowed_askers" in data:
        askers = _askers(data["allowed_askers"] if data["allowed_askers"] is not None else "") or None
    else:
        askers = old["allowed_askers"] if old else None
    if isinstance(askers, str):
        askers = ", ".join(a for a in (x.strip() for x in re.split(r"[,\n]", askers)) if a) or None
    if reply and kind == "direct" and not askers:
        raise ValueError("Hội thoại nhắn riêng được trả lời phải khai báo người được hỏi (tên hiển thị của CEO trên "
                         "Zalo) — nếu không, ai nhắn riêng cho tài khoản này cũng được trợ lý trả lời.")
    if data.get("note") is not None:
        note = nfc(str(data["note"])).strip() or None
    else:
        note = old["note"] if old else None
    if data.get("notify") is not None:
        notify = int(bool(data["notify"]))
    else:
        notify = old["notify"] if old else 1
    return {"name": name, "name_norm": _squash(name), "kind": kind, "watch": watch, "reply": reply,
            "allowed_askers": askers, "note": note, "notify": notify}


def _conv_by_id(conn: sqlite3.Connection, conv_id: int) -> dict:
    counts = {r[0]: r[1] for r in conn.execute(
        "SELECT conversation_id, COUNT(*) FROM zalo_messages WHERE conversation_id=? GROUP BY conversation_id",
        (conv_id,))}
    row = conn.execute("SELECT * FROM zalo_conversations WHERE id=?", (conv_id,)).fetchone()
    c = _conv_out(row, counts)
    c["mode"] = conv_mode(c)
    return c


def admin_create_conversation(data: dict) -> dict:
    v = _admin_values(data, None)
    with connect() as conn:
        if conn.execute("SELECT 1 FROM zalo_conversations WHERE name_norm=?", (v["name_norm"],)).fetchone():
            raise db.Conflict(f"Đã có hội thoại tên {v['name']!r}")
        cur = conn.execute(
            "INSERT INTO zalo_conversations(name, name_norm, kind, watch, reply, allowed_askers, note, notify) "
            "VALUES (:name,:name_norm,:kind,:watch,:reply,:allowed_askers,:note,:notify)", v)
        return _conv_by_id(conn, cur.lastrowid)


def admin_update_conversation(conv_id: int, data: dict) -> dict | None:
    with connect() as conn:
        old = conn.execute("SELECT * FROM zalo_conversations WHERE id=?", (conv_id,)).fetchone()
        if old is None:
            return None
        v = _admin_values(data, old)
        dup = conn.execute("SELECT id FROM zalo_conversations WHERE name_norm=? AND id<>?",
                           (v["name_norm"], conv_id)).fetchone()
        if dup:
            raise db.Conflict(f"Đã có hội thoại khác tên {v['name']!r}")
        conn.execute("UPDATE zalo_conversations SET name=:name, name_norm=:name_norm, kind=:kind, watch=:watch, "
                     "reply=:reply, allowed_askers=:allowed_askers, note=:note, notify=:notify WHERE id=:id", {**v, "id": conv_id})
        if v["name"] != old["name"]:  # tên hội thoại nằm trong chỉ mục tìm kiếm của tin đã lưu
            for (mid,) in conn.execute("SELECT id FROM zalo_messages WHERE conversation_id=?", (conv_id,)).fetchall():
                _index(conn, mid)
        return _conv_by_id(conn, conv_id)


def admin_delete_conversation(conv_id: int) -> dict | None:
    """Xoá hẳn hội thoại cùng tin đã lưu và lịch sử trả lời của nó."""
    with connect() as conn:
        if not conn.execute("SELECT 1 FROM zalo_conversations WHERE id=?", (conv_id,)).fetchone():
            return None
        conn.execute("DELETE FROM zalo_messages_fts WHERE rowid IN "
                     "(SELECT id FROM zalo_messages WHERE conversation_id=?)", (conv_id,))
        msgs = conn.execute("DELETE FROM zalo_messages WHERE conversation_id=?", (conv_id,)).rowcount
        reps = conn.execute("DELETE FROM zalo_replies WHERE conversation_id=?", (conv_id,)).rowcount
        conn.execute("DELETE FROM zalo_conversations WHERE id=?", (conv_id,))
    return {"deleted": 1, "id": conv_id, "messages_deleted": msgs, "replies_deleted": reps}
