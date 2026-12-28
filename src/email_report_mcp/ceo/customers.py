"""Khách hàng và đối tác: danh bạ do người dùng / trợ lý lập, phần còn lại gom tự động từ email, Zalo, việc, Hotline."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from .. import db, hotline, metrics, tasks
from ..db import connect, norm
from .common import SCHEMA, choice, days_from_today, delete as _delete, fetch, money, text, write  # noqa: F401

KINDS = {"npp": "Nhà phân phối", "du_an": "Khách dự án", "chuoi": "Chuỗi bán lẻ", "le": "Khách khác", "ncc": "Nhà cung cấp"}
LEVELS = {"red": "Cần xử lý", "amber": "Cần để ý", "green": "Ổn"}
QUIET_DAYS = 21       # khách im lặng lâu hơn số ngày này thì nêu ra
GRACE_DAYS = 7
_SCAN = 80            # số email / tin gần nhất đọc cho mỗi khách


def _aliases(name: str, value: Any) -> list[str]:
    items = value if isinstance(value, list) else str(value or "").split(",")
    out = [text(x, "tên gọi khác", 80) for x in items]
    return list(dict.fromkeys([name, *(x for x in out if x)]))[:12]


def _out(r: sqlite3.Row) -> dict:
    d = dict(r)
    d.pop("name_norm")
    d["aliases"] = json.loads(d["aliases"])
    d["kind_name"] = KINDS.get(d["kind"], d["kind"])
    return d


def save(data: dict, customer_id: int | None = None) -> dict:
    """Thêm hoặc sửa. Không có customer_id mà trùng tên thì sửa khách đã có; trường không gửi thì giữ nguyên."""
    with connect() as conn:
        old = fetch(conn, "ceo_customers", customer_id, "khách hàng") if customer_id else None
        name = text(data.get("name"), "tên khách hàng", 120, required=old is None) or old["name"]  # type: ignore[index]
        key = " ".join(norm(name).split())
        same = conn.execute("SELECT * FROM ceo_customers WHERE name_norm=?", (key,)).fetchone()
        if same is not None:
            if old is not None and same["id"] != old["id"]:
                raise db.Conflict(f"Đã có khách hàng tên {same['name']}")
            old = same
        values: dict[str, Any] = {"name": name, "name_norm": key}
        if "aliases" in data or old is None:
            values["aliases"] = json.dumps(_aliases(name, data.get("aliases")), ensure_ascii=False)
        if data.get("kind"):
            values["kind"] = choice(data["kind"], "loại khách", KINDS)
        for k, label, limit in (("region", "vùng", 80), ("owner", "người phụ trách", 120), ("contact", "người liên hệ", 200),
                                ("note", "ghi chú", 4000)):
            if k in data:
                values[k] = text(data[k], label, limit)
        for k, label in (("monthly_sales", "doanh số tháng"), ("debt_overdue", "nợ quá hạn"), ("credit_limit", "hạn mức nợ")):
            if k in data:
                values[k] = money(data[k], label)
        if "debt_days" in data:
            values["debt_days"] = max(0, int(data["debt_days"])) if data["debt_days"] not in (None, "") else None
        if {"monthly_sales", "debt_overdue", "debt_days", "credit_limit"} & set(data):
            values["finance_day"] = db._check_date(data.get("finance_day"), "ngày số liệu") or db.today()
        return _out(fetch(conn, "ceo_customers", write(conn, "ceo_customers", values, old["id"] if old else None), "khách hàng"))


def remove(customer_id: int) -> bool:
    return _delete("ceo_customers", customer_id)


def exists(name: Any) -> bool:
    with connect() as conn:
        return bool(conn.execute("SELECT 1 FROM ceo_customers WHERE name_norm=?", (" ".join(norm(str(name or "")).split()),)).fetchone())


def find(name: str | int) -> dict | None:
    """Theo mã, hoặc theo tên / tên gọi khác (không cần dấu, một phần tên cũng được nếu chỉ khớp một khách)."""
    with connect() as conn:
        rows = [_out(r) for r in conn.execute("SELECT * FROM ceo_customers ORDER BY id")]
    if isinstance(name, int) or str(name).strip().isdigit():
        return next((r for r in rows if r["id"] == int(name)), None)
    q = " ".join(norm(str(name)).split())
    keys = [(r, [" ".join(norm(a).split()) for a in r["aliases"]]) for r in rows]
    exact = [r for r, ks in keys if q in ks]
    part = [r for r, ks in keys if q and any(q in k or k in q for k in ks)]
    return exact[0] if exact else part[0] if len(part) == 1 else None


def mentioned(content: str) -> list[dict]:
    """Các khách được nhắc trong một đoạn chữ: đúng chữ hoa thường, để 'Thành Công' không lẫn với 'thành công'."""
    with connect() as conn:
        rows = [_out(r) for r in conn.execute("SELECT * FROM ceo_customers ORDER BY id")]
    return [r for r in rows if any(a in content for a in r["aliases"])]


# --- Gom từ các nguồn ---------------------------------------------------------------------------------------------------
def _match(aliases: list[str]) -> str:
    return " OR ".join('"' + " ".join(norm(a).replace('"', " ").split()) + '"' for a in aliases)


def _signals(conn: sqlite3.Connection, c: dict) -> tuple[list[dict], list[dict]]:
    """Email và tin Zalo có nhắc tới khách, mới nhất trước."""
    hit = lambda *parts: any(a in " ".join(p or "" for p in parts) for a in c["aliases"])  # noqa: E731
    q = _match(c["aliases"])
    mails = [dict(r) for r in conn.execute(
        "SELECT r.id, r.sent_at, r.subject, r.summary, r.category, r.important, r.body_text, "
        "COALESCE(e.name, r.sender_name, r.sender_email) AS employee_name FROM reports r LEFT JOIN employees e ON "
        "e.email=r.sender_email WHERE r.status='kept' AND r.id IN (SELECT rowid FROM reports_fts WHERE reports_fts MATCH ?) "
        "ORDER BY r.sent_at DESC LIMIT ?", (q, _SCAN)) if hit(r["subject"], r["summary"], r["body_text"])]
    msgs = [dict(r) for r in conn.execute(
        "SELECT m.id, m.sent_at, m.sender, m.text, m.summary, m.important, z.name AS conversation FROM zalo_messages m "
        "JOIN zalo_conversations z ON z.id=m.conversation_id WHERE m.id IN (SELECT rowid FROM zalo_messages_fts WHERE "
        "zalo_messages_fts MATCH ?) ORDER BY m.sent_at DESC LIMIT ?", (q, _SCAN)) if hit(r["text"], r["summary"])]
    for m in mails:
        m.pop("body_text")
    return mails, msgs


def _health(c: dict, work: list[dict], cases: list[dict], last: str | None) -> tuple[str, list[str]]:
    """Mức cần quan tâm và lý do nói bằng con số."""
    red, amber = [], []
    owed, days = c["debt_overdue"] or 0, c["debt_days"] or 0
    if owed:
        line = f"nợ quá hạn {vnd(owed)}" + (f", {days} ngày" if days else "")
        if days > 60 or (c["credit_limit"] and owed > c["credit_limit"]):
            red.append(line)
        elif not days or days > GRACE_DAYS:                  # trễ dưới một tuần: chỉ hiện ở cột nợ, chưa phải lo
            amber.append(line)
    if c["credit_limit"] and owed > c["credit_limit"]:
        red.append(f"vượt hạn mức {vnd(owed - c['credit_limit'])}")
    waiting = [t for t in work if t["type"] == "sep_can_lam"]
    if any(t["overdue"] for t in waiting):
        (amber if c["kind"] == "ncc" else red).append("có việc chờ CEO quyết đã quá hạn")
    elif waiting:
        amber.append(f"{len(waiting)} việc chờ CEO quyết")
    late = [t for t in work if t["overdue"] and t["type"] != "sep_can_lam"]
    if late:
        amber.append(f"{len(late)} việc trễ hạn")
    if cases:
        amber.append(f"{len(cases)} ca Hotline chưa đóng")
    quiet = -(days_from_today(last) or 0) if last else None
    if c["kind"] != "ncc" and quiet is None:
        amber.append("chưa thấy trao đổi nào")
    elif c["kind"] != "ncc" and quiet is not None and quiet > QUIET_DAYS:
        amber.append(f"{quiet} ngày không có trao đổi")
    return ("red" if red else "amber" if amber else "green"), red + amber


def sentence(parts: list[str]) -> str:
    """Ghép lý do thành câu; chỉ viết hoa chữ đầu, giữ nguyên CEO, Hotline."""
    s = "; ".join(parts)
    return s[:1].upper() + s[1:] + "." if s else ""


def vnd(v: float) -> str:
    if v >= 1e9:
        return f"{v / 1e9:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " tỷ"
    return f"{v / 1e6:,.0f} triệu".replace(",", ".") if v >= 1e6 else f"{v:,.0f}".replace(",", ".")


def _load(conn: sqlite3.Connection, c: dict, active: list[dict], cases: list[dict], sales: float | None) -> dict:
    mails, msgs = _signals(conn, c)
    has = lambda *parts: any(a in " ".join(p or "" for p in parts) for a in c["aliases"])  # noqa: E731
    work = [t for t in active if has(t["title"], t.get("detail"))]
    mine = [x for x in cases if has(x["issue"], x["product"])]
    met = conn.execute("SELECT MAX(start_at) FROM ceo_meetings WHERE customer_id=? AND status='done'", (c["id"],)).fetchone()[0]
    last = max((x for x in [mails[0]["sent_at"] if mails else None, msgs[0]["sent_at"] if msgs else None, met] if x), default=None)
    level, reasons = _health(c, work, mine, last)
    share = round(c["monthly_sales"] / sales * 100, 1) if c["monthly_sales"] and sales and c["kind"] != "ncc" else None
    return c | {"level": level, "level_name": LEVELS[level], "reasons": reasons, "last_contact": last, "last_met": met,
                "sales_share_pct": share, "_mails": mails, "_msgs": msgs, "_tasks": work, "_cases": mine}


def _company_sales() -> float | None:
    """Doanh thu cả công ty quy về một tháng 30 ngày, để tính tỷ trọng từng khách."""
    m = next((x for x in metrics.summary()["metrics"] if x["code"] == "doanh_thu"), None)
    return m["value"] / metrics.PERIOD * 30 if m else None


def _context() -> tuple[list[dict], list[dict], float | None]:
    return (tasks.list_tasks(limit=500, brief=False)["tasks"], hotline.list_cases("open", limit=500)["items"], _company_sales())


def _recent(r: dict) -> str | None:
    """Tin mới nhất nói riêng về khách; báo cáo ngày chỉ nhắc tên thì không tính."""
    rows = [m for m in r["_mails"] if m["category"] not in ("bao_cao_ngay", "bao_cao_tuan")] + r["_msgs"]
    own = [m for m in rows if any(a in f"{m.get('subject') or ''} {m['summary'] or ''}" for a in r["aliases"])]
    top = max(own or rows, key=lambda x: x["sent_at"], default=None)
    return (top["summary"] or top.get("subject")) if top else None


def listing(kind: str | None = None, level: str | None = None, q: str | None = None, quiet_days: int | None = None) -> dict:
    """Danh sách kèm mức cần quan tâm, nặng nhất trước. quiet_days: chỉ khách không có trao đổi quá số ngày này."""
    active, cases, sales = _context()
    with connect() as conn:
        rows = [_load(conn, _out(r), active, cases, sales) for r in conn.execute("SELECT * FROM ceo_customers ORDER BY id")]
    counts = {k: sum(1 for r in rows if r["level"] == k) for k in LEVELS}
    if kind:
        rows = [r for r in rows if r["kind"] == choice(kind, "loại khách", KINDS)]
    if level:
        rows = [r for r in rows if r["level"] == choice(level, "mức", LEVELS)]
    if q:
        rows = [r for r in rows if norm(q) in norm(" ".join([*r["aliases"], r["region"] or "", r["owner"] or ""]))]
    if quiet_days:
        rows = [r for r in rows if r["kind"] != "ncc" and (not r["last_contact"] or -(days_from_today(r["last_contact"]) or 0) > quiet_days)]
    order = list(LEVELS)
    rows.sort(key=lambda r: (order.index(r["level"]), -(r["debt_overdue"] or 0), -(r["monthly_sales"] or 0)))
    slim = [{k: v for k, v in r.items() if not k.startswith("_")} | {
        "open_tasks": len(r["_tasks"]), "open_cases": len(r["_cases"]), "recent": _recent(r)} for r in rows]
    return {"total": len(slim), "counts": counts, "kinds": KINDS, "customers": slim}


def profile(name: str | int, recent: int = 8) -> dict:
    """Mọi thứ về một khách: tiền, diễn biến mới nhất, việc đang mở, ca lỗi, quyết định cũ, cuộc họp."""
    c = find(name)
    if c is None:
        with connect() as conn:
            names = [r[0] for r in conn.execute("SELECT name FROM ceo_customers ORDER BY name")]
        raise ValueError(f"Chưa có khách hàng {name!r}. Đang có: {', '.join(names) or 'chưa ai'}")
    active, cases, sales = _context()
    with connect() as conn:
        r = _load(conn, c, active, cases, sales)
        decisions = [dict(x) for x in conn.execute(
            "SELECT id, kind, title, detail, decided_at, rating, outcome FROM ceo_journal WHERE customer_id=? "
            "ORDER BY decided_at DESC, id DESC LIMIT 6", (c["id"],))]
        meetings = [dict(x) for x in conn.execute(
            "SELECT id, title, start_at, goal, note, status FROM ceo_meetings WHERE customer_id=? AND status<>'cancelled' "
            "ORDER BY start_at DESC LIMIT 5", (c["id"],))]
        money_in = [dict(x) for x in conn.execute(
            "SELECT day, kind, label, amount, certain FROM ceo_cash_items WHERE customer_id=? AND status='planned' ORDER BY day",
            (c["id"],))]
        orders = [dict(x) for x in conn.execute(
            "SELECT ref, day, amount, status, items FROM crm_orders WHERE customer_id=? ORDER BY day DESC, ref DESC LIMIT 5", (c["id"],))]
        deals = [dict(x) for x in conn.execute(
            "SELECT name, stage, amount, close_day FROM crm_deals WHERE customer_id=? AND stage NOT IN ('won', 'lost') ORDER BY close_day", (c["id"],))]
    main = [m for m in r.pop("_mails") if m["category"] != "bao_cao_ngay" or m["important"]]
    keep = ("id", "type", "title", "assignee", "due_at", "due_label", "overdue", "priority", "status")
    work = sorted(r.pop("_tasks"), key=lambda t: (t["due_at"] or "9"))
    return r | {"emails": main[:recent], "zalo": r.pop("_msgs")[:recent], "tasks": [{k: t.get(k) for k in keep} for t in work],
                "cases": r.pop("_cases")[:10], "decisions": decisions, "meetings": meetings, "cash": money_in, "orders": orders, "deals": deals}
