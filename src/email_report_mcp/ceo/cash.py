"""Dòng tiền: số dư hiện có + các khoản thu chi dự kiến -> số dư từng ngày, ngày thấp nhất, và thử giả định."""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from typing import Any

from .. import clock, db
from ..db import connect
from . import customers
from .common import choice, delete as _delete, fetch, money, text, write

KINDS = {"in": "Thu", "out": "Chi"}
POSITION, SAFE = "cash_position", "cash_safe_level"     # khoá trong app_settings
_SELECT = "SELECT i.*, c.name AS customer FROM ceo_cash_items i LEFT JOIN ceo_customers c ON c.id=i.customer_id"


def _out(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["certain"] = bool(d["certain"])
    return d


def set_position(amount: Any, day: str | None = None, safe: Any = None) -> dict:
    if amount is not None:
        db.set_setting(POSITION, {"amount": money(amount, "số dư"), "day": db._check_date(day, "ngày số dư") or db.today()})
    if safe is not None:
        db.set_setting(SAFE, money(safe, "mức an toàn"))
    return position()


def position() -> dict:
    p = db.get_setting(POSITION) or {}
    return {"amount": p.get("amount"), "day": p.get("day"), "safe": db.get_setting(SAFE)}


def save(data: dict, item_id: int | None = None) -> dict:
    with connect() as conn:
        old = fetch(conn, "ceo_cash_items", item_id, "khoản thu chi") if item_id else None
        values: dict[str, Any] = {}
        if "label" in data or old is None:
            values["label"] = text(data.get("label"), "tên khoản", 200, required=True)
        if "day" in data or old is None:
            values["day"] = db._check_date(data.get("day"), "ngày")
            if not values["day"]:
                raise ValueError("Thiếu ngày dự kiến")
        if "kind" in data or old is None:
            values["kind"] = choice(data.get("kind"), "loại", KINDS)
        if "amount" in data or old is None:
            values["amount"] = money(data.get("amount"), "số tiền")
            if not values["amount"]:
                raise ValueError("Số tiền phải lớn hơn 0")
        if data.get("certain") is not None:
            values["certain"] = int(bool(data["certain"]))
        if data.get("status"):
            values["status"] = choice(data["status"], "trạng thái", ("planned", "done"))
        if data.get("source_report_id") and conn.execute("SELECT 1 FROM reports WHERE id=?", (int(data["source_report_id"]),)).fetchone():
            values["source_report_id"] = int(data["source_report_id"])
        if "customer" in data:
            found = customers.find(data["customer"]) if data["customer"] else None
            values["customer_id"] = found["id"] if found else None
        elif old is None and len(hit := customers.mentioned(values["label"])) == 1:
            values["customer_id"] = hit[0]["id"]
        merged = (dict(old) if old else {}) | values
        same = conn.execute("SELECT id FROM ceo_cash_items WHERE day=? AND kind=? AND label=? AND id<>?",
                            (merged["day"], merged["kind"], merged["label"], item_id or 0)).fetchone()
        if same and old is not None:
            raise db.Conflict("Đã có khoản cùng tên trong ngày này")
        cid = write(conn, "ceo_cash_items", values, same["id"] if same else item_id)
        return _out(conn.execute(_SELECT + " WHERE i.id=?", (cid,)).fetchone())


def remove(item_id: int) -> bool:
    return _delete("ceo_cash_items", item_id)


def items(status: str | None = "planned") -> list[dict]:
    with connect() as conn:
        return [_out(r) for r in conn.execute(_SELECT + (" WHERE i.status=?" if status else "") + " ORDER BY i.day, i.kind, i.id",
                                              (status,) if status else ())]


def _apply(rows: list[dict], changes: list[dict]) -> tuple[list[dict], list[str]]:
    """Giả định: {item_id, skip | day | amount} đổi khoản có sẵn; không có item_id thì là khoản thêm mới."""
    by_id, told = {r["id"]: dict(r) for r in rows}, []
    for c in changes:
        if c.get("item_id"):
            r = by_id.get(int(c["item_id"]))
            if r is None:
                raise ValueError(f"Không có khoản thu chi #{c['item_id']}")
            if c.get("skip"):
                del by_id[r["id"]]
                told.append(f"không có khoản {r['label']} {customers.vnd(r['amount'])}")
                continue
            if c.get("day"):
                r["day"] = db._check_date(c["day"], "ngày")
                told.append(f"{r['label']} chuyển sang {r['day'][8:]}/{r['day'][5:7]}")
            if c.get("amount") is not None:
                r["amount"] = money(c["amount"], "số tiền") or 0
                told.append(f"{r['label']} còn {customers.vnd(r['amount'])}")
        else:
            extra = {"id": None, "label": text(c.get("label"), "tên khoản", 200, True), "kind": choice(c.get("kind"), "loại", KINDS),
                     "amount": money(c.get("amount"), "số tiền") or 0, "day": db._check_date(c.get("day"), "ngày") or db.today(),
                     "certain": True}
            by_id[f"new{len(by_id)}"] = extra
            told.append(f"thêm khoản {KINDS[extra['kind']].lower()} {extra['label']} {customers.vnd(extra['amount'])}")
    return list(by_id.values()), told


def _run(opening: float, days: list[str], rows: list[dict]) -> dict:
    """Khoản đã quá ngày mà chưa đánh dấu xong thì tính vào hôm nay."""
    move: dict[str, float] = {}
    for r in rows:
        d = max(r["day"], days[0])
        move[d] = move.get(d, 0) + (r["amount"] if r["kind"] == "in" else -r["amount"])
    balance, cur = [], opening
    for d in days:
        cur += move.get(d, 0)
        balance.append(round(cur))
    low = min(range(len(days)), key=lambda i: balance[i])
    return {"balance": balance, "low": {"day": days[low], "amount": balance[low]}, "end": balance[-1]}


def forecast(days: int = 28, changes: list[dict] | None = None) -> dict:
    """base: mọi khoản như dự kiến; cautious: bỏ các khoản thu chưa chắc; what_if: khi có changes."""
    p = position()
    if p["amount"] is None:
        return {"ready": False, "reason": "Chưa có số dư tiền. Nhập số dư và các khoản thu chi dự kiến để xem dòng tiền."}
    days = max(7, min(int(days), 120))
    axis = [(clock.now().date() + timedelta(days=i)).isoformat() for i in range(days)]
    rows = [r for r in items() if r["day"] <= axis[-1]]
    safe = p["safe"] or 0
    below = lambda run: next((d for d, b in zip(axis, run["balance"]) if b < safe), None)  # noqa: E731
    base, cautious = _run(p["amount"], axis, rows), _run(p["amount"], axis, [r for r in rows if r["kind"] == "out" or r["certain"]])
    out = {"ready": True, "opening": p["amount"], "as_of": p["day"], "safe": safe, "days": axis,
           "base": base | {"below_from": below(base)}, "cautious": cautious | {"below_from": below(cautious)},
           "total_in": sum(r["amount"] for r in rows if r["kind"] == "in"),
           "uncertain_in": sum(r["amount"] for r in rows if r["kind"] == "in" and not r["certain"]),
           "total_out": sum(r["amount"] for r in rows if r["kind"] == "out"),
           "items": [r | {"late": r["day"] < axis[0]} for r in rows]}
    if changes:
        changed, told = _apply(rows, changes)
        run = _run(p["amount"], axis, [r for r in changed if r["day"] <= axis[-1]])
        out["what_if"] = run | {"below_from": below(run), "changes": told}
    return out
