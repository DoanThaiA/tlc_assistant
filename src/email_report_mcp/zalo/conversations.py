"""Hội thoại theo dõi: đăng ký, quyền trả lời, mốc đã đọc."""

from __future__ import annotations

import re
import sqlite3

from .. import db
from ..config import settings
from ..db import connect, nfc, norm
from .text import _iso, _now_dt, _squash, KINDS, rules


def _conv_out(r: sqlite3.Row, counts: dict[int, int] | None = None) -> dict:
    d = dict(r)
    d.pop("name_norm", None)
    d["watch"] = bool(d["watch"])
    d["reply"] = bool(d.get("reply"))
    d["notify"] = bool(d.get("notify", 1))
    if counts is not None:
        d["saved_messages"] = counts.get(d["id"], 0)
    return d


def _words(text: str | None) -> str:
    return " ".join(re.findall(r"\w+", norm(text)))


def _find_conv(conn: sqlite3.Connection, name: str, fuzzy: bool = True) -> sqlite3.Row | None:
    """Tìm hội thoại: đúng tên (không dấu) -> đúng tên bỏ dấu câu -> chứa chuỗi (chỉ khi duy nhất một hội thoại,
    và chỉ khi fuzzy=True; thêm/sửa hội thoại không dùng để tránh sửa nhầm)."""
    row = conn.execute("SELECT * FROM zalo_conversations WHERE name_norm=?", (_squash(name),)).fetchone()
    if row or not _words(name):
        return row
    rows = conn.execute("SELECT * FROM zalo_conversations").fetchall()
    q = _words(name)
    exact = [r for r in rows if _words(r["name"]) == q]
    if len(exact) == 1:
        return exact[0]
    if not fuzzy:
        return None
    partial = [r for r in rows if q in _words(r["name"])]
    return partial[0] if len(partial) == 1 else None


def _askers(value: str | list[str] | None) -> str | None:
    if value is None:
        return None
    items = value.split(",") if isinstance(value, str) else value
    out = [nfc(x).strip() for x in items if nfc(x).strip()]
    return ", ".join(dict.fromkeys(out)) if out else ""


def upsert_conversation(name: str, kind: str | None = None, watch: bool | None = None,
                        note: str | None = None, reply: bool | None = None,
                        allowed_askers: str | list[str] | None = None, notify: bool | None = None) -> dict:
    name = nfc(name).strip()
    if not name:
        raise ValueError("Cần tên hội thoại")
    if kind is not None and kind not in KINDS:
        raise ValueError(f"kind không hợp lệ: {kind!r}. Dùng group hoặc direct")
    with connect() as conn:
        row = _find_conv(conn, name, fuzzy=False)
        # Hội thoại NHẮN RIÊNG bật trả lời phải chỉ rõ người được hỏi (CEO). NHÓM trợ lý: allowed_askers trống =
        # mọi thành viên được hỏi.
        eff_kind = kind or (row["kind"] if row else "group")
        eff_reply = bool(reply) if reply is not None else bool(row and row["reply"])
        eff_askers = _askers(allowed_askers) if allowed_askers is not None else (row["allowed_askers"] if row else None)
        if eff_reply and eff_kind == "direct" and not (eff_askers or "").strip():
            raise ValueError("Hội thoại nhắn riêng bật trả lời cần allowed_askers = tên hiển thị của CEO trên Zalo.")
        if row is None:
            conn.execute(
                "INSERT INTO zalo_conversations(name, name_norm, kind, watch, reply, allowed_askers, note, notify) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (name, _squash(name), kind or "group", 1 if watch is None else int(watch), int(bool(reply)),
                 _askers(allowed_askers) or None, nfc(note).strip() or None, 1 if notify is None else int(notify)))
        else:
            sets, params = ["name=?", "name_norm=?"], [name, _squash(name)]
            if kind is not None:
                sets.append("kind=?")
                params.append(kind)
            if watch is not None:
                sets.append("watch=?")
                params.append(int(watch))
            if reply is not None:
                sets.append("reply=?")
                params.append(int(reply))
            if allowed_askers is not None:
                sets.append("allowed_askers=?")
                params.append(_askers(allowed_askers) or None)
            if note is not None:
                sets.append("note=?")
                params.append(nfc(note).strip() or None)
            if notify is not None:
                sets.append("notify=?")
                params.append(int(notify))
            conn.execute(f"UPDATE zalo_conversations SET {', '.join(sets)} WHERE id=?", [*params, row["id"]])
        return _conv_out(_find_conv(conn, name, fuzzy=False))


def list_conversations(only_watched: bool = False) -> list[dict]:
    with connect() as conn:
        counts = {r[0]: r[1] for r in conn.execute(
            "SELECT conversation_id, COUNT(*) FROM zalo_messages GROUP BY conversation_id")}
        rows = conn.execute("SELECT * FROM zalo_conversations" + (" WHERE watch=1" if only_watched else "")
                            + " ORDER BY name").fetchall()
    return [_conv_out(r, counts) for r in rows]


def _is_reply_conv(c: dict) -> bool:
    """Hội thoại được gửi trả lời: nhóm trợ lý (group + reply) hoặc nhắn riêng với CEO (direct + reply + askers)."""
    return bool(c["reply"]) and (c["kind"] == "group" or bool((c.get("allowed_askers") or "").strip()))


def cycle_context() -> dict:
    """Đầu mỗi lượt định kỳ: có việc mới không (email chờ lọc, Zalo) + mọi thứ cần để làm việc."""
    now = _now_dt()
    convs = list_conversations(only_watched=True)
    reply_convs = [c for c in convs if _is_reply_conv(c)]
    groups = [{**c, "reply": False} for c in convs if not _is_reply_conv(c)]
    cp = db.checkpoint()
    with connect() as conn:
        unfinished = [dict(r) for r in conn.execute(
            "SELECT r.id AS reply_id, c.name AS conversation, r.asker, r.asked_at, r.question, r.created_at "
            "FROM zalo_replies r JOIN zalo_conversations c ON c.id=r.conversation_id "
            "WHERE r.status='claimed' ORDER BY r.id")]
    steps = []
    if cp["pending"]:
        steps.append(f"Có {cp['pending']} email chờ lọc -> get_pending_emails -> review_emails tới khi hết.")
    else:
        steps.append("Không có email chờ lọc.")
    steps.append("Mở chat.zalo.me, đọc DANH SÁCH hội thoại bên trái (tin cuối + giờ + số chưa đọc), so với "
                 "last_message_preview / last_message_at. Chỉ mở hội thoại có tin MỚI sau mốc.")
    if unfinished:
        steps.append("Có câu hỏi đã nhận nhưng chưa ghi kết quả (unfinished_replies): mở hội thoại đó xem đã gửi trả "
                     "lời chưa -> record_zalo_reply (sent kèm nguyên văn / skipped).")
    steps.append("Không có email chờ lọc và không hội thoại nào có tin mới -> KẾT THÚC lượt, báo 'Không có việc mới'.")
    return {
        "now": _iso(now),
        "today": now.date().isoformat(),
        "timezone": settings.timezone.key,
        "email": {"pending": cp["pending"], "latest_sent_at": cp["latest_sent_at"],
                  "last_import_at": cp["recent_imports"][0]["at"] if cp["recent_imports"] else None},
        "reply_conversations": reply_convs,
        "watched_groups": groups,
        "unfinished_replies": unfinished,
        "warnings": ([] if reply_convs else [
            "Chưa có hội thoại trả lời (reply=true: nhóm trợ lý, hoặc nhắn riêng với CEO kèm allowed_askers). "
            "Không trả lời trên Zalo cho tới khi cấu hình bằng upsert_zalo_conversation."]),
        "rules": rules(),
        "categories": db.categories(),
        "next_steps": steps,
    }
