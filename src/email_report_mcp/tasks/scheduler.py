"""Bộ hẹn giờ chạy nền: nhắc việc, báo quá hạn, điểm việc sáng / chiều, giao việc tới giờ cho trợ lý."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from typing import Any

from ..config import settings
from ..db import connect
from .outbox import queue_message
from .people import _can_notify, _conv_row, ceo_conversation
from .policy import _at, _hm, _iso, _now, _put, _setting, is_quiet, log, policy
from .reminders import _digest_text, _line, _reminder_text
from .routine import _fire_routine, _fire_scan, _job_retry, _scan_due
from .rows import _TASK_SELECT, _event

ACTOR = "hẹn giờ"
SENDER = "trợ lý (hẹn giờ)"
_ACTIVE = " WHERE t.status IN ('open','in_progress') AND t.needs_confirm=0"


def _remind_target(conn: sqlite3.Connection, t: sqlite3.Row, ceo: dict | None) -> dict | None:
    for cid in (t["remind_conversation_id"], t["conversation_id"] if t["type"] in ("giao_viec",) else None):
        r = _conv_row(conn, cid)
        if _can_notify(r):
            return dict(r)  # type: ignore[arg-type]
    return ceo


def _send_reminders(conn: sqlite3.Connection, now: datetime, p: dict, ceo: dict | None, summary: dict) -> None:
    """Tới mốc nhắc -> gộp theo hội thoại thành tin nhắc. Nhắc hẹn và mốc CEO chỉ định được gửi cả trong giờ yên lặng
    (đúng giờ mới có ích); nhắc theo hạn thì chờ hết giờ yên lặng."""
    niso = _iso(now)
    stale = _iso(now - timedelta(minutes=int(p["expire_minutes"])))
    groups: dict[tuple[int, bool], tuple[dict, list[sqlite3.Row]]] = {}
    for t in conn.execute(_TASK_SELECT + _ACTIVE + " AND t.next_remind_at IS NOT NULL AND t.next_remind_at <= ?",
                          (niso,)).fetchall():
        plan = json.loads(t["remind_plan"] or "[]")
        fired = [x for x in plan if x <= niso]
        rest = [x for x in plan if x > niso]
        target = _remind_target(conn, t, ceo)
        if t["type"] == "tro_ly_lam":
            pass
        elif not target:
            _event(conn, t["id"], "note", "Không nhắc được: chưa có hội thoại nhận nhắc (hội thoại nhắn riêng với "
                   "CEO bật trả lời, hoặc nhóm giao việc đang tắt nhắn)", ACTOR, niso)
            summary["skipped"] += 1
        elif not any(x >= stale for x in fired):
            _event(conn, t["id"], "note", "Bỏ mốc nhắc đã quá lâu (máy chủ / máy gửi tạm dừng)", ACTOR, niso)
            summary["skipped"] += 1
        else:
            urgent = t["type"] == "nhac_hen" or bool(t["remind_explicit"])
            groups.setdefault((target["id"], urgent), (target, []))[1].append(t)
            conn.execute("UPDATE work_tasks SET remind_count=remind_count+1, last_reminded_at=? WHERE id=?",
                         (niso, t["id"]))
            _event(conn, t["id"], "reminded", f"Nhắc trong {target['name']}", ACTOR, niso)
            summary["reminders"] += 1
        conn.execute("UPDATE work_tasks SET remind_plan=?, next_remind_at=? WHERE id=?",
                     (json.dumps(rest), rest[0] if rest else None, t["id"]))
    for (cid, urgent), (conv, ts) in groups.items():
        text, mentions = _reminder_text(ts, conv, now)
        queue_message(conn, conv, text, "reminder", mentions=mentions, task_ids=[t["id"] for t in ts],
                      requested_by=SENDER, now=now, expire_minutes=int(p["expire_minutes"]), ignore_quiet=urgent,
                      dedupe_key=f"rem|{cid}|{niso}|{','.join(str(t['id']) for t in ts)}")
        summary["reminder_messages"] += 1


def _due_jobs(conn: sqlite3.Connection, now: datetime) -> list[dict]:
    """Việc giao cho trợ lý tới giờ (chỉ việc do CEO giao / đã xác nhận)."""
    niso = _iso(now)
    jobs: list[dict] = []
    for j in conn.execute(_TASK_SELECT + _ACTIVE + " AND t.type='tro_ly_lam' AND t.authorized=1 AND t.job_fired_at "
                          "IS NULL AND t.due_at IS NOT NULL AND t.due_at <= ?", (niso,)).fetchall():
        if _job_retry.get(j["id"], (0, ""))[1] > niso:
            continue
        conn.execute("UPDATE work_tasks SET job_fired_at=? WHERE id=?", (niso, j["id"]))
        _event(conn, j["id"], "job_due", "Tới giờ trợ lý làm việc này", ACTOR, niso)
        jobs.append({"id": j["id"], "title": j["title"], "detail": j["detail"], "due_at": j["due_at"],
                     "conversation": j["remind_conversation"] or j["conversation"]})
    return jobs


def _close_past_appointments(conn: sqlite3.Connection, now: datetime) -> int:
    """Nhắc hẹn qua giờ 1 tiếng thì tự đóng — trừ khi tin nhắc còn chờ gửi hoặc gửi lỗi (vẫn để mở cho CEO thấy)."""
    niso = _iso(now)
    rows = conn.execute(
        "SELECT t.id FROM work_tasks t WHERE t.type='nhac_hen' AND t.status IN ('open','in_progress') "
        "AND t.remind_count > 0 AND t.next_remind_at IS NULL AND t.due_at <= ? AND NOT EXISTS (SELECT 1 FROM "
        "zalo_outbox o, json_each(o.task_ids) j WHERE o.kind='reminder' AND j.value=t.id AND o.status IN "
        "('queued','sending','failed','expired'))", (_iso(now - timedelta(hours=1)),)).fetchall()
    for r in rows:
        conn.execute("UPDATE work_tasks SET status='done', done_at=?, done_note='Đã nhắc, qua giờ hẹn', "
                     "updated_at=? WHERE id=?", (niso, niso, r["id"]))
        _event(conn, r["id"], "done", "Đã nhắc, qua giờ hẹn", ACTOR, niso)
    return len(rows)


def _escalate_overdue(conn: sqlite3.Connection, now: datetime, p: dict, ceo: dict) -> int:
    """Quá hạn chưa báo xong -> báo CEO, mỗi việc một lần, gộp một tin."""
    niso = _iso(now)
    limit = _iso(now - timedelta(minutes=int(p["overdue_after_minutes"])))
    over = conn.execute(_TASK_SELECT + _ACTIVE + " AND t.type IN ('giao_viec','sep_can_lam','cho_phan_hoi',"
                        "'tro_ly_lam') AND t.escalated_at IS NULL AND t.due_at IS NOT NULL AND t.due_at <= ? "
                        "ORDER BY t.due_at", (limit,)).fetchall()
    if not over:
        return 0
    text = "Việc quá hạn chưa thấy báo xong:\n" + "\n".join(_line(t, now) for t in over[:15])
    if len(over) > 15:
        text += f"\n... và {len(over) - 15} việc khác"
    text += "\nNhắn 'xong #id' nếu đã xong, 'dời #id sang ...' để đổi hạn."
    queue_message(conn, ceo, text, "overdue", task_ids=[t["id"] for t in over], requested_by=SENDER, now=now,
                  expire_minutes=int(p["expire_minutes"]),
                  dedupe_key=f"over|{niso}|{','.join(str(t['id']) for t in over)}")
    for t in over:
        conn.execute("UPDATE work_tasks SET escalated_at=? WHERE id=?", (niso, t["id"]))
        _event(conn, t["id"], "escalated", f"Báo CEO việc quá hạn ({ceo['name']})", ACTOR, niso)
    return len(over)


def _send_digests(conn: sqlite3.Connection, now: datetime, p: dict, ceo: dict) -> list[str]:
    """Điểm việc buổi sáng / tổng kết chiều (ngày làm việc), mỗi loại một lần mỗi ngày."""
    day = now.date().isoformat()
    sent: list[str] = []
    for key, tm_s in (("morning", p.get("daily_digest_time")), ("evening", p.get("evening_digest_time"))):
        tm = _hm(tm_s) if tm_s else None
        if not tm:
            continue
        start = _at(now, tm)
        if not start <= now < start + timedelta(hours=3) or _setting(conn, f"digest_{key}_last") == day:
            continue
        text = _digest_text(conn, now, evening=key == "evening")
        if text:
            queue_message(conn, ceo, text, "digest", requested_by=SENDER, now=now, expire_minutes=180,
                          dedupe_key=f"digest|{key}|{day}")
            sent.append(key)
        _put(conn, f"digest_{key}_last", day)
    return sent


def tick(now: datetime | None = None) -> dict:
    """Một nhịp hẹn giờ. An toàn khi chạy lặp (chống trùng).

    policy.enabled = false chỉ tắt các tin TỰ ĐỘNG (nhắc việc, quá hạn, điểm việc); việc CEO giao cho trợ lý và quét
    việc trong tin mới vẫn chạy."""
    p = policy()
    now = now or _now()
    summary: dict[str, Any] = {"now": _iso(now), "reminders": 0, "reminder_messages": 0, "overdue": 0, "jobs": [],
                               "auto_done": 0, "digests": [], "skipped": 0}
    with connect() as conn:
        if p["enabled"]:
            ceo = ceo_conversation(conn)
            _send_reminders(conn, now, p, ceo, summary)
            summary["auto_done"] = _close_past_appointments(conn, now)
            if ceo:
                from ..ceo import meetings

                summary["meetings"] = meetings.remind(conn, now, ceo)
            if ceo and not is_quiet(now, p):
                summary["overdue"] = _escalate_overdue(conn, now, p, ceo)
            if ceo and now.isoweekday() in settings.work_days:
                summary["digests"] = _send_digests(conn, now, p, ceo)
        summary["jobs"] = _due_jobs(conn, now)
        scan = _scan_due(conn, now, p)
        if scan:
            summary["scan"] = scan
    if summary["jobs"]:
        _fire_routine(summary["jobs"], now)
    if scan:
        _fire_scan(scan)
    return summary


_worker: threading.Thread | None = None


def _loop() -> None:
    while True:
        try:
            tick()
        except Exception:  # noqa: BLE001
            log.exception("Bộ hẹn giờ nhắc việc lỗi")
        try:
            from .. import schedules

            schedules.tick()
        except Exception:  # noqa: BLE001
            log.exception("Lịch tự động lỗi")
        try:
            from ..sources import sync

            sync.tick()
        except Exception:  # noqa: BLE001
            log.exception("Đồng bộ CRM, kế toán lỗi")
        time.sleep(max(5, settings.task_tick_seconds))


def start_scheduler() -> None:
    global _worker
    if not settings.task_scheduler or (_worker and _worker.is_alive()):
        return
    _worker = threading.Thread(target=_loop, name="task-scheduler", daemon=True)
    _worker.start()
    log.info("Bộ hẹn giờ nhắc việc đang chạy (mỗi %s giây)", settings.task_tick_seconds)
