"""Lịch họp của CEO: xếp lịch (báo trùng giờ, tìm giờ trống), hồ sơ chuẩn bị, nhắc trước giờ, biên bản."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, datetime, time, timedelta
from typing import Any

from .. import clock, db, metrics, tasks, zalo
from ..config import settings
from ..db import connect, norm
from . import customers, files, goal
from .common import choice, delete as _delete, fetch, text, write

STATUSES = {"planned": "Sắp họp", "done": "Đã họp", "cancelled": "Đã huỷ"}
DEFAULT_MINUTES = 60
WORK_HOURS = ((time(8, 0), time(12, 0)), (time(13, 30), time(17, 30)))
_SELECT = "SELECT m.*, c.name AS customer FROM ceo_meetings m LEFT JOIN ceo_customers c ON c.id=m.customer_id"


def when(start: str, end: str | None = None) -> str:
    d = datetime.fromisoformat(start)
    span = f"{d:%H:%M}" + (f" – {datetime.fromisoformat(end):%H:%M}" if end else "")
    return f"{span} {tasks.WEEKDAYS[d.isoweekday() - 1]} {d:%d/%m}"


def _out(r: sqlite3.Row | dict) -> dict:
    d = dict(r)
    d["attendees"] = json.loads(d["attendees"])
    d["status_name"] = STATUSES[d["status"]]
    d["when"] = when(d["start_at"], d["end_at"])
    d["time"] = f"{d['start_at'][11:16]} – {d['end_at'][11:16]}"
    d["past"] = d["status"] == "planned" and d["end_at"] < db._now()    # họp xong mà chưa có biên bản
    return d


def conflicts(conn: sqlite3.Connection, start: str, end: str, exclude: int | None = None) -> list[dict]:
    return [_out(r) for r in conn.execute(_SELECT + " WHERE m.status='planned' AND m.start_at < ? AND m.end_at > ? AND m.id <> ? "
                                          "ORDER BY m.start_at", (end, start, exclude or 0))]


def people(value: Any) -> list[str]:
    """Tên người dự: khớp nhân viên thì ghi đủ họ tên, người ngoài giữ nguyên."""
    names = value if isinstance(value, list) else re.split(r"[,;\n]", str(value or ""))
    out = []
    for n in names:
        if (n := text(n, "người dự", 120)):
            found = tasks.resolve_people(n)
            out += [p["name"] if p["employee_id"] else p["input"] for p in found] or [n]
    return list(dict.fromkeys(out))[:30]


def save(data: dict, actor: str = "", meeting_id: int | None = None) -> dict:
    """Thêm hoặc sửa. Trùng giờ vẫn lưu, trả kèm conflicts để người dùng tự quyết."""
    with connect() as conn:
        old = fetch(conn, "ceo_meetings", meeting_id, "cuộc họp") if meeting_id else None
        values: dict[str, Any] = {}
        if "title" in data or old is None:
            values["title"] = text(data.get("title"), "tên cuộc họp", 200, required=True)
        start = zalo.parse_dt(data.get("start_at"), "giờ bắt đầu") or (old["start_at"] if old else None)
        if not start:
            raise ValueError("Thiếu giờ bắt đầu")
        length = timedelta(minutes=DEFAULT_MINUTES)
        if old is not None:
            length = datetime.fromisoformat(old["end_at"]) - datetime.fromisoformat(old["start_at"])
        if data.get("minutes"):
            length = timedelta(minutes=max(5, min(int(data["minutes"]), 24 * 60)))
        end = zalo.parse_dt(data.get("end_at"), "giờ kết thúc") or (datetime.fromisoformat(start) + length).isoformat(timespec="seconds")
        if end <= start:
            raise ValueError("Giờ kết thúc phải sau giờ bắt đầu")
        if datetime.fromisoformat(start) > clock.now() + timedelta(days=730):
            raise ValueError("Ngày họp quá xa (hơn 2 năm)")
        values |= {"start_at": start, "end_at": end}
        if old is not None and start != old["start_at"]:
            values["reminded_at"] = None          # dời giờ thì nhắc lại
        for k, label, limit in (("place", "địa điểm", 200), ("goal", "mục tiêu", 2000), ("note", "biên bản", 20000)):
            if k in data:
                values[k] = text(data[k], label, limit)
        if "attendees" in data:
            values["attendees"] = json.dumps(people(data["attendees"]), ensure_ascii=False)
        if data.get("status"):
            values["status"] = choice(data["status"], "trạng thái", STATUSES)
        if data.get("remind_minutes") is not None:
            values["remind_minutes"] = max(0, min(int(data["remind_minutes"]), 1440))
        if "customer" in data or "customer_id" in data:
            who = data.get("customer_id") or data.get("customer")
            found = customers.find(who) if who else None
            if who and not found:
                raise ValueError(f"Chưa có khách hàng {who!r} trong danh sách")
            values["customer_id"] = found["id"] if found else None
        elif old is None and len(hit := customers.mentioned(values["title"])) == 1:
            values["customer_id"] = hit[0]["id"]
        if old is None:
            values["created_by"] = actor
        mid = write(conn, "ceo_meetings", values, meeting_id)
        clash = conflicts(conn, start, end, mid)
        return _out(conn.execute(_SELECT + " WHERE m.id=?", (mid,)).fetchone()) | {
            "conflicts": [{"id": c["id"], "title": c["title"], "when": c["when"]} for c in clash]}


def get(meeting_id: int) -> dict | None:
    with connect() as conn:
        r = conn.execute(_SELECT + " WHERE m.id=?", (meeting_id,)).fetchone()
    return _out(r) | {"files": files.listing(meeting_id)} if r else None


def remove(meeting_id: int) -> bool:
    return _delete("ceo_meetings", meeting_id)


def listing(date_from: str | None = None, date_to: str | None = None, status: str | None = None, q: str | None = None) -> list[dict]:
    where, params = ["1=1"], []
    for value, name, op in ((date_from, "date_from", ">="), (date_to, "date_to", "<=")):
        if (d := db._check_date(value, name)):
            where.append(f"substr(m.start_at,1,10) {op} ?")
            params.append(d)
    if status:
        where.append("m.status=?")
        params.append(choice(status, "trạng thái", STATUSES))
    with connect() as conn:
        rows = [_out(r) for r in conn.execute(_SELECT + f" WHERE {' AND '.join(where)} ORDER BY m.start_at LIMIT 500", params)]
    if q:
        words = norm(q).split()
        rows = [r for r in rows if all(w in norm(f"{r['title']} {r['customer'] or ''} {' '.join(r['attendees'])}") for w in words)]
    planned = [r for r in rows if r["status"] == "planned"]
    for r in planned:
        r["clash"] = any(o is not r and o["start_at"] < r["end_at"] and o["end_at"] > r["start_at"] for o in planned)
    return rows


def without_minutes(days: int = 30) -> list[dict]:
    """Cuộc họp đã qua mà chưa ghi biên bản, mới nhất trước."""
    now = clock.now()
    rows = listing((now - timedelta(days=days)).date().isoformat(), now.date().isoformat(), "planned")
    return [r for r in rows if r["past"]][::-1]


def free_slots(days: int = 5, minutes: int = DEFAULT_MINUTES, start: str | None = None) -> list[dict]:
    """Khoảng trống đủ dài trong giờ làm việc, các ngày làm việc kế tiếp (kể cả hôm nay nếu còn)."""
    now = clock.now()
    day = date.fromisoformat(db._check_date(start, "start") or now.date().isoformat())
    need, out, left = timedelta(minutes=max(15, minutes)), [], max(1, min(days, 20))
    while left:
        if settings.is_work_day(day):
            left -= 1
            busy = [(datetime.fromisoformat(m["start_at"]), datetime.fromisoformat(m["end_at"]))
                    for m in listing(day.isoformat(), day.isoformat(), "planned")]
            for a, b in WORK_HOURS:
                cur, stop = (datetime.combine(day, x, settings.timezone) for x in (a, b))
                if cur < now < stop:                          # hôm nay: từ nửa giờ tròn kế tiếp
                    cur = now.replace(second=0, microsecond=0) + timedelta(minutes=30 - now.minute % 30)
                elif now >= stop:
                    continue
                for s, e in [*sorted(busy), (stop, stop)]:
                    if min(s, stop) - cur >= need:
                        out.append({"day": day.isoformat(), "from": f"{cur:%H:%M}", "to": f"{min(s, stop):%H:%M}",
                                    "weekday": tasks.WEEKDAYS[day.isoweekday() - 1]})
                    cur = max(cur, e)
        day += timedelta(days=1)
    return out


# --- Hồ sơ chuẩn bị -------------------------------------------------------------------------------------------------------
_TASK = ("id", "type", "title", "assignee", "due_at", "due_label", "overdue", "priority", "detail")


def prep(meeting_id: int) -> dict:
    """Đọc trước khi vào họp: dữ liệu cho từng điều cần chốt (points), bối cảnh, việc đang nợ của người dự, điều CEO phải chốt,
    việc đã quyết lần trước."""
    m = get(meeting_id)
    if not m:
        raise ValueError(f"Không có cuộc họp #{meeting_id}")
    active = tasks.list_tasks(limit=500, brief=False)["tasks"]
    out: dict[str, Any] = {"meeting": m, "people": []}
    for name in m["attendees"]:
        mine = [t for t in active if t["assignee"] and any(zalo.same_name(a.strip(), name) for a in t["assignee"].split(","))
                and t["type"] != "sep_can_lam"]
        if mine:
            out["people"].append({"name": name, "overdue": sum(t["overdue"] for t in mine),
                                  "tasks": [{k: t.get(k) for k in _TASK} for t in mine[:5]]})
    waiting = [t for t in active if t["type"] == "sep_can_lam"]
    if m["customer_id"]:
        c = customers.profile(m["customer_id"], recent=5)
        ids = {t["id"] for t in c["tasks"]}
        out["customer"] = c
        out["points"] = goal.search(m, c["aliases"])
        out["to_decide"] = [{k: t.get(k) for k in _TASK} for t in waiting if t["id"] in ids]
    else:                                                     # họp nội bộ: nhìn cả công ty
        since = (clock.now() - timedelta(days=7)).date().isoformat()
        out["points"] = goal.search(m)
        out["to_decide"] = [{k: t.get(k) for k in _TASK} for t in waiting]
        out["issues"] = [{k: x.get(k) for k in ("id", "subject", "summary", "employee_name", "sent_at")}
                         for x in db.attention_items(since, None, limit=30)["items"] if x.get("important")][:8]
        out["numbers"] = [{k: x[k] for k in ("code", "name", "unit", "value", "change_pct", "target_pct", "better")}
                          for x in metrics.summary()["metrics"]]
    with connect() as conn:
        r = conn.execute("SELECT id, title, start_at, note FROM ceo_meetings WHERE status='done' AND note IS NOT NULL AND id<>? AND "
                         "(customer_id=? OR norm(title)=?) ORDER BY start_at DESC LIMIT 1",
                         (meeting_id, m["customer_id"] or -1, norm(m["title"]))).fetchone()
        out["last_time"] = dict(r) if r else None
    return out


def finish(meeting_id: int, note: str | None) -> dict:
    """Ghi biên bản và đóng cuộc họp."""
    with connect() as conn:
        if fetch(conn, "ceo_meetings", meeting_id, "cuộc họp")["start_at"] > db._now():
            raise ValueError("Cuộc họp chưa diễn ra, chưa ghi biên bản được")
        write(conn, "ceo_meetings", {"status": "done", "note": text(note, "biên bản", 20000)}, meeting_id)
    return get(meeting_id)  # type: ignore[return-value]


# --- Nhắc trước giờ họp (bộ hẹn giờ gọi) -------------------------------------------------------------------------------------
def remind(conn: sqlite3.Connection, now: datetime, ceo: dict) -> int:
    """Tới giờ nhắc thì nhắn riêng CEO: họp gì, ở đâu, cần chốt gì. Mỗi cuộc họp một lần."""
    sent = 0
    for r in conn.execute(_SELECT + " WHERE m.status='planned' AND m.reminded_at IS NULL AND m.remind_minutes > 0 AND m.start_at > ? "
                          "AND m.start_at <= ?", (now.isoformat(timespec="seconds"), (now + timedelta(days=1)).isoformat(timespec="seconds"))
                          ).fetchall():
        start = datetime.fromisoformat(r["start_at"])
        if start - timedelta(minutes=r["remind_minutes"]) > now:
            continue
        m = _out(r)
        left = max(1, round((start - now).total_seconds() / 60))
        lines = [f"Còn {left} phút: {m['title']}", f"- Lúc {start:%H:%M}" + (f", {m['place']}" if m["place"] else "")]
        if m["attendees"]:
            lines.append("- Người dự: " + ", ".join(m["attendees"][:8]))
        if m["goal"]:
            lines.append("- Cần chốt: " + m["goal"])
        tasks.queue_message(conn, ceo, "\n".join(lines), "reminder", requested_by="trợ lý (hẹn giờ)", now=now,
                            expire_minutes=r["remind_minutes"], ignore_quiet=True, dedupe_key=f"meeting|{r['id']}|{r['start_at']}")
        conn.execute("UPDATE ceo_meetings SET reminded_at=? WHERE id=?", (now.isoformat(timespec="seconds"), r["id"]))
        sent += 1
    return sent
