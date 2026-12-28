"""Sổ CEO: quyết định (vì sao, kỳ vọng gì, ngày nhìn lại, kết quả thật), ghi chú, và điều trợ lý phải luôn nhớ."""

from __future__ import annotations

import sqlite3
from typing import Any

from .. import db
from ..db import connect, norm
from . import customers
from .common import choice, days_from_today, delete as _delete, fetch, in_days, text, write

KINDS = {"decision": "Quyết định", "note": "Ghi chú", "remember": "Trợ lý ghi nhớ"}
RATINGS = {"good": "Đúng như kỳ vọng", "mixed": "Đạt một phần", "bad": "Không như kỳ vọng"}
REVIEW_DAYS = 14          # quyết định không hẹn ngày nhìn lại thì mặc định sau 2 tuần
MAX_MEMORY = 40           # số điều ghi nhớ đưa vào chỉ dẫn của trợ lý
_SELECT = "SELECT j.*, c.name AS customer FROM ceo_journal j LEFT JOIN ceo_customers c ON c.id=j.customer_id"


def _out(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["kind_name"] = KINDS[d["kind"]]
    d["rating_name"] = RATINGS.get(d["rating"] or "")
    left = days_from_today(d["review_at"])
    d["due_review"] = d["kind"] == "decision" and not d["rating"] and left is not None and left <= 0
    return d


def save(data: dict, actor: str = "", entry_id: int | None = None) -> dict:
    with connect() as conn:
        old = fetch(conn, "ceo_journal", entry_id, "mục trong sổ") if entry_id else None
        values: dict[str, Any] = {}
        if old is None:
            values |= {"kind": choice(data.get("kind") or "note", "loại", KINDS), "actor": actor, "decided_at": db.today()}
        if "title" in data or old is None:
            values["title"] = text(data.get("title"), "nội dung", 500, required=True)
        for k, label in (("detail", "lý do"), ("expected", "kỳ vọng"), ("outcome", "kết quả")):
            if k in data:
                values[k] = text(data[k], label, 5000)
        if data.get("decided_at"):
            values["decided_at"] = db._check_date(data["decided_at"], "ngày")
        if "review_at" in data:
            values["review_at"] = db._check_date(data["review_at"], "ngày nhìn lại")
        elif old is None and values["kind"] == "decision":
            values["review_at"] = in_days(REVIEW_DAYS)
        if "rating" in data:
            values["rating"] = choice(data["rating"], "đánh giá", RATINGS) if data["rating"] else None
        for k, table in (("source_task_id", "work_tasks"), ("source_report_id", "reports")):
            if data.get(k) and conn.execute(f"SELECT 1 FROM {table} WHERE id=?", (int(data[k]),)).fetchone():
                values[k] = int(data[k])
        if "customer" in data or "customer_id" in data:
            who = data.get("customer_id") or data.get("customer")
            found = customers.find(who) if who else None
            values["customer_id"] = found["id"] if found else None
        elif old is None and len(hit := customers.mentioned(f"{values['title']} {values.get('detail') or ''}")) == 1:
            values["customer_id"] = hit[0]["id"]
        jid = write(conn, "ceo_journal", values, entry_id)
        return _out(conn.execute(_SELECT + " WHERE j.id=?", (jid,)).fetchone())


def get(entry_id: int) -> dict | None:
    with connect() as conn:
        r = conn.execute(_SELECT + " WHERE j.id=?", (entry_id,)).fetchone()
        return _out(r) if r else None


def remove(entry_id: int) -> bool:
    return _delete("ceo_journal", entry_id)


def listing(kind: str | None = None, q: str | None = None, date_from: str | None = None, date_to: str | None = None,
            due_review: bool = False, limit: int = 200) -> dict:
    where, params = ["1=1"], []
    if kind:
        where.append("j.kind=?")
        params.append(choice(kind, "loại", KINDS))
    for value, name, op in ((date_from, "date_from", ">="), (date_to, "date_to", "<=")):
        if (d := db._check_date(value, name)):
            where.append(f"j.decided_at {op} ?")
            params.append(d)
    if due_review:
        where.append("j.kind='decision' AND j.rating IS NULL AND j.review_at <= ?")
        params.append(db.today())
    with connect() as conn:
        rows = [_out(r) for r in conn.execute(_SELECT + f" WHERE {' AND '.join(where)} ORDER BY j.decided_at DESC, j.id DESC", params)]
        counts = dict(conn.execute("SELECT kind, COUNT(*) FROM ceo_journal GROUP BY kind").fetchall())
        due = conn.execute("SELECT COUNT(*) FROM ceo_journal WHERE kind='decision' AND rating IS NULL AND review_at <= ?",
                           (db.today(),)).fetchone()[0]
    if q:
        words = norm(q).split()
        rows = [r for r in rows if all(w in norm(f"{r['title']} {r['detail'] or ''} {r['outcome'] or ''} {r['customer'] or ''}") for w in words)]
    return {"total": len(rows), "counts": counts, "due_review": due, "items": rows[:max(1, min(limit, 500))]}


def from_task(task: dict, note: str | None, actor: str) -> dict | None:
    """CEO vừa quyết một việc chờ duyệt -> tự ghi vào sổ, khỏi phải nhớ ghi. Mỗi việc một lần."""
    with connect() as conn:
        if conn.execute("SELECT 1 FROM ceo_journal WHERE source_task_id=?", (task["id"],)).fetchone():
            return None
    detail = "\n".join(x for x in (note, task.get("detail"), f"Người đề xuất: {task['assigner']}" if task.get("assigner") else None) if x)
    declined = "không đồng ý" in (note or "").lower()
    return save({"kind": "decision", "title": ("Không duyệt: " if declined else "") + task["title"], "detail": detail, "source_task_id": task["id"],
                 "source_report_id": task.get("source_report_id")}, actor)


def memory() -> list[str]:
    """Những điều CEO dặn, đưa vào chỉ dẫn hệ thống của mọi hội thoại mới."""
    with connect() as conn:
        return [r["title"] + (f" ({r['detail']})" if r["detail"] else "") for r in conn.execute(
            "SELECT title, detail FROM ceo_journal WHERE kind='remember' ORDER BY id DESC LIMIT ?", (MAX_MEMORY,))][::-1]
