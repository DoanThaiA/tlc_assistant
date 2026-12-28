"""Hàng đợi tin trợ lý gửi lên Zalo: kiểm tra quyền, giới hạn số tin, khoá, thử lại."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta
from typing import Any

from .. import zalo
from ..db import connect, nfc
from .people import _can_notify, _conv_row, is_commander
from .policy import _iso, _now, is_quiet, policy
from .rows import _event, _outbox_out, _OUTBOX_SELECT, _squash


OUTBOX_KINDS = ("reply", "relay", "reminder", "overdue", "digest", "job", "report")

OUTBOX_STATUSES = ("queued", "sending", "sent", "failed", "cancelled", "expired")

MAX_TEXT = 6000

MAX_ATTEMPTS = 3

LOCK_MINUTES = 5

_NO_TAG = re.compile(r"(?<!\S)@(?=\w)")   # '@' đứng đầu một từ (không đụng địa chỉ email)


def queue_message(conn: sqlite3.Connection, conv: sqlite3.Row | dict, text: str, kind: str, *,
                  mentions: list[str] | None = None, task_ids: list[int] | None = None, reply_id: int | None = None,
                  requested_by: str | None = None, send_after: str | None = None,
                  expire_minutes: int | None = None, dedupe_key: str | None = None,
                  ignore_quiet: bool = False, now: datetime | None = None) -> dict:
    if kind not in OUTBOX_KINDS:
        raise ValueError(f"kind phải là một trong {OUTBOX_KINDS}")
    text = zalo.layout_text(nfc(text))  # đoạn văn viết liền -> từng dòng cho dễ đọc
    # Không gắn thẻ @ trên Zalo (extension chọn sai / không chọn được người): "@Chiến" -> "Chiến", không gửi mentions
    text = _NO_TAG.sub("", text)
    mentions = []
    if not text:
        raise ValueError("Nội dung tin rỗng")
    if len(text) > MAX_TEXT:
        raise ValueError(f"Tin quá dài (> {MAX_TEXT} ký tự) — tách thành nhiều tin")
    now = now or _now()
    after = zalo.parse_dt(send_after, "send_after") if send_after else _iso(now)
    expires = _iso(datetime.fromisoformat(after) + timedelta(minutes=expire_minutes)) if expire_minutes else None
    key = dedupe_key or hashlib.sha1(
        f"{conv['id']}|{kind}|{_squash(text)}|{reply_id or ''}|{after[:16]}".encode()).hexdigest()[:24]
    old = conn.execute("SELECT * FROM zalo_outbox WHERE dedupe_key=?", (key,)).fetchone()
    if old is not None:
        return {"outbox_id": old["id"], "status": old["status"], "duplicate": True, "conversation": conv["name"]}
    cur = conn.execute(
        "INSERT INTO zalo_outbox(conversation_id, kind, text, mentions, task_ids, reply_id, requested_by, dedupe_key, "
        "status, send_after, expires_at, ignore_quiet, created_at) VALUES (?,?,?,?,?,?,?,?,'queued',?,?,?,?)",
        (conv["id"], kind, text, json.dumps(mentions, ensure_ascii=False), json.dumps(sorted(set(task_ids or []))),
         reply_id, requested_by, key, after, expires, int(ignore_quiet), _iso(now)))
    return {"outbox_id": cur.lastrowid, "status": "queued", "conversation": conv["name"], "kind": kind,
            "send_after": after, "mentions": mentions}


def request_send(conversation: str, text: str, reply_id: int | None = None, task_id: int | None = None,
                 mentions: list[str] | None = None, send_after: str | None = None,
                 run_id: int | None = None) -> dict:
    """Claude xin gửi một tin lên Zalo. Máy chủ kiểm tra quyền rồi xếp vào hàng đợi.

    - reply_id + cùng hội thoại với câu hỏi  -> trả lời (reply) — câu hỏi phải đang được claim
    - reply_id + hội thoại khác               -> nhắn hộ (relay) — người ra lệnh phải là CEO / commanders
    - task_id (việc do CEO giao cho trợ lý)   -> kết quả việc (job)
    - run_id (lượt chạy của lịch tự động)     -> báo cáo định kỳ (report) — chỉ vào hội thoại của lịch
    """
    if run_id and (reply_id or task_id):
        raise ValueError("run_id (lịch tự động) không dùng chung với reply_id / task_id")
    if not reply_id and not task_id and not run_id:
        raise ValueError("Cần reply_id (câu hỏi / lệnh đã claim_zalo_question), task_id (việc CEO giao cho trợ lý) "
                         "hoặc run_id (lượt chạy lịch tự động). Trợ lý không tự ý nhắn khi chưa ai yêu cầu.")
    with connect() as conn:
        target = zalo._find_conv(conn, conversation)
        if target is None:
            raise ValueError(f"Chưa đăng ký hội thoại Zalo {conversation!r} — chỉ gửi được vào hội thoại đã cấu hình")
        if not target["watch"]:
            raise ValueError(f"Hội thoại {target['name']!r} đang ngừng theo dõi — không gửi")
        requested_by = "trợ lý"
        tids: list[int] = []
        kind = "job"
        if run_id:
            from .. import schedules

            kind = "report"
            requested_by = schedules.authorize_send(conn, run_id, target)
        if reply_id:
            r = conn.execute("SELECT * FROM zalo_replies WHERE id=?", (reply_id,)).fetchone()
            if r is None:
                raise ValueError(f"Không có câu hỏi reply_id={reply_id}")
            requested_by = r["asker"]
            if r["conversation_id"] == target["id"]:
                kind = "reply"
                if r["status"] == "skipped":
                    raise ValueError("Câu hỏi này đã ghi là bỏ qua (skipped) — không gửi")
            else:
                kind = "relay"
                if not is_commander(r["asker"], _conv_row(conn, r["conversation_id"])):
                    raise ValueError(f"{r['asker']!r} không phải CEO / người được ra lệnh — không nhắn hộ sang "
                                     "hội thoại khác. Từ chối lịch sự.")
                if not target["notify"]:
                    raise ValueError(f"Hội thoại {target['name']!r} đang tắt nhắn chủ động (notify=false)")
        if task_id:
            t = conn.execute("SELECT * FROM work_tasks WHERE id=?", (task_id,)).fetchone()
            if t is None:
                raise ValueError(f"Không có việc #{task_id}")
            tids = [task_id]
            if not reply_id:
                if not t["authorized"]:
                    raise ValueError(f"Việc #{task_id} không phải do CEO giao cho trợ lý — không gửi tin theo việc này")
                if not target["notify"]:
                    raise ValueError(f"Hội thoại {target['name']!r} đang tắt nhắn chủ động (notify=false)")
                if t["source_reply_id"]:
                    rr = conn.execute("SELECT asker FROM zalo_replies WHERE id=?", (t["source_reply_id"],)).fetchone()
                    requested_by = rr["asker"] if rr else requested_by
        res = queue_message(conn, target, text, kind, mentions=mentions, task_ids=tids, reply_id=reply_id,
                            requested_by=requested_by, send_after=send_after)
        for tid in tids:
            _event(conn, tid, "note", f"Xếp tin gửi {target['name']} (#{res['outbox_id']})", "trợ lý")
        if run_id:
            from .. import schedules

            schedules.attach_outbox(conn, run_id, res["outbox_id"])
    p = policy()
    res["next_step"] = ("Chrome extension sẽ gửi tin này (thường trong 1 phút). Không tự gõ tin này trên Zalo."
                        if p["outbox_sender"] == "extension" else
                        "Gửi ngay: get_zalo_outbox -> mở đúng hội thoại, gõ tin (@ đúng người) -> mark_zalo_outbox.")
    if kind == "reply":
        res["note"] = "Gửi xong máy chủ tự ghi câu trả lời vào nhật ký (không cần record_zalo_reply status=sent)."
    return res


def send_from_web(conversation: str, text: str, actor: str, send_after: str | None = None) -> dict:
    """Người dùng trang web (đã đăng nhập, đã bấm duyệt) nhờ trợ lý nhắn vào một hội thoại."""
    with connect() as conn:
        target = zalo._find_conv(conn, conversation)
        if target is None:
            raise ValueError(f"Chưa đăng ký hội thoại Zalo {conversation!r} — chỉ gửi được vào hội thoại đã cấu hình")
        if not _can_notify(target):
            raise ValueError(f"Hội thoại {target['name']!r} đang tắt nhắn chủ động hoặc ngừng theo dõi")
        return queue_message(conn, target, text, "relay", requested_by=actor, send_after=send_after)


def claim_outbox(limit: int = 5, worker: str = "extension", conversation: str | None = None,
                 now: datetime | None = None) -> dict:
    """Bên gửi (extension / Claude) lấy tin đến giờ gửi. Tin được khoá LOCK_MINUTES phút cho bên đã lấy."""
    p = policy()
    now = now or _now()
    niso = _iso(now)
    picked: list[sqlite3.Row] = []
    with connect() as conn:
        conn.execute("UPDATE zalo_outbox SET status='expired', error=COALESCE(error, 'quá hạn gửi') "
                     "WHERE status='queued' AND expires_at IS NOT NULL AND expires_at < ?", (niso,))
        # Bên gửi lấy tin rồi im lặng (máy tắt, extension treo): cho lấy lại, nhưng không quá MAX_ATTEMPTS lần — tin có
        # thể ĐÃ gửi mà chưa kịp báo, gửi lại mãi thì người nhận bị dội cùng một tin
        conn.execute("UPDATE zalo_outbox SET status=CASE WHEN attempts >= ? THEN 'failed' ELSE 'queued' END, "
                     "error=CASE WHEN attempts >= ? THEN 'Đã giao cho bên gửi ' || attempts || ' lần mà không báo kết "
                     "quả — kiểm tra trên Zalo trước khi gửi lại' ELSE error END, locked_until=NULL, locked_by=NULL "
                     "WHERE status='sending' AND locked_until < ?", (MAX_ATTEMPTS, MAX_ATTEMPTS, niso))
        quiet = is_quiet(now, p)
        hour_ago = _iso(now - timedelta(hours=1))
        sent = {r[0]: r[1] for r in conn.execute(
            "SELECT conversation_id, COUNT(*) FROM zalo_outbox WHERE status IN ('sent','sending') AND kind<>'reply' "
            "AND COALESCE(sent_at, created_at) >= ? GROUP BY conversation_id", (hour_ago,))}
        sql = ("SELECT o.*, c.watch, c.notify, c.reply AS conv_reply FROM zalo_outbox o "
               "JOIN zalo_conversations c ON c.id=o.conversation_id WHERE o.status='queued' AND o.send_after <= ?")
        params: list[Any] = [niso]
        if conversation:
            row = zalo._find_conv(conn, conversation)
            sql += " AND o.conversation_id=?"
            params.append(row["id"] if row else -1)
        for r in conn.execute(sql + " ORDER BY o.kind='reply' DESC, o.kind='relay' DESC, o.id", params).fetchall():
            if len(picked) >= max(1, min(limit, 20)):
                break
            if not r["watch"] or (r["kind"] not in ("reply",) and not r["notify"]):
                conn.execute("UPDATE zalo_outbox SET status='cancelled', error='hội thoại đã tắt nhắn / ngừng theo dõi' "
                             "WHERE id=?", (r["id"],))
                continue
            if quiet and not r["ignore_quiet"] and r["kind"] in ("reminder", "overdue", "digest"):
                continue
            if r["kind"] != "reply":
                if sent.get(r["conversation_id"], 0) >= int(p["max_per_conversation_per_hour"]):
                    continue
                sent[r["conversation_id"]] = sent.get(r["conversation_id"], 0) + 1
            picked.append(r)
        lock = _iso(now + timedelta(minutes=LOCK_MINUTES))
        for r in picked:
            conn.execute("UPDATE zalo_outbox SET status='sending', locked_until=?, locked_by=?, attempts=attempts+1 "
                         "WHERE id=?", (lock, (worker or "extension")[:60], r["id"]))
        by_id = {o["id"]: _outbox_out(o) for o in conn.execute(
            _OUTBOX_SELECT + f" WHERE o.id IN ({','.join('?' * len(picked)) or 'NULL'})", [r["id"] for r in picked])}
        items = [by_id[r["id"]] for r in picked]  # giữ thứ tự ưu tiên: trả lời -> nhắn hộ -> còn lại
    keep = ("id", "conversation", "conversation_kind", "kind", "text", "mentions", "task_ids", "reply_id",
            "requested_by", "send_after", "attempts", "locked_until")
    return {"now": niso, "count": len(items), "items": [{k: o[k] for k in keep} for o in items],
            "how_to_send": ("Mỗi tin: mở đúng hội thoại theo tên (kiểm tra tiêu đề khớp), gõ text nguyên văn (tên "
                            "người chỉ là chữ, không gắn thẻ @); Enter là gửi, xuống dòng dùng Shift+Enter. Gửi xong "
                            "báo kết quả từng tin (sent / failed + lỗi).")}


def mark_outbox(outbox_id: int, status: str, error: str | None = None, worker: str | None = None) -> dict:
    if status not in ("sent", "failed", "cancelled"):
        raise ValueError("status phải là sent | failed | cancelled")
    now = _now()
    niso = _iso(now)
    with connect() as conn:
        o = conn.execute("SELECT * FROM zalo_outbox WHERE id=?", (outbox_id,)).fetchone()
        if o is None:
            raise ValueError(f"Không có tin #{outbox_id} trong hàng đợi")
        if o["status"] in ("sent", "cancelled", "expired") and status != "cancelled":
            return {"id": outbox_id, "status": o["status"], "note": "Tin đã ở trạng thái cuối, không đổi"}
        if status == "sent":
            conn.execute("UPDATE zalo_outbox SET status='sent', sent_at=?, error=NULL, locked_until=NULL WHERE id=?",
                         (niso, outbox_id))
            if o["reply_id"] and o["kind"] == "reply":
                conn.execute("UPDATE zalo_replies SET status='sent', reply_text=COALESCE(reply_text, ?), "
                             "replied_at=COALESCE(replied_at, ?) WHERE id=? AND status<>'sent'",
                             (o["text"], niso, o["reply_id"]))
            for tid in json.loads(o["task_ids"] or "[]"):
                if conn.execute("SELECT 1 FROM work_tasks WHERE id=?", (tid,)).fetchone():
                    _event(conn, tid, "sent", f"Đã gửi tin #{outbox_id} ({o['kind']})", worker or o["locked_by"], niso)
        elif status == "failed":
            err = nfc(error).strip()[:500] or "không rõ lỗi"
            if o["attempts"] < MAX_ATTEMPTS:
                conn.execute("UPDATE zalo_outbox SET status='queued', error=?, locked_until=NULL, locked_by=NULL, "
                             "send_after=? WHERE id=?",
                             (err, _iso(now + timedelta(minutes=5 * max(1, o["attempts"]))), outbox_id))
            else:
                conn.execute("UPDATE zalo_outbox SET status='failed', error=?, locked_until=NULL WHERE id=?",
                             (err, outbox_id))
                if o["reply_id"] and o["kind"] == "reply":
                    conn.execute("UPDATE zalo_replies SET note=? WHERE id=? AND status='claimed'",
                                 (f"Chưa gửi được: {err}", o["reply_id"]))
        else:
            conn.execute("UPDATE zalo_outbox SET status='cancelled', error=COALESCE(?, error), locked_until=NULL "
                         "WHERE id=?", (nfc(error).strip() or None, outbox_id))
        return _outbox_out(conn.execute(_OUTBOX_SELECT + " WHERE o.id=?", (outbox_id,)).fetchone())


def retry_outbox(outbox_id: int) -> dict:
    with connect() as conn:
        o = conn.execute("SELECT * FROM zalo_outbox WHERE id=?", (outbox_id,)).fetchone()
        if o is None:
            raise ValueError(f"Không có tin #{outbox_id}")
        if o["status"] not in ("failed", "expired", "cancelled"):
            raise ValueError("Chỉ gửi lại được tin lỗi / quá hạn / đã huỷ")
        conn.execute("UPDATE zalo_outbox SET status='queued', attempts=0, send_after=?, expires_at=NULL, "
                     "locked_until=NULL, locked_by=NULL WHERE id=?", (_iso(_now()), outbox_id))
        return _outbox_out(conn.execute(_OUTBOX_SELECT + " WHERE o.id=?", (outbox_id,)).fetchone())


def list_outbox(status: str | None = None, conversation_id: int | None = None, kind: str | None = None,
                limit: int = 50, offset: int = 0) -> dict:
    where, params = [], []
    if status:
        if status == "pending":
            where.append("o.status IN ('queued','sending')")
        else:
            where.append("o.status=?")
            params.append(status)
    if conversation_id:
        where.append("o.conversation_id=?")
        params.append(conversation_id)
    if kind:
        where.append("o.kind=?")
        params.append(kind)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    with connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM zalo_outbox o" + w, params).fetchone()[0]
        rows = conn.execute(_OUTBOX_SELECT + w + " ORDER BY o.id DESC LIMIT ? OFFSET ?",
                            [*params, max(1, min(limit, 200)), max(0, offset)]).fetchall()
        counts = {r[0]: r[1] for r in conn.execute("SELECT status, COUNT(*) FROM zalo_outbox GROUP BY status")}
    return {"total": total, "counts": counts, "items": [_outbox_out(r) for r in rows]}
