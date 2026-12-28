"""Tính mốc nhắc và soạn tin nhắc / điểm việc theo mẫu cố định (không tốn lượt LLM)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta

from .. import zalo
from .policy import _at, _hm, _iso, after_quiet, due_label, WEEKDAYS
from .rows import _TASK_SELECT


def plan_reminders(type_: str, due_at: str | None, now: datetime, p: dict,
                   explicit: list[str] | None = None) -> list[str]:
    """Các mốc nhắc (ISO) còn lại của một việc. explicit = mốc do CEO chỉ định (không dời theo giờ yên lặng)."""
    if explicit is not None:
        times = sorted({datetime.fromisoformat(zalo.parse_dt(x, "remind_at")) for x in explicit if str(x).strip()})
        return [_iso(t) for t in times if t > now][:10]
    if not due_at or type_ == "tro_ly_lam":
        return []
    due = datetime.fromisoformat(due_at)
    cands: list[datetime] = []
    if type_ == "nhac_hen":
        cands.append(due - timedelta(minutes=int(p["nhac_hen_before_minutes"])))
    else:
        mt = _hm(p.get("morning_time"))
        if p.get("morning_of_due") and mt and due.date() > now.date():
            m = _at(due, mt)
            if due - m >= timedelta(hours=2):
                cands.append(m)
        cands += [due - timedelta(minutes=int(b)) for b in p.get("before_minutes") or []]
    out: list[datetime] = []
    for c in cands:
        if c <= now:
            continue
        if type_ != "nhac_hen":  # nhắc hẹn: đúng giờ CEO cần, không dời
            c = after_quiet(c, p)
            if c >= due:
                continue
        out.append(c)
    if type_ == "nhac_hen" and not out and due > now:
        out.append(now)  # hẹn sắp tới mà đã qua mốc nhắc -> nhắc ngay
    res: list[datetime] = []
    for c in sorted(set(out)):
        if res and c - res[-1] < timedelta(minutes=30):
            continue
        res.append(c)
    cap = 1 if type_ == "nhac_hen" else max(int(p.get("max_reminders") or 0), 0)
    return [_iso(c) for c in res[:cap]]


def _people_tag(t: sqlite3.Row | dict) -> str:
    m = json.loads(t["mentions"] or "[]") if isinstance(t["mentions"], str) else (t["mentions"] or [])
    return ", ".join(m) if m else (t["assignee"] or "")


def _line(t: sqlite3.Row | dict, now: datetime, with_owner: bool = True) -> str:
    owner = f" — {t['assignee']}" if with_owner and t["assignee"] else ""
    when = due_label(t["due_at"], now) if t["due_at"] else (t["due_text"] or "chưa có hạn")
    where = f" (nhóm {t['conversation']})" if with_owner and t["conversation"] else ""
    return f"- #{t['id']} {t['title']}{owner} — hạn {when}{where}"


def _reminder_text(ts: list[sqlite3.Row], conv: dict, now: datetime) -> tuple[str, list[str]]:
    mentions: list[str] = []
    if conv["kind"] == "group":
        lines = []
        for t in ts:
            m = json.loads(t["mentions"] or "[]")
            mentions += m
            tag = ", ".join(m)   # chỉ ghi tên, không gắn thẻ @
            if t["type"] == "nhac_hen":
                lines.append(f"- {tag + ': ' if tag else ''}{t['title']} — lúc {due_label(t['due_at'], now)} (#{t['id']})")
            else:
                lines.append(f"- {tag + ': ' if tag else ''}{t['title']} — hạn {due_label(t['due_at'], now)} "
                             f"(#{t['id']})")
        head = "Trợ lý nhắc lịch:" if all(t["type"] == "nhac_hen" for t in ts) else "Trợ lý nhắc việc:"
        tail = "" if all(t["type"] == "nhac_hen" for t in ts) else "\nXong việc anh/chị báo lại trong nhóm giúp em ạ."
        return head + "\n" + "\n".join(lines) + tail, list(dict.fromkeys(mentions))
    lines = []
    for t in ts:
        if t["type"] == "nhac_hen":
            lines.append(f"- #{t['id']} {t['title']} — lúc {due_label(t['due_at'], now)}")
        else:
            lines.append(_line(t, now))
    return "Em nhắc việc:\n" + "\n".join(lines) + "\nNhắn 'xong #id' / 'dời #id sang ...' để cập nhật.", []


def _section(title: str, rows: list[sqlite3.Row], now: datetime, cap: int = 12) -> list[str]:
    if not rows:
        return []
    out = [f"{title} ({len(rows)}):"] + [_line(r, now) for r in rows[:cap]]
    if len(rows) > cap:
        out.append(f"... và {len(rows) - cap} việc khác (xem trang quản trị)")
    return out


def _digest_text(conn: sqlite3.Connection, now: datetime, evening: bool) -> str | None:
    niso = _iso(now)
    d = now.date().isoformat()
    act = _TASK_SELECT + " WHERE t.status IN ('open','in_progress') AND t.needs_confirm=0"
    overdue = conn.execute(act + " AND t.due_at < ? ORDER BY t.due_at", (niso,)).fetchall()
    if evening:
        done = conn.execute(_TASK_SELECT + " WHERE t.status='done' AND substr(t.done_at,1,10)=? ORDER BY t.done_at",
                            (d,)).fetchall()
        tomorrow = (now.date() + timedelta(days=1)).isoformat()
        tmr = conn.execute(act + " AND substr(t.due_at,1,10)=? ORDER BY t.due_at", (tomorrow,)).fetchall()
        parts = (_section("Đã xong hôm nay", done, now, 8) + _section("Còn quá hạn", overdue, now)
                 + _section("Ngày mai đến hạn", tmr, now))
        if not (overdue or tmr or done):
            return None
        return f"Tổng kết việc {WEEKDAYS[now.weekday()]} {now:%d/%m}:\n" + "\n".join(parts)
    today = conn.execute(act + " AND substr(t.due_at,1,10)=? AND t.due_at >= ? ORDER BY t.due_at", (d, niso)).fetchall()
    confirm = conn.execute(_TASK_SELECT + " WHERE t.status IN ('open','in_progress') AND t.needs_confirm=1 "
                           "ORDER BY t.id").fetchall()
    if not (overdue or today or confirm):
        return None
    parts = (_section("Quá hạn", overdue, now) + _section("Đến hạn hôm nay", today, now)
             + _section("Cần anh/chị xác nhận (chưa rõ người / hạn)", confirm, now, 6))
    return (f"Điểm việc {WEEKDAYS[now.weekday()]} {now:%d/%m}:\n" + "\n".join(parts)
            + "\nNhắn 'xong #id', 'dời #id sang thứ 6', 'huỷ #id' để cập nhật.")
