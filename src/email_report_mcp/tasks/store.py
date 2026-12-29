"""Việc: tạo (chống trùng), cập nhật, tìm, bảng việc theo ngày."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import date, datetime, timedelta
from typing import Any

from .. import db, zalo
from ..db import connect, nfc, norm
from .people import _can_notify, _conv_row, ceo_conversation, commanders, is_commander, resolve_people
from .policy import _iso, _now, ACTIVE, policy, PRIORITIES, SOURCES, STATUSES, task_rules, TYPES
from .reminders import plan_reminders
from .rows import _event, _get, _outbox_out, _OUTBOX_SELECT, _squash, _task_out, _TASK_SELECT


def _dedupe_key(type_: str, title: str, assignee: str | None, conv_id: int | None) -> str:
    raw = f"{type_}|{_squash(assignee)}|{_squash(title)[:160]}|{conv_id or ''}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:24]


def _tokens(text: str | None) -> set[str]:
    return {w for w in _squash(text).split() if len(w) > 1 or w.isdigit()}


def _similar(a: str | None, b: str | None) -> float:
    x, y = _tokens(a), _tokens(b)
    score = len(x & y) / len(x | y) if x and y else 0.0
    if {w for w in x if w.isdigit()} != {w for w in y if w.isdigit()}:
        score = min(score, 0.79)   # "lô 1" / "lô 2": giống câu chữ nhưng là hai việc -> chỉ gợi ý, không coi là trùng
    return score


def _fts(conn: sqlite3.Connection, tid: int) -> None:
    conn.execute("DELETE FROM work_tasks_fts WHERE rowid=?", (tid,))
    t = conn.execute("SELECT title, detail, assignee, assigner FROM work_tasks WHERE id=?", (tid,)).fetchone()
    if t:
        conn.execute("INSERT INTO work_tasks_fts(rowid, title, detail, people) VALUES (?,?,?,?)",
                     (tid, norm(t["title"]), norm(t["detail"]),
                      norm(" ".join(filter(None, [t["assignee"], t["assigner"]])))))


def _resolve_conv(conn: sqlite3.Connection, name: str | None, field: str, need_notify: bool = False) -> int | None:
    if not name or not str(name).strip():
        return None
    row = zalo._find_conv(conn, str(name))
    if row is None:
        raise ValueError(f"{field}: chưa đăng ký hội thoại Zalo {name!r}")
    if need_notify and not _can_notify(row):
        raise ValueError(f"{field}: hội thoại {row['name']!r} đang tắt nhắn chủ động (notify) hoặc ngừng theo dõi")
    return row["id"]


def save_tasks(items: list[dict], actor: str = "trợ lý") -> dict:
    """Tạo việc (chống trùng). Trả về created / duplicates / possible_duplicates / errors."""
    p = policy()
    now = _now()
    niso = _iso(now)
    created: list[dict] = []
    duplicates: list[dict] = []
    possible: list[dict] = []
    errors: list[dict] = []
    warnings: list[str] = []
    with connect() as conn:
        for i, it in enumerate(items):
            try:
                type_ = (it.get("type") or "giao_viec").strip()
                if type_ not in TYPES:
                    raise ValueError(f"type {type_!r} không hợp lệ ({', '.join(TYPES)})")
                title = nfc(it.get("title")).strip()
                if not title:
                    raise ValueError("thiếu title (việc gì)")
                if len(title) > 300:
                    title = title[:299] + "…"
                detail = nfc(it.get("detail")).strip()[:5000] or None
                conv_id = _resolve_conv(conn, it.get("conversation"), "conversation")
                remind_conv_id = _resolve_conv(conn, it.get("remind_in"), "remind_in", need_notify=True)
                due_at = zalo.parse_dt(it.get("due_at"), "due_at")
                if due_at and datetime.fromisoformat(due_at) > now + timedelta(days=730):
                    raise ValueError("due_at quá xa (> 2 năm)")
                priority = it.get("priority") or "normal"
                if priority not in PRIORITIES:
                    raise ValueError("priority phải là normal hoặc high")
                source = it.get("source") or ("ceo" if it.get("reply_id") else
                                              "email" if it.get("source_report_id") else "zalo")
                if source not in SOURCES:
                    raise ValueError(f"source phải là một trong {SOURCES}")
                authorized, reply_id = 0, None
                if it.get("reply_id"):
                    rr = conn.execute("SELECT * FROM zalo_replies WHERE id=?", (int(it["reply_id"]),)).fetchone()
                    if rr is None:
                        raise ValueError(f"reply_id={it['reply_id']} không tồn tại")
                    reply_id = rr["id"]
                    authorized = int(is_commander(rr["asker"], _conv_row(conn, rr["conversation_id"])))
                    if type_ == "tro_ly_lam" and not authorized:
                        raise ValueError(f"{rr['asker']!r} không phải CEO / người được ra lệnh — không nhận việc "
                                         "giao cho trợ lý")
                if source == "admin":
                    authorized = 1
                zid = it.get("source_zalo_id")
                src = conn.execute("SELECT sender, conversation_id FROM zalo_messages WHERE id=?",
                                   (zid,)).fetchone() if zid else None
                if src is None:
                    zid = None
                elif type_ == "tro_ly_lam" and is_commander(src["sender"], _conv_row(conn, src["conversation_id"])):
                    authorized = 1   # chính CEO nhắn trong nhóm (tên người gửi do máy chủ lưu, không phải LLM khai)
                rid = it.get("source_report_id")
                if rid and not conn.execute("SELECT 1 FROM reports WHERE id=?", (rid,)).fetchone():
                    rid = None
                assignee = nfc(it.get("assignee")).strip() or None
                people = resolve_people(assignee)
                mentions = [nfc(m).strip().lstrip("@") for m in (it.get("mentions") or []) if nfc(m).strip()] \
                    or [x["zalo_name"] for x in people]
                emp_ids = {x["employee_id"] for x in people if x["employee_id"]}
                needs_confirm = bool(it.get("needs_confirm"))
                if type_ == "tro_ly_lam" and not authorized:
                    # Lệnh nhặt được khi quét nhóm: chưa chắc của CEO -> chờ xác nhận rồi trợ lý mới làm và gửi tin
                    needs_confirm = True
                    warnings.append(f"#{i}: việc giao cho trợ lý lấy từ tin quét được — chờ CEO xác nhận mới làm "
                                    "(tin do CEO nhắn thì truyền source_zalo_id)")
                if any(x.get("ambiguous") for x in people):
                    needs_confirm = True
                    warnings.append(f"#{i}: tên trùng nhiều nhân viên — " + "; ".join(
                        f"{x['input']}: {', '.join(x['ambiguous'])}" for x in people if x.get("ambiguous")))
                key = _dedupe_key(type_, title, assignee, conv_id)
                old = conn.execute("SELECT * FROM work_tasks WHERE dedupe_key=?", (key,)).fetchone()
                if old is not None and old["status"] in ACTIVE:
                    duplicates.append({"index": i, "task_id": old["id"], "title": old["title"],
                                       "note": "Đã có việc này (đang mở) — dùng update_task nếu cần sửa"})
                    continue
                if old is not None:  # việc cũ đã xong / huỷ -> việc mới cùng nội dung (vd việc lặp lại hằng tuần)
                    key = f"{key}|{niso}"
                similar = [r for r in conn.execute(
                    "SELECT id, title, assignee, due_at, status FROM work_tasks WHERE status IN ('open','in_progress') "
                    "AND type=?", (type_,)) if _squash(r["assignee"]) == _squash(assignee)
                    and _similar(r["title"], title) >= 0.5]
                strong = [r for r in similar if _similar(r["title"], title) >= 0.8
                          and (not due_at or not r["due_at"] or r["due_at"][:10] == due_at[:10])]
                if strong:
                    duplicates.append({"index": i, "task_id": strong[0]["id"], "title": strong[0]["title"],
                                       "note": "Gần như trùng việc đang mở — dùng update_task nếu cần sửa"})
                    continue
                explicit = it.get("remind_at")
                plan = plan_reminders(type_, due_at, now, p, explicit if explicit else None)
                fixed = json.dumps(plan) if explicit else None
                cur = conn.execute(
                    """INSERT INTO work_tasks(type, title, detail, assigner, assignee, assignee_employee_id, mentions,
                       conversation_id, remind_conversation_id, source, source_zalo_id, source_report_id,
                       source_reply_id, authorized, dedupe_key, priority, status, needs_confirm, due_at, due_text,
                       remind_plan, next_remind_at, remind_explicit, created_at, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'open',?,?,?,?,?,?,?,?)""",
                    (type_, title, detail, nfc(it.get("assigner")).strip() or None, assignee,
                     next(iter(emp_ids)) if len(emp_ids) == 1 else None, json.dumps(mentions, ensure_ascii=False),
                     conv_id, remind_conv_id, source, zid, rid, reply_id, authorized, key, priority,
                     int(needs_confirm), due_at, nfc(it.get("due_text")).strip() or None,
                     json.dumps(plan), plan[0] if plan else None, fixed, niso, niso))
                tid = cur.lastrowid
                _fts(conn, tid)
                _event(conn, tid, "created", f"Nguồn: {source}" + (f", hạn {due_at}" if due_at else ""), actor, niso)
                t = _task_out(_get(conn, tid), now, brief=True)
                t["people"] = people
                t["remind_plan"] = plan
                created.append(t)
                if similar:
                    possible.append({"task_id": tid, "similar_to": [
                        {"task_id": r["id"], "title": r["title"], "due_at": r["due_at"]} for r in similar[:3]]})
            except (ValueError, TypeError) as e:
                errors.append({"index": i, "error": str(e)})
    out: dict[str, Any] = {"created": created, "duplicates": duplicates, "errors": errors}
    if possible:
        out["possible_duplicates"] = possible
        out["next_step"] = ("Có việc mới giống việc đang mở (possible_duplicates): nếu đúng là một việc thì "
                            "update_task(status='cancelled', note='trùng #...') cho việc mới.")
    if warnings:
        out["warnings"] = warnings
    return out


def _replan(conn: sqlite3.Connection, t: sqlite3.Row, now: datetime, explicit: list[str] | None = None) -> None:
    """Tính lại mốc nhắc. Mốc CEO chỉ định (explicit) được giữ khi đổi trạng thái / xác nhận / đổi loại việc; chỉ đổi
    hạn mới bỏ (update_task xoá remind_explicit)."""
    fixed = json.dumps(explicit) if explicit is not None else t["remind_explicit"]
    if explicit is None and fixed:
        explicit = json.loads(fixed)
    plan = plan_reminders(t["type"], t["due_at"], now, policy(), explicit) if t["status"] in ACTIVE else []
    conn.execute("UPDATE work_tasks SET remind_plan=?, next_remind_at=?, remind_explicit=? WHERE id=?",
                 (json.dumps(plan), plan[0] if plan else None, fixed, t["id"]))


def update_task(task_id: int, data: dict, actor: str = "trợ lý", authorized: bool = False) -> dict:
    """authorized=True: người thao tác có quyền ra lệnh (trang web, CEO qua Trợ lý AI) — xác nhận việc giao cho trợ lý
    thì việc đó được phép gửi tin."""
    now = _now()
    niso = _iso(now)
    with connect() as conn:
        t = conn.execute("SELECT * FROM work_tasks WHERE id=?", (task_id,)).fetchone()
        if t is None:
            raise ValueError(f"Không có việc #{task_id}")
        sets: dict[str, Any] = {}
        changes: list[str] = []
        replan = False
        explicit: list[str] | None = None
        status = data.get("status")
        if status is not None:
            if status not in STATUSES:
                raise ValueError(f"status phải là một trong {STATUSES}")
            if status != t["status"]:
                sets["status"] = status
                if status == "done":
                    sets["done_at"] = niso
                    sets["done_note"] = nfc(data.get("note")).strip() or None
                elif status in ACTIVE and t["status"] not in ACTIVE:
                    sets.update(done_at=None, done_note=None, escalated_at=None)
                replan = True
        for field in ("title", "detail", "due_text", "assigner"):
            if data.get(field) is not None:
                v = nfc(str(data[field])).strip() or None
                if field == "title" and not v:
                    raise ValueError("title không được để trống")
                if v != t[field]:
                    sets[field] = v
                    changes.append(field)
        if data.get("assignee") is not None:
            assignee = nfc(str(data["assignee"])).strip() or None
            people = resolve_people(assignee)
            ids = {x["employee_id"] for x in people if x["employee_id"]}
            sets.update(assignee=assignee, assignee_employee_id=next(iter(ids)) if len(ids) == 1 else None,
                        mentions=json.dumps([x["zalo_name"] for x in people], ensure_ascii=False))
            changes.append("assignee")
        if data.get("mentions") is not None:
            sets["mentions"] = json.dumps([nfc(m).strip().lstrip("@") for m in data["mentions"] if nfc(m).strip()],
                                          ensure_ascii=False)
        if "due_at" in data:
            due = zalo.parse_dt(data.get("due_at"), "due_at")
            if due != t["due_at"]:
                sets.update(due_at=due, escalated_at=None, job_fired_at=None, remind_explicit=None)
                changes.append(f"hạn {t['due_at'] or 'trống'} -> {due or 'trống'}")
                replan = True
        if data.get("priority") is not None:
            if data["priority"] not in PRIORITIES:
                raise ValueError("priority phải là normal hoặc high")
            sets["priority"] = data["priority"]
        if data.get("type") is not None:
            if data["type"] not in TYPES:
                raise ValueError("type không hợp lệ")
            sets["type"] = data["type"]
            replan = True
        if data.get("needs_confirm") is not None:
            sets["needs_confirm"] = int(bool(data["needs_confirm"]))
            replan = True
            if t["type"] == "tro_ly_lam" and not data["needs_confirm"] and not t["authorized"]:
                rr = conn.execute("SELECT asker, conversation_id FROM zalo_replies WHERE id=?",
                                  (data.get("reply_id"),)).fetchone() if data.get("reply_id") else None
                if not authorized and not (rr and is_commander(rr["asker"], _conv_row(conn, rr["conversation_id"]))):
                    raise ValueError(f"Việc #{task_id} giao cho trợ lý phải do CEO xác nhận: trên trang web, hoặc kèm "
                                     "reply_id của tin CEO nhắn xác nhận")
                sets["authorized"] = 1
        if "conversation" in data:
            sets["conversation_id"] = _resolve_conv(conn, data.get("conversation"), "conversation")
        if "remind_in" in data:
            sets["remind_conversation_id"] = _resolve_conv(conn, data.get("remind_in"), "remind_in", True)
        if data.get("remind_at") is not None:
            explicit = list(data["remind_at"])
            replan = True
        if data.get("snooze_until"):
            explicit = [data["snooze_until"]]
            replan = True
        if sets:
            sets["updated_at"] = niso
            conn.execute(f"UPDATE work_tasks SET {', '.join(k + '=?' for k in sets)} WHERE id=?",
                         [*sets.values(), task_id])
            _fts(conn, task_id)
        note = nfc(data.get("note")).strip() or None
        if "status" in sets:
            ev = {"done": "done", "cancelled": "cancelled", "in_progress": "progress"}.get(sets["status"], "reopened")
            _event(conn, task_id, ev, note, actor, niso)
        elif note:
            _event(conn, task_id, "progress" if t["status"] == "in_progress" else "note", note, actor, niso)
        if changes:
            _event(conn, task_id, "updated", "; ".join(changes), actor, niso)
        if replan:
            _replan(conn, conn.execute("SELECT * FROM work_tasks WHERE id=?", (task_id,)).fetchone(), now, explicit)
        return _task_out(_get(conn, task_id), now)


def delete_task(task_id: int) -> bool:
    with connect() as conn:
        conn.execute("DELETE FROM work_tasks_fts WHERE rowid=?", (task_id,))
        return conn.execute("DELETE FROM work_tasks WHERE id=?", (task_id,)).rowcount > 0


# Nhóm việc trên trang web, mỗi việc thuộc đúng một nhóm. Nhắc hẹn không ghi nơi nhắc thì tin nhắc về chat riêng với CEO
# (scheduler._remind_target), nên là việc của CEO; nhắc trong nhóm khác là việc CEO nhờ.
_MINE = "(t.type='sep_can_lam' OR (t.type='nhac_hen' AND (t.remind_conversation_id IS NULL OR t.remind_conversation_id IS ?)))"
SCOPES = {"mine": _MINE, "given": f"(t.type<>'cho_phan_hoi' AND NOT {_MINE})", "waiting": "t.type='cho_phan_hoi'"}


def scope_where(scope: str, conn: sqlite3.Connection) -> tuple[str, list[Any]]:
    if scope not in SCOPES:
        raise ValueError("scope: " + " | ".join(SCOPES))
    sql = SCOPES[scope]
    return sql, [(ceo_conversation(conn) or {}).get("id")] * sql.count("?")


def _where(status: str | None, type_: str | None, assignee: str | None, conversation: str | None,
           conversation_id: int | None, q: str | None, due_from: str | None, due_to: str | None,
           needs_confirm: bool | None, source: str | None, now: datetime) -> tuple[str, list[Any]]:
    where: list[str] = []
    params: list[Any] = []
    status = status or "active"
    if status == "active":
        where.append("t.status IN ('open','in_progress')")
    elif status == "overdue":
        where.append("t.status IN ('open','in_progress') AND t.due_at IS NOT NULL AND t.due_at < ?")
        params.append(_iso(now))
    elif status != "all":
        if status not in STATUSES:
            raise ValueError("status: active | overdue | open | in_progress | done | cancelled | all")
        where.append("t.status=?")
        params.append(status)
    if type_:
        types = [x.strip() for x in type_.split(",") if x.strip()]
        where.append(f"t.type IN ({','.join('?' * len(types))})")
        params += types
    if assignee:
        where.append("(norm(COALESCE(t.assignee,'')) LIKE ? OR norm(COALESCE(t.mentions,'')) LIKE ?)")
        params += [f"%{_squash(assignee)}%"] * 2
    if conversation:
        where.append("(c.name_norm LIKE ? OR rc.name_norm LIKE ?)")
        params += [f"%{_squash(conversation)}%"] * 2
    if conversation_id:
        where.append("(t.conversation_id=? OR t.remind_conversation_id=?)")
        params += [conversation_id, conversation_id]
    if q and q.strip():
        terms = [w for w in re.findall(r"\w+", norm(q))]
        if terms:
            where.append("t.id IN (SELECT rowid FROM work_tasks_fts WHERE work_tasks_fts MATCH ?)")
            params.append(" ".join(f'"{w}"*' for w in terms))
    df = db._check_date(due_from, "due_from")
    dt = db._check_date(due_to, "due_to")
    if df:
        where.append("substr(t.due_at,1,10) >= ?")
        params.append(df)
    if dt:
        where.append("substr(t.due_at,1,10) <= ?")
        params.append(dt)
    if needs_confirm is not None:
        where.append("t.needs_confirm=?")
        params.append(int(needs_confirm))
    if source:
        where.append("t.source=?")
        params.append(source)
    return (" WHERE " + " AND ".join(where)) if where else "", params


def list_tasks(status: str | None = "active", type_: str | None = None, assignee: str | None = None,
               conversation: str | None = None, q: str | None = None, due_from: str | None = None,
               due_to: str | None = None, needs_confirm: bool | None = None, source: str | None = None,
               limit: int = 50, offset: int = 0, conversation_id: int | None = None, brief: bool = True,
               scope: str | None = None) -> dict:
    now = _now()
    w, params = _where(status, type_, assignee, conversation, conversation_id, q, due_from, due_to, needs_confirm,
                       source, now)
    order = (" ORDER BY t.done_at DESC, t.id DESC" if status in ("done", "cancelled")
             else " ORDER BY t.due_at IS NULL, t.due_at, t.priority='high' DESC, t.id DESC")
    with connect() as conn:
        if scope:
            sql, more = scope_where(scope, conn)
            w, params = (w + " AND " if w else " WHERE ") + sql, params + more
        total = conn.execute("SELECT COUNT(*) FROM work_tasks t LEFT JOIN zalo_conversations c ON c.id=t.conversation_id "
                             "LEFT JOIN zalo_conversations rc ON rc.id=t.remind_conversation_id" + w,
                             params).fetchone()[0]
        rows = conn.execute(_TASK_SELECT + w + order + " LIMIT ? OFFSET ?",
                            [*params, max(1, min(limit, 500)), max(0, offset)]).fetchall()
    return {"total": total, "count": len(rows), "now": _iso(now),
            "tasks": [_task_out(r, now, brief=brief) for r in rows]}


def get_task(task_id: int) -> dict | None:
    now = _now()
    with connect() as conn:
        r = _get(conn, task_id)
        if r is None:
            return None
        t = _task_out(r, now)
        t["events"] = [dict(e) for e in conn.execute(
            "SELECT at, type, actor, detail FROM work_task_events WHERE task_id=? ORDER BY id", (task_id,))]
        if t["source_zalo_id"]:
            m = conn.execute("SELECT m.id, m.sender, m.sent_at, m.text, c.name AS conversation FROM zalo_messages m "
                             "JOIN zalo_conversations c ON c.id=m.conversation_id WHERE m.id=?",
                             (t["source_zalo_id"],)).fetchone()
            t["source_zalo"] = dict(m) if m else None
        if t["source_report_id"]:
            e = conn.execute("SELECT id, sender_name, sender_email, subject, sent_at, summary FROM reports WHERE id=?",
                             (t["source_report_id"],)).fetchone()
            t["source_report"] = dict(e) if e else None
        if t["source_reply_id"]:
            q = conn.execute("SELECT r.id, r.asker, r.asked_at, r.question, c.name AS conversation FROM zalo_replies r "
                             "JOIN zalo_conversations c ON c.id=r.conversation_id WHERE r.id=?",
                             (t["source_reply_id"],)).fetchone()
            t["source_request"] = dict(q) if q else None
        t["messages"] = [o for o in (_outbox_out(r) for r in conn.execute(
            _OUTBOX_SELECT + " WHERE o.task_ids LIKE ? ORDER BY o.id", (f"%{task_id}%",))) if task_id in o["task_ids"]]
    return t


def agenda(day: str | None = None, limit: int = 30) -> dict:
    """Bảng việc: quá hạn, đến hạn hôm nay, sắp tới 7 ngày, chưa có hạn, cần xác nhận, xong hôm nay."""
    now = _now()
    d = db._check_date(day, "date") or now.date().isoformat()
    nxt = (date.fromisoformat(d) + timedelta(days=7)).isoformat()
    niso = _iso(now)
    counts: list[int] = []   # đếm đủ, không phụ thuộc limit
    with connect() as conn:
        def q(sql: str, *params: Any) -> list[dict]:
            counts.append(conn.execute("SELECT COUNT(*) FROM work_tasks t" + sql, params).fetchone()[0])
            return [_task_out(r, now, brief=True) for r in conn.execute(_TASK_SELECT + sql + f" LIMIT {limit}", params)]

        act = " WHERE t.status IN ('open','in_progress') AND t.needs_confirm=0"
        out = {
            "date": d, "now": niso,
            "overdue": q(act + " AND t.due_at < ? ORDER BY t.due_at", niso),
            "due_today": q(act + " AND substr(t.due_at,1,10)=? AND t.due_at >= ? ORDER BY t.due_at", d, niso),
            "upcoming": q(act + " AND substr(t.due_at,1,10)>? AND substr(t.due_at,1,10)<=? ORDER BY t.due_at", d, nxt),
            "no_due": q(act + " AND t.due_at IS NULL ORDER BY t.id DESC"),
            "needs_confirm": q(" WHERE t.status IN ('open','in_progress') AND t.needs_confirm=1 ORDER BY t.id DESC"),
            "done_today": q(" WHERE t.status='done' AND substr(t.done_at,1,10)=? ORDER BY t.done_at DESC", d),
        }
        out["counts"] = dict(zip((k for k, v in out.items() if isinstance(v, list)), counts))
        out["counts"]["active_total"] = conn.execute(
            "SELECT COUNT(*) FROM work_tasks WHERE status IN ('open','in_progress')").fetchone()[0]
    return out


def cycle_summary() -> dict:
    """Phần công việc + hàng đợi gửi cho start_cycle."""
    p = policy()
    now = _now()
    a = agenda(limit=15)
    with connect() as conn:
        jobs = [_task_out(r, now, brief=True) for r in conn.execute(
            _TASK_SELECT + " WHERE t.type='tro_ly_lam' AND t.status IN ('open','in_progress') AND t.needs_confirm=0 "
            "AND t.due_at IS NOT NULL AND (t.job_fired_at IS NOT NULL OR t.due_at <= ?) ORDER BY t.due_at LIMIT 10",
            (_iso(now + timedelta(minutes=15)),))]
        queued = conn.execute("SELECT COUNT(*) FROM zalo_outbox WHERE status IN ('queued','sending')").fetchone()[0]
        failed = conn.execute("SELECT COUNT(*) FROM zalo_outbox WHERE status='failed' AND created_at >= ?",
                              (_iso(now - timedelta(days=1)),)).fetchone()[0]
    return {
        "tasks": {"overdue": a["overdue"], "due_today": a["due_today"], "needs_confirm": a["needs_confirm"],
                  "assistant_jobs_due": jobs, "counts": a["counts"]},
        "outbox": {"sender": p["outbox_sender"], "pending": queued, "failed_last_24h": failed},
        "task_rules": task_rules(),
        "commanders": commanders(),
    }
