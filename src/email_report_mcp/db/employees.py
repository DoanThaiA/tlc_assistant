"""Danh sách nhân viên."""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from .core import Conflict, connect
from .text import nfc, norm


def upsert_employee(email: str, name: str, department: str | None = None, active: bool = True) -> dict:
    email = email.strip().lower()
    with connect() as conn:
        conn.execute(
            """INSERT INTO employees(email, name, department, active) VALUES (?,?,?,?)
               ON CONFLICT(email) DO UPDATE SET name=excluded.name,
                   department=COALESCE(excluded.department, employees.department),
                   active=excluded.active""",
            (email, nfc(name).strip(), department, 1 if active else 0),
        )
        row = conn.execute("SELECT * FROM employees WHERE email=?", (email,)).fetchone()
    return dict(row)


def list_employees(include_inactive: bool = False) -> list[dict]:
    sql = "SELECT id, email, name, department, zalo_name, active FROM employees"
    if not include_inactive:
        sql += " WHERE active=1"
    sql += " ORDER BY department, name"
    with connect() as conn:
        return [dict(r) for r in conn.execute(sql)]


def known_employee_emails() -> set[str]:
    with connect() as conn:
        return {r[0] for r in conn.execute("SELECT email FROM employees")}


_EMAIL_OK = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")


def _clean_employee(data: dict[str, Any]) -> dict[str, Any]:
    email = (data.get("email") or "").strip().lower()
    if not _EMAIL_OK.match(email):
        raise ValueError(f"Email không hợp lệ: {email!r}")
    name = nfc(data.get("name")).strip()
    if not name:
        raise ValueError("Họ tên không được để trống")
    dept = nfc(data.get("department")).strip() or None
    zname = nfc(data.get("zalo_name")).strip() or None
    if zname and len(zname) > 120:
        raise ValueError("Tên Zalo quá dài")
    return {"email": email, "name": name, "department": dept, "zalo_name": zname,
            "active": 1 if data.get("active", True) else 0}


def admin_list_employees(q: str | None = None, include_inactive: bool = True) -> list[dict]:
    where, params = [], []
    if not include_inactive:
        where.append("e.active = 1")
    if q and q.strip():
        where.append("(e.email LIKE ? OR norm(e.name) LIKE ? OR norm(COALESCE(e.department,'')) LIKE ? "
                     "OR norm(COALESCE(e.zalo_name,'')) LIKE ?)")
        params += [f"%{q.strip().lower()}%", f"%{norm(q.strip())}%", f"%{norm(q.strip())}%", f"%{norm(q.strip())}%"]
    w = (" WHERE " + " AND ".join(where)) if where else ""
    sql = f"""SELECT e.id, e.email, e.name, e.department, e.zalo_name, e.active, e.created_at,
                     (SELECT COUNT(*) FROM reports r WHERE r.sender_email = e.email AND r.status='kept') AS report_count,
                     (SELECT MAX(report_date) FROM reports r WHERE r.sender_email = e.email AND r.status='kept')
                        AS last_report_date
              FROM employees e{w} ORDER BY e.active DESC, e.department, e.name"""
    with connect() as conn:
        return [dict(r) for r in conn.execute(sql, params)]


def get_employee(emp_id: int) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM employees WHERE id=?", (emp_id,)).fetchone()
    return dict(row) if row else None


def create_employee(data: dict[str, Any]) -> dict:
    e = _clean_employee(data)
    with connect() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO employees(email, name, department, zalo_name, active) VALUES (?,?,?,?,?)",
                (e["email"], e["name"], e["department"], e["zalo_name"], e["active"]),
            )
        except sqlite3.IntegrityError as ex:
            raise Conflict(f"Email {e['email']} đã có trong danh sách") from ex
        new_id = cur.lastrowid
    return get_employee(new_id)  # type: ignore[return-value]


def update_employee(emp_id: int, data: dict[str, Any]) -> dict | None:
    cur_emp = get_employee(emp_id)
    if not cur_emp:
        return None
    e = _clean_employee({**cur_emp, **data})
    with connect() as conn:
        try:
            conn.execute(
                "UPDATE employees SET email=?, name=?, department=?, zalo_name=?, active=? WHERE id=?",
                (e["email"], e["name"], e["department"], e["zalo_name"], e["active"], emp_id),
            )
        except sqlite3.IntegrityError as ex:
            raise Conflict(f"Email {e['email']} đã thuộc nhân viên khác") from ex
    return get_employee(emp_id)


def delete_employee(emp_id: int) -> bool:
    """Chỉ xoá khỏi danh sách nhân viên; email đã lưu vẫn giữ nguyên."""
    with connect() as conn:
        return conn.execute("DELETE FROM employees WHERE id=?", (emp_id,)).rowcount > 0
