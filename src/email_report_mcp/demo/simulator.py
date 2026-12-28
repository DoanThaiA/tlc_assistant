"""Zalo mô phỏng: thay cho Zalo thật + Chrome extension khi demo. Tin vẫn đi qua đúng luồng của máy chủ (nhận câu hỏi,
kiểm tra quyền, quét việc, hàng đợi gửi); chỉ khác là "gửi" xong thì hiện trên màn hình mô phỏng, không ra Zalo thật."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from .. import clock, db, tasks, zalo
from ..assistant import automation
from . import company as co, scenarios

log = logging.getLogger("email_report_mcp.demo")

SEND_EVERY = 1.0
KINDS = {"reply": "Trả lời", "relay": "Nhắn thay CEO", "reminder": "Nhắc việc", "overdue": "Báo quá hạn", "digest": "Điểm việc",
         "job": "Việc CEO giao", "report": "Báo cáo tự động"}
_sender: threading.Thread | None = None


def _send_loop() -> None:
    while True:
        try:
            for m in tasks.claim_outbox(10, "zalo-demo")["items"]:
                tasks.mark_outbox(m["id"], "sent", worker="zalo-demo")
        except Exception:  # noqa: BLE001
            log.exception("Bộ gửi mô phỏng lỗi")
        time.sleep(SEND_EVERY)


def start() -> None:
    global _sender
    if _sender is None:
        _sender = threading.Thread(target=_send_loop, name="zalo-demo-sender", daemon=True)
        _sender.start()


def _conversation(conn: Any, conv_id: int) -> dict:
    r = conn.execute("SELECT * FROM zalo_conversations WHERE id=?", (conv_id,)).fetchone()
    if r is None:
        raise ValueError("Không có hội thoại này")
    return dict(r)


def _bubbles(conn: Any, conv_id: int, limit: int = 80) -> list[dict]:
    """Ghép tin nhóm + câu hỏi cho trợ lý + tin trợ lý đã gửi thành một dòng thời gian."""
    rows: list[dict] = [
        {"key": f"m{r['id']}", "who": r["sender"], "at": r["sent_at"], "text": r["text"], "id": r["id"], "kind": "message",
         "important": bool(r["important"])}
        for r in conn.execute("SELECT * FROM zalo_messages WHERE conversation_id=? ORDER BY sent_at DESC LIMIT ?",
                              (conv_id, limit))]
    for r in conn.execute("SELECT * FROM zalo_replies WHERE conversation_id=? ORDER BY id DESC LIMIT ?", (conv_id, limit)):
        rows.append({"key": f"q{r['id']}", "who": r["asker"], "at": r["asked_at"] or r["created_at"], "text": r["question"],
                     "kind": "question", "waiting": r["status"] == "claimed", "note": r["note"]})
    for r in conn.execute("SELECT * FROM zalo_outbox WHERE conversation_id=? AND status='sent' ORDER BY id DESC LIMIT ?",
                          (conv_id, limit)):
        rows.append({"key": f"s{r['id']}", "who": co.ASSISTANT_NAME, "at": r["sent_at"], "text": r["text"], "kind": "assistant",
                     "about": KINDS.get(r["kind"], "")})
    order = {"message": 0, "question": 0, "assistant": 1}
    return sorted(rows, key=lambda x: (x["at"] or "", order[x["kind"]]))[-limit:]


def overview() -> dict:
    """Danh sách hội thoại kèm tin cuối, và những người có thể đóng vai."""
    out = []
    with db.connect() as conn:
        for c in conn.execute("SELECT * FROM zalo_conversations WHERE watch=1 ORDER BY id").fetchall():
            last = (_bubbles(conn, c["id"], 1) or [None])[-1]
            out.append({"id": c["id"], "name": c["name"], "kind": c["kind"], "reply": bool(c["reply"]), "note": c["note"],
                        "last": last and {k: last[k] for k in ("key", "who", "at", "text")}})
    return {"conversations": out, "ceo": co.CEO, "assistant": co.ASSISTANT_NAME,
            "people": [{"name": n, "role": role} for n, _, role in co.PEOPLE.values()],
            "samples": {name: [{"sender": s, "text": t} for s, t in rows] for name, rows in scenarios.SAMPLES.items()}}


def conversation(conv_id: int) -> dict:
    with db.connect() as conn:
        c = _conversation(conn, conv_id)
        bubbles = _bubbles(conn, conv_id)
        found = [dict(r) for r in conn.execute(
            "SELECT id, title, assignee, due_at, status, needs_confirm, source_zalo_id, created_at FROM work_tasks "
            "WHERE source_zalo_id IN (SELECT id FROM zalo_messages WHERE conversation_id=?) ORDER BY id DESC LIMIT 60",
            (conv_id,))]
        cases = [dict(r) for r in conn.execute(
            "SELECT id, product, issue, source_zalo_id FROM hotline_cases WHERE conversation_id=? ORDER BY id DESC LIMIT 60",
            (conv_id,))]
    by_msg: dict[int, list[dict]] = {}
    for t in found:
        by_msg.setdefault(t["source_zalo_id"], []).append(
            {"type": "task", "id": t["id"], "text": t["title"], "assignee": t["assignee"],
             "due": tasks.due_label(t["due_at"]) if t["due_at"] else None, "needs_confirm": bool(t["needs_confirm"])})
    for h in cases:
        by_msg.setdefault(h["source_zalo_id"], []).append({"type": "hotline", "id": h["id"], "text": h["product"]})
    for b in bubbles:
        if b["kind"] == "message":
            b["found"] = by_msg.get(b["id"], [])
    return {"id": c["id"], "name": c["name"], "kind": c["kind"], "reply": bool(c["reply"]), "note": c["note"],
            "messages": bubbles}


def send(conv_id: int, sender: str, text: str) -> dict:
    text = text.strip()
    if not text:
        raise ValueError("Tin trống")
    if len(text) > 2000:
        raise ValueError("Tin tối đa 2.000 ký tự")
    if sender != co.CEO and sender not in [p[0] for p in co.PEOPLE.values()]:
        raise ValueError("Người gửi không có trong công ty mẫu")
    with db.connect() as conn:
        c = _conversation(conn, conv_id)
    if c["kind"] == "direct" and sender != co.CEO:
        raise ValueError("Đây là hội thoại riêng của CEO")
    now = clock.now().isoformat(timespec="seconds")
    if c["reply"]:
        automation.submit(automation.event_reply(c["name"], sender, now, text))
    else:
        zalo.save_messages(c["name"], [{"sender": sender, "sent_at": now, "text": text, "category": "khac"}],
                           {"sender": sender, "sent_at": now, "text": text})
        automation.submit("[SỰ KIỆN: quet_viec] Có tin Zalo mới. Gọi get_instructions(event='quet_viec') rồi làm theo.")
    return {"ok": True, "at": now}
