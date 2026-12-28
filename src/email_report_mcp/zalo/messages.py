"""Lưu và phân loại tin nhắn."""

from __future__ import annotations

from typing import Any

from .. import db
from ..db import connect, nfc
from .conversations import _find_conv
from .images import _add_images, _fetch_images, MAX_IMAGES_PER_CALL
from .index import _index
from .text import _iso, _now_dt, message_key, parse_dt


def save_messages(conversation: str, messages: list[dict], last_message: dict | None = None) -> dict:
    """Lưu các tin có thông tin công việc + cập nhật mốc đã đọc. Tin trùng (cùng msg_key) được bỏ qua
    (ảnh mới kèm tin trùng vẫn được thêm)."""
    from .. import ocr

    cats = {c["code"] for c in db.categories()}
    now = _iso(_now_dt())
    inserted, duplicate, errors = [], 0, []
    if sum(len(m.get("images") or []) for m in messages) > MAX_IMAGES_PER_CALL:
        raise ValueError(f"Tối đa {MAX_IMAGES_PER_CALL} ảnh mỗi lần lưu — chia thành nhiều lần")
    ocr_on = ocr.enabled()
    fetch: list[tuple[int, str]] = []
    to_read: list[dict] = []
    counts = dict.fromkeys(("queued_ocr", "read_by_claude", "described", "not_downloaded", "duplicate"), 0)
    with connect() as conn:
        row = _find_conv(conn, conversation)
        if row is None:
            raise ValueError(f"Chưa đăng ký hội thoại Zalo {conversation!r}. Thêm bằng upsert_zalo_conversation.")
        cid = row["id"]
        for i, m in enumerate(messages):
            try:
                text = nfc(m.get("text")).strip()
                if not text:
                    raise ValueError("text rỗng")
                sent_at = parse_dt(m.get("sent_at"), "sent_at")
                if not sent_at:
                    raise ValueError("thiếu sent_at")
                category = (m.get("category") or "khac").strip()
                if category not in cats:
                    raise ValueError(f"category {category!r} không có trong danh mục")
                key = message_key(cid, m.get("sender"), sent_at, text)
                cur = conn.execute(
                    """INSERT OR IGNORE INTO zalo_messages(conversation_id, msg_key, sender, sent_at, msg_date, text,
                       category, summary, tags, important, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (cid, key, nfc(m.get("sender")).strip() or None, sent_at, sent_at[:10], text, category,
                     nfc(m.get("summary")).strip() or None, db.norm_tags(m.get("tags")),
                     int(bool(m.get("important"))), now))
                if cur.rowcount == 0:
                    duplicate += 1
                    mid = conn.execute("SELECT id FROM zalo_messages WHERE msg_key=?", (key,)).fetchone()[0]
                else:
                    mid = cur.lastrowid
                    inserted.append(mid)
                if m.get("images"):
                    _add_images(conn, mid, m["images"], now, ocr_on, fetch, to_read, counts)
                if cur.rowcount or m.get("images"):
                    _index(conn, mid)
            except ValueError as e:
                errors.append({"index": i, "error": str(e)})
        sets: dict[str, Any] = {"last_scanned_at": now}
        if last_message and (last_message.get("text") or last_message.get("sent_at")):
            last_at = parse_dt(last_message.get("sent_at"), "last_message.sent_at")
            sets.update(
                last_message_key=message_key(cid, last_message.get("sender"), last_at, last_message.get("text")),
                last_message_at=last_at or row["last_message_at"],
                last_message_preview=(f"{nfc(last_message.get('sender'))}: " if last_message.get("sender") else "")
                + nfc(last_message.get("text"))[:150])
        conn.execute(f"UPDATE zalo_conversations SET {', '.join(k + '=?' for k in sets)} WHERE id=?",
                     [*sets.values(), cid])
    _fetch_images(fetch, to_read, counts)
    out: dict[str, Any] = {"conversation": row["name"], "inserted": len(inserted), "duplicate": duplicate,
                           "errors": errors, "ids": inserted}
    if any(counts.values()):
        out["images"] = counts
    if to_read:
        out["images_to_read"] = to_read
        out["next_step"] = ("Máy chủ không đọc được các ảnh trong images_to_read: mở ảnh trên Zalo (bấm để xem lớn), "
                            "đọc chữ / số liệu chính rồi gọi save_zalo_image_text (tối đa ~10 ảnh mỗi lượt, ưu "
                            "tiên ảnh quan trọng).")
    return out


def classify_messages(items: list[dict]) -> dict:
    """Chấm / sửa tin đã lưu: category, summary, tags, important (trường nào không truyền thì giữ nguyên).
    Dùng cho tin do Chrome extension lưu nguyên văn (chưa có tóm tắt, chưa đánh dấu quan trọng)."""
    if len(items) > 200:
        raise ValueError("Tối đa 200 tin mỗi lần")
    cats = {c["code"] for c in db.categories()}
    updated, errors = [], []
    with connect() as conn:
        for i, it in enumerate(items):
            mid = it.get("id")
            try:
                if not conn.execute("SELECT 1 FROM zalo_messages WHERE id=?", (mid,)).fetchone():
                    raise ValueError("không tồn tại")
                fields: dict[str, Any] = {}
                if it.get("category") is not None:
                    cat = str(it["category"]).strip()
                    if cat not in cats:
                        raise ValueError(f"category {cat!r} không có trong danh mục: {sorted(cats)}")
                    fields["category"] = cat
                if it.get("summary") is not None:
                    fields["summary"] = nfc(it["summary"]).strip() or None
                if it.get("tags") is not None:
                    fields["tags"] = db.norm_tags(it["tags"])
                if it.get("important") is not None:
                    fields["important"] = int(bool(it["important"]))
                if not fields:
                    raise ValueError("không có trường nào để cập nhật")
                conn.execute(f"UPDATE zalo_messages SET {', '.join(k + '=?' for k in fields)} WHERE id=?",
                             [*fields.values(), mid])
                _index(conn, mid)
                updated.append(mid)
            except (ValueError, TypeError) as e:
                errors.append({"index": i, "id": mid, "error": str(e)})
        left = conn.execute(f"SELECT COUNT(*) FROM zalo_messages WHERE {UNREVIEWED}").fetchone()[0]
    return {"updated": len(updated), "ids": updated, "errors": errors, "unreviewed_remaining": left}


# Tin chưa chấm = chưa có tóm tắt (Chrome extension lưu nguyên văn; lượt quét việc chấm sau)
UNREVIEWED = "summary IS NULL"


def delete_messages(ids: list[int]) -> int:
    with connect() as conn:
        n = 0
        for i in ids:
            conn.execute("DELETE FROM zalo_messages_fts WHERE rowid=?", (i,))
            n += conn.execute("DELETE FROM zalo_messages WHERE id=?", (i,)).rowcount
    return n
