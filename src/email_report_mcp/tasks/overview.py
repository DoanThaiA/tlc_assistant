"""Số liệu và cài đặt công việc cho trang web."""

from __future__ import annotations

from datetime import timedelta

from ..config import settings
from ..db import connect
from .people import ceo_conversation, commanders
from .policy import (
    _iso, _now, DEFAULT_POLICY, DEFAULT_TASK_RULES, policy, save_policy, save_task_rules, task_rules, TYPES,
)
from .routine import ROUTINE_INSTRUCTIONS, routine_ready


def admin_stats() -> dict:
    now = _now()
    niso = _iso(now)
    d = now.date().isoformat()
    with connect() as conn:
        one = lambda sql, *a: conn.execute(sql, a).fetchone()[0]  # noqa: E731
        return {
            "active": one("SELECT COUNT(*) FROM work_tasks WHERE status IN ('open','in_progress')"),
            "overdue": one("SELECT COUNT(*) FROM work_tasks WHERE status IN ('open','in_progress') AND due_at < ?",
                           niso),
            "due_today": one("SELECT COUNT(*) FROM work_tasks WHERE status IN ('open','in_progress') "
                             "AND substr(due_at,1,10)=?", d),
            "needs_confirm": one("SELECT COUNT(*) FROM work_tasks WHERE status IN ('open','in_progress') "
                                 "AND needs_confirm=1"),
            "done_7d": one("SELECT COUNT(*) FROM work_tasks WHERE status='done' AND done_at >= ?",
                           _iso(now - timedelta(days=7))),
            "outbox_pending": one("SELECT COUNT(*) FROM zalo_outbox WHERE status IN ('queued','sending')"),
            "outbox_failed": one("SELECT COUNT(*) FROM zalo_outbox WHERE status='failed'"),
            "by_type": {r[0]: r[1] for r in conn.execute(
                "SELECT type, COUNT(*) FROM work_tasks WHERE status IN ('open','in_progress') GROUP BY type")},
            "by_assignee": [{"assignee": r[0], "active": r[1], "overdue": r[2]} for r in conn.execute(
                "SELECT COALESCE(assignee,'(chưa rõ)'), COUNT(*), SUM(due_at < ?) FROM work_tasks "
                "WHERE status IN ('open','in_progress') GROUP BY 1 ORDER BY 2 DESC LIMIT 15", (niso,))],
        }


def admin_settings() -> dict:
    return {"policy": policy(), "default_policy": DEFAULT_POLICY, "rules": task_rules(),
            "default_rules": DEFAULT_TASK_RULES, "types": TYPES, "commanders": commanders(),
            "ceo_conversation": (ceo_conversation() or {}).get("name"),
            "routine_webhook": routine_ready(), "scheduler": settings.task_scheduler,
            "routine_instructions": ROUTINE_INSTRUCTIONS}


def admin_save_settings(data: dict) -> dict:
    if data.get("policy") is not None:
        if not isinstance(data["policy"], dict):
            raise ValueError("policy phải là object")
        save_policy(data["policy"])
    if data.get("rules") is not None:
        save_task_rules(str(data["rules"]))
    return admin_settings()
