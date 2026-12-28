"""Đọc dòng việc / tin chờ gửi từ CSDL và ghi lịch sử việc."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from .. import zalo
from .policy import _iso, _now, ACTIVE, due_label, TYPES


def _squash(text: str | None) -> str:
    return zalo._squash(text)


def _event(conn: sqlite3.Connection, tid: int, type_: str, detail: str | None = None, actor: str | None = None,
           at: str | None = None) -> None:
    conn.execute("INSERT INTO work_task_events(task_id, at, type, actor, detail) VALUES (?,?,?,?,?)",
                 (tid, at or _iso(_now()), type_, actor, (detail or None) and str(detail)[:2000]))


_TASK_SELECT = """SELECT t.*, c.name AS conversation, rc.name AS remind_conversation
                  FROM work_tasks t
                  LEFT JOIN zalo_conversations c ON c.id = t.conversation_id
                  LEFT JOIN zalo_conversations rc ON rc.id = t.remind_conversation_id"""


def _task_out(r: sqlite3.Row, now: datetime | None = None, brief: bool = False) -> dict:
    now = now or _now()
    d = dict(r)
    d["mentions"] = json.loads(d.get("mentions") or "[]")
    d["remind_plan"] = json.loads(d.get("remind_plan") or "[]")
    d["needs_confirm"] = bool(d["needs_confirm"])
    d["authorized"] = bool(d["authorized"])
    d["overdue"] = d["status"] in ACTIVE and bool(d["due_at"]) and d["due_at"] < _iso(now)
    d["due_label"] = due_label(d["due_at"], now) if d["due_at"] else (d.get("due_text") or "chưa có hạn")
    d["type_label"] = TYPES.get(d["type"], d["type"])
    if brief:
        keep = ("id", "type", "title", "assignee", "assigner", "conversation", "status", "priority", "due_at",
                "due_text", "due_label", "overdue", "needs_confirm", "next_remind_at", "remind_count")
        return {k: d.get(k) for k in keep}
    return d


def _get(conn: sqlite3.Connection, tid: int) -> sqlite3.Row | None:
    return conn.execute(_TASK_SELECT + " WHERE t.id=?", (tid,)).fetchone()


_OUTBOX_SELECT = """SELECT o.*, c.name AS conversation, c.kind AS conversation_kind
                    FROM zalo_outbox o JOIN zalo_conversations c ON c.id = o.conversation_id"""


def _outbox_out(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["mentions"] = json.loads(d.get("mentions") or "[]")
    d["task_ids"] = json.loads(d.get("task_ids") or "[]")
    return d
