"""So số nhân viên viết trong báo cáo với CRM, kế toán. Số chưa có phần mềm nào giữ (sản lượng, tỷ lệ lỗi) thì chờ duyệt rồi mới ghi."""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from typing import Any

from .. import clock, db, metrics
from ..ceo.customers import vnd
from ..db import connect
from . import connectors

DAYS = 28
SHORT = {"crm": "CRM", "accounting": "kế toán"}
# Mỗi ô (chỉ số, vùng, ngày) chỉ xét thư gửi sau cùng: thư đính chính thay thư trước
_LATEST = """SELECT f.*, r.sender_name, r.sender_email, r.subject, r.sent_at, m.value AS stored, m.source AS stored_source
FROM report_figures f JOIN reports r ON r.id=f.report_id AND r.status='kept'
LEFT JOIN business_metrics m ON m.code=f.code AND m.dim=f.dim AND m.day=f.day
WHERE f.day >= ? AND NOT EXISTS (SELECT 1 FROM report_figures g JOIN reports q ON q.id=g.report_id AND q.status='kept'
    WHERE g.code=f.code AND g.dim=f.dim AND g.day=f.day AND (q.sent_at > r.sent_at OR (q.sent_at = r.sent_at AND g.id > f.id)))
ORDER BY f.day DESC, f.code, f.dim"""


def show(code: str, value: float) -> str:
    unit = metrics.METRICS[code]["unit"]
    if unit == "đồng":
        return vnd(value)
    if unit == "%":
        return f"{value:.2f}".replace(".", ",") + "%"
    return f"{value:,.0f}".replace(",", ".") + f" {unit}"


def _same(f: sqlite3.Row) -> bool:
    """588 triệu trong thư và 588.400.000 trong CRM là một: chỉ lệch khi quá phần làm tròn của người viết."""
    slack = f["step"] / 2 if f["code"] in ("doanh_thu", "thu_tien") else 0
    return abs(f["value"] - f["stored"]) <= slack + 1e-6


def _reason(conn: sqlite3.Connection, f: sqlite3.Row) -> str | None:
    """Tìm chứng từ giải thích đúng phần lệch. Không thấy thì nói không thấy."""
    gap = f["value"] - f["stored"]
    dm = lambda d: f"{d[8:]}/{d[5:7]}"  # noqa: E731
    if f["code"] in ("doanh_thu", "don_hang") and gap > 0:
        rows = conn.execute("SELECT ref, customer, amount FROM crm_orders WHERE day=? AND region=? AND status='cancelled'", (f["day"], f["dim"])).fetchall()
        hit = [r for r in rows if abs(r["amount"] - gap) <= f["step"]] if f["code"] == "doanh_thu" else rows if len(rows) == round(gap) else []
        if hit:
            return "Báo cáo còn tính đơn đã huỷ: " + ", ".join(f"{r['ref']} của {r['customer']} ({vnd(r['amount'])})" for r in hit[:3])
    if f["code"] == "thu_tien" and gap > 0:
        for r in conn.execute("SELECT ref, customer, amount, day FROM acc_receipts WHERE day > ? AND day <= date(?, '+5 day') ORDER BY day", (f["day"], f["day"])):
            if abs(r["amount"] - gap) <= f["step"]:
                return f"Có thể do {r['ref']} của {r['customer']} ({vnd(r['amount'])}), kế toán vào sổ ngày {dm(r['day'])}"
    return None


def _row(f: sqlite3.Row) -> dict[str, Any]:
    return {"id": f["id"], "code": f["code"], "name": metrics.METRICS[f["code"]]["name"], "dim": f["dim"], "day": f["day"], "value": f["value"],
            "value_text": show(f["code"], f["value"]), "quote": f["quote"], "doubt": f["doubt"], "report_id": f["report_id"],
            "sender": f["sender_name"] or f["sender_email"], "subject": f["subject"], "status": f["status"]}


def listing(days: int = DAYS) -> dict:
    """mismatches: báo cáo lệch phần mềm. pending: số xưởng chờ duyệt. reviewed: chỗ lệch CEO đã xem."""
    since = (clock.now().date() - timedelta(days=max(1, min(int(days), 90)))).isoformat()
    mismatches, pending, reviewed, matched, waiting = [], [], [], 0, 0
    with connect() as conn:
        for f in conn.execute(_LATEST, (since,)).fetchall():
            system = connectors.owner(f["code"])
            if system is None:
                if f["status"] == "new" and not (f["stored"] is not None and _same(f)):
                    pending.append(_row(f) | {"stored": f["stored"], "stored_text": show(f["code"], f["stored"]) if f["stored"] is not None else None})
                continue
            if f["stored"] is None or f["stored_source"] not in metrics.SYSTEMS:
                waiting += 1                    # phần mềm chưa có số ngày này: chưa kết luận được
            elif _same(f):
                matched += 1
            else:
                gap = f["value"] - f["stored"]
                row = _row(f) | {"stored": f["stored"], "stored_text": show(f["code"], f["stored"]), "source": SHORT[system.id],
                                 "gap": gap, "gap_text": ("cao hơn " if gap > 0 else "thấp hơn ") + show(f["code"], abs(gap)), "reason": _reason(conn, f)}
                (reviewed if f["status"] == "dismissed" else mismatches).append(row)
    return {"days": days, "checked": matched + len(mismatches) + len(reviewed), "matched": matched, "waiting": waiting, "mismatches": mismatches,
            "pending": pending, "reviewed": reviewed}


def decide(figure_id: int, action: str, actor: str | None = None, value: Any = None, note: str | None = None) -> dict:
    """approve: ghi số xưởng vào số liệu (value = số CEO sửa lại). dismiss: bỏ số này, hoặc đánh dấu chỗ lệch là đã xem."""
    if action not in ("approve", "dismiss"):
        raise ValueError("action phải là approve hoặc dismiss")
    with db.single_transaction(), connect() as conn:
        f = conn.execute("SELECT * FROM report_figures WHERE id=?", (figure_id,)).fetchone()
        if f is None:
            raise ValueError(f"Không có số #{figure_id}")
        if f["status"] != "new":
            raise db.Conflict("Số này đã được xử lý")
        final = None
        if action == "approve":
            if system := connectors.owner(f["code"]):
                raise ValueError(f"{metrics.METRICS[f['code']]['name']} lấy từ {system.name}, không ghi theo báo cáo")
            final = float(f["value"] if value in (None, "") else value)
            if not 0 <= final <= 1e15 or (f["code"] == "ty_le_loi" and final > 100):
                raise ValueError("Số không hợp lệ")
            res = metrics.save([{"day": f["day"], "code": f["code"], "dim": f["dim"], "value": final, "source": "email", "source_report_id": f["report_id"]}])
            if res["errors"]:
                raise ValueError(res["errors"][0]["error"])
        conn.execute("UPDATE report_figures SET status=?, saved_value=?, note=?, decided_by=?, decided_at=? WHERE id=?",
                     ("approved" if action == "approve" else "dismissed", final, (note or "").strip()[:300] or None, actor, db._now(), figure_id))
    return {"id": figure_id, "status": "approved" if action == "approve" else "dismissed", "value": final}
