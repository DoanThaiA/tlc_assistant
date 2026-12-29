"""Số liệu và cài đặt công việc cho trang web."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from ..config import settings
from ..db import connect
from .people import ceo_conversation, commanders
from .policy import (
    _iso, _now, DEFAULT_POLICY, DEFAULT_TASK_RULES, policy, save_policy, save_task_rules, task_rules, TYPES,
)
from .routine import ROUTINE_INSTRUCTIONS, routine_ready
from .store import scope_where, SCOPES


def admin_stats(scope: str | None = None) -> dict:
    """Số việc trên đầu trang. scope: chỉ đếm một nhóm việc (store.SCOPES); by_scope luôn đủ các nhóm."""
    now = _now()
    niso = _iso(now)
    with connect() as conn:
        def count(where: str, *args: Any, within: str | None = scope) -> int:
            sql, more = scope_where(within, conn) if within else ("1", [])
            return conn.execute(f"SELECT COUNT(*) FROM work_tasks t WHERE {where} AND {sql}", [*args, *more]).fetchone()[0]

        outbox = lambda states: conn.execute(f"SELECT COUNT(*) FROM zalo_outbox WHERE status IN ({states})").fetchone()[0]  # noqa: E731
        active = "t.status IN ('open','in_progress')"
        return {
            "active": count(active),
            "overdue": count(active + " AND t.due_at < ?", niso),
            "due_today": count(active + " AND substr(t.due_at,1,10)=?", now.date().isoformat()),
            "needs_confirm": count(active + " AND t.needs_confirm=1"),
            "done_7d": count("t.status='done' AND t.done_at >= ?", _iso(now - timedelta(days=7))),
            "outbox_pending": outbox("'queued','sending'"),
            "outbox_failed": outbox("'failed'"),
            "by_scope": {k: count(active, within=k) for k in SCOPES} | {"all": count(active, within=None)},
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
