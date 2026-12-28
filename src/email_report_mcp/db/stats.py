"""Thống kê: nộp báo cáo, đếm theo chiều, nhật ký nhập, tổng quan."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from ..config import settings
from .core import _check_date, _now, categories, connect, today
from .employees import known_employee_emails, list_employees
from .rows import _JOIN, _REPORT_COLS
from .schema import STATUSES
from .search import _filters, _where
from .text import tags_list


_GROUPS = {
    "day": "r.report_date",
    "week": "strftime('%Y-W%W', r.report_date)",
    "month": "substr(r.report_date, 1, 7)",
    "weekday": "strftime('%w', r.report_date)",
    "sender": "r.sender_email",
    "domain": "substr(r.sender_email, instr(r.sender_email, '@') + 1)",
    "department": "COALESCE(e.department, '(ngoài danh sách)')",
    "category": "COALESCE(r.category, '(chưa phân loại)')",
    "source": "COALESCE(r.source, '(không rõ)')",
    "status": "r.status",
}


def aggregate(group_by: str, **filters: Any) -> dict:
    """Đếm email theo một chiều (ngày/tuần/tháng/người gửi/tên miền/phòng ban/phân loại/tag/nguồn/trạng thái)."""
    if group_by not in (*_GROUPS, "tag"):
        raise ValueError(f"group_by phải là một trong: {', '.join([*_GROUPS, 'tag'])}")
    limit = max(1, min(int(filters.pop("limit", 100) or 100), 500))
    where: list[str] = []
    params: list[Any] = []
    _filters(where, params, **filters)
    w = _where(where)
    with connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) {_JOIN}{w}", params).fetchone()[0]
        if group_by == "tag":
            counts: dict[str, int] = {}
            for (tags,) in conn.execute(f"SELECT r.tags {_JOIN}{w}", params):
                for t in tags_list(tags):
                    counts[t] = counts.get(t, 0) + 1
            rows = [{"key": k, "count": v} for k, v in sorted(counts.items(), key=lambda kv: -kv[1])[:limit]]
        else:
            expr = _GROUPS[group_by]
            label = ", MAX(COALESCE(e.name, r.sender_name)) AS name" if group_by == "sender" else ""
            order = "key" if group_by in ("day", "week", "month", "weekday") else "count DESC"
            rows = [dict(r) for r in conn.execute(
                f"SELECT {expr} AS key, COUNT(*) AS count, COUNT(DISTINCT r.sender_email) AS senders, "
                f"MIN(r.report_date) AS first_date, MAX(r.report_date) AS last_date{label} "
                f"{_JOIN}{w} GROUP BY key ORDER BY {order} LIMIT ?", [*params, limit])]
            if group_by == "weekday":
                names = ["Chủ nhật", "Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7"]
                for r in rows:
                    r["key"] = names[int(r["key"])]
    return {"group_by": group_by, "total": total, "groups": rows}


_DAILY = "r.status='kept' AND (r.category IS NULL OR r.category='bao_cao_ngay')"


def _work_days_between(df: date, dt: date) -> list[str]:
    days = []
    d = df
    while d <= dt:
        if settings.is_work_day(d):
            days.append(d.isoformat())
        d += timedelta(days=1)
    return days


def submission_status(day: str) -> dict:
    day = _check_date(day, "date") or today()
    employees = list_employees()
    with connect() as conn:
        rows = conn.execute(
            f"SELECT {_REPORT_COLS} {_JOIN} WHERE r.report_date = ? AND {_DAILY} ORDER BY r.sent_at", (day,)
        ).fetchall()
    by_sender: dict[str, list[dict]] = {}
    for r in rows:
        by_sender.setdefault(r["sender_email"], []).append(dict(r))
    known = known_employee_emails()  # gồm cả người đã ngừng theo dõi
    submitted = [
        {**e, "report_ids": [x["id"] for x in by_sender[e["email"]]],
         "first_sent_at": by_sender[e["email"]][0]["sent_at"]}
        for e in employees if e["email"] in by_sender
    ]
    missing = [e for e in employees if e["email"] not in by_sender]
    unknown = [
        {"email": s, "name": v[0]["employee_name"], "report_ids": [x["id"] for x in v]}
        for s, v in by_sender.items() if s not in known
    ]
    return {
        "date": day,
        "is_work_day": settings.is_work_day(date.fromisoformat(day)),
        "total_reports": len(rows),
        "employees_active": len(employees),
        "submitted_count": len(submitted),
        "missing_count": len(missing),
        "submitted": submitted,
        "missing": missing,
        "senders_not_in_employee_list": unknown,
        "note": None if employees else "Chưa khai báo danh sách nhân viên (dùng upsert_employee) nên không xác định được ai chưa nộp.",
    }


def stats(date_from: str, date_to: str) -> dict:
    df = date.fromisoformat(_check_date(date_from, "date_from"))  # type: ignore[arg-type]
    dt = date.fromisoformat(_check_date(date_to, "date_to"))  # type: ignore[arg-type]
    if dt < df:
        raise ValueError("date_to phải >= date_from")
    work_days = _work_days_between(df, dt)
    rng = (df.isoformat(), dt.isoformat())
    with connect() as conn:
        per_emp = conn.execute(
            f"""SELECT r.sender_email, COALESCE(e.name, MAX(r.sender_name)) AS employee_name, e.department,
                       COUNT(*) AS reports, COUNT(DISTINCT r.report_date) AS days_reported,
                       MIN(r.report_date) AS first_date, MAX(r.report_date) AS last_date
                {_JOIN} WHERE r.report_date BETWEEN ? AND ? AND {_DAILY}
                GROUP BY r.sender_email ORDER BY reports DESC""", rng).fetchall()
        per_day = conn.execute(
            """SELECT report_date, COUNT(*) AS reports, COUNT(DISTINCT sender_email) AS senders
               FROM reports WHERE report_date BETWEEN ? AND ? AND status='kept'
               GROUP BY report_date ORDER BY report_date""", rng).fetchall()
        days_by_emp: dict[str, set[str]] = {}
        for r in conn.execute(
            f"SELECT DISTINCT r.sender_email, r.report_date FROM reports r WHERE r.report_date BETWEEN ? AND ? "
            f"AND {_DAILY}", rng):
            days_by_emp.setdefault(r[0], set()).add(r[1])

    compliance = []
    for e in list_employees():
        got = days_by_emp.get(e["email"], set())
        missing = [d for d in work_days if d not in got]
        compliance.append({
            "email": e["email"], "name": e["name"], "department": e["department"],
            "work_days": len(work_days), "days_reported": len([d for d in work_days if d in got]),
            "missing_days": missing,
        })
    return {
        "date_from": df.isoformat(),
        "date_to": dt.isoformat(),
        "work_days_in_range": len(work_days),
        "per_employee": [dict(r) for r in per_emp],
        "per_day": [dict(r) for r in per_day],
        "compliance": compliance,
    }


def log_import(source: str | None, received: int, inserted: int, duplicate: int, failed: int) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO import_log(at, source, received, inserted, duplicate, failed) VALUES (?,?,?,?,?,?)",
            (_now(), source, received, inserted, duplicate, failed),
        )


def checkpoint() -> dict:
    with connect() as conn:
        latest = conn.execute(
            "SELECT MAX(sent_at) AS latest_sent_at, MAX(report_date) AS latest_report_date, "
            "COUNT(*) AS total_reports, COALESCE(SUM(status='pending'), 0) AS pending FROM reports"
        ).fetchone()
        imports = [dict(r) for r in conn.execute("SELECT * FROM import_log ORDER BY id DESC LIMIT 5")]
    return {**dict(latest), "recent_imports": imports}


def list_imports(limit: int = 50, offset: int = 0) -> dict:
    limit = max(1, min(limit, 200))
    with connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM import_log").fetchone()[0]
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM import_log ORDER BY id DESC LIMIT ? OFFSET ?", (limit, max(0, offset)))]
    return {"total": total, "items": rows}


def sources() -> list[str]:
    with connect() as conn:
        return [r[0] for r in conn.execute(
            "SELECT DISTINCT source FROM reports WHERE source IS NOT NULL ORDER BY source")]


def overview() -> dict:
    with connect() as conn:
        r = conn.execute(
            "SELECT COUNT(*) AS total_reports, MIN(report_date) AS first_date, MAX(report_date) AS last_date, "
            "COUNT(DISTINCT sender_email) AS senders, COALESCE(SUM(important),0) AS important "
            "FROM reports WHERE status='kept'"
        ).fetchone()
        by_status = {s: 0 for s in STATUSES}
        by_status.update({row[0]: row[1] for row in conn.execute(
            "SELECT status, COUNT(*) FROM reports GROUP BY status")})
        cats = {row[0]: row[1] for row in conn.execute(
            "SELECT COALESCE(category,'(chưa phân loại)'), COUNT(*) FROM reports WHERE status='kept' GROUP BY 1")}
        top = [dict(x) for x in conn.execute(
            f"SELECT r.sender_email, MAX(COALESCE(e.name, r.sender_name)) AS name, COUNT(*) AS count {_JOIN} "
            "WHERE r.status='kept' GROUP BY r.sender_email ORDER BY count DESC LIMIT 10")]
        emp = conn.execute("SELECT COUNT(*) FROM employees WHERE active=1").fetchone()[0]
    names = {c["code"]: c["name"] for c in categories()}
    return {
        **dict(r),
        "active_employees": emp,
        "by_status": by_status,
        "pending": by_status["pending"],
        "categories": [{"code": k, "name": names.get(k, k), "count": v}
                       for k, v in sorted(cats.items(), key=lambda kv: -kv[1])],
        "top_senders": top,
    }
