"""Phân tích tính sẵn: dự báo cuối tháng, tải việc từng người, các rủi ro đang có. Mỗi kết luận kèm căn cứ bằng số."""

from __future__ import annotations

import calendar
import math
from collections import Counter
from datetime import date, timedelta
from typing import Any

from .. import clock, db, hotline, metrics, tasks
from ..config import settings
from ..db import connect
from ..sources import checks, connected, sync
from . import cash, customers, journal
from .customers import vnd


# --- Dự báo cuối tháng ------------------------------------------------------------------------------------------------------
def _daily(code: str, start: date, end: date) -> dict[str, dict[str, float]]:
    with connect() as conn:
        out: dict[str, dict[str, float]] = {}
        for r in conn.execute("SELECT dim, day, value FROM business_metrics WHERE code=? AND day BETWEEN ? AND ?",
                              (code, start.isoformat(), end.isoformat())):
            out.setdefault(r["dim"] or "Toàn công ty", {})[r["day"]] = r["value"]
    return out


def forecast(code: str = "doanh_thu") -> dict:
    """Ước cả tháng = số đã có + trung bình cùng thứ trong 4 tuần gần nhất cho những ngày còn lại."""
    info = metrics.METRICS.get(code)
    if info is None or code in metrics._AVERAGE:
        raise ValueError(f"Dự báo được: {', '.join(k for k in metrics.METRICS if k not in metrics._AVERAGE)}")
    today = clock.now().date()
    first = today.replace(day=1)
    last = today.replace(day=calendar.monthrange(today.year, today.month)[1])
    known = metrics._end(None)                                # ngày gần nhất đã có số liệu
    data = _daily(code, min(first, known - timedelta(days=55)), known)
    if not data:
        return {"ready": False, "reason": "Chưa có số liệu để dự báo."}
    todo = [d for i in range((last - first).days + 1) if (d := first + timedelta(days=i)) > known]
    recent = [known - timedelta(days=i) for i in range(28)]
    rows = []
    for dim, by_day in data.items():
        done = sum(v for k, v in by_day.items() if first.isoformat() <= k <= last.isoformat())
        usual = {w: sum(by_day.get(d.isoformat(), 0) for d in recent if d.isoweekday() == w) / 4 for w in range(1, 8)}
        rows.append({"dim": dim, "done": round(done), "projected": round(done + sum(usual[d.isoweekday()] for d in todo))})
    rows.sort(key=lambda r: -r["projected"])
    done, projected = sum(r["done"] for r in rows), sum(r["projected"] for r in rows)
    weeks = [sum(v.get((known - timedelta(days=w * 7 + i)).isoformat(), 0) for v in data.values() for i in range(7)) for w in range(8)]
    weeks = [w for w in weeks if w]
    mean = sum(weeks) / len(weeks)
    swing = math.sqrt(sum((w - mean) ** 2 for w in weeks) / len(weeks)) / mean if mean else 0
    spread = (projected - done) * min(0.5, max(0.05, swing))
    goal = metrics.targets().get(code)
    target = goal / metrics.PERIOD * last.day if goal else None
    left = sum(1 for d in todo if settings.is_work_day(d))
    out = {"ready": True, "code": code, "name": info["name"], "unit": info["unit"], "month": f"{today:%m/%Y}", "known_to": known.isoformat(),
           "done": done, "projected": projected, "low": round(projected - spread), "high": round(projected + spread), "by_dim": rows,
           "work_days_left": left, "usual_per_day": round(sum(w for w in weeks[:4]) / (len(weeks[:4]) * len(settings.work_days))) if weeks else None}
    if target:
        gap = target - done
        out |= {"target": round(target), "projected_pct": round(projected / target * 100, 1), "gap": round(max(0, target - projected)),
                "needed_per_day": round(gap / left) if left and gap > 0 else None}
    return out


# --- Tải việc từng người ------------------------------------------------------------------------------------------------------
LOADS = {"high": "Quá tải", "watch": "Cần để ý", "ok": "Vừa sức", "free": "Còn trống"}
_HISTORY = 28


def _load_level(open_: int, overdue: int, soon: int) -> str:
    if open_ >= 6 or soon >= 5 or overdue >= 3:
        return "high"
    return "watch" if overdue else "ok" if open_ else "free"


def workload() -> dict:
    """Việc đang mở, trễ, tỷ lệ xong đúng hạn 4 tuần và nộp báo cáo 10 ngày làm việc, theo từng nhân viên."""
    now = clock.now()
    niso, soon = tasks._iso(now), tasks._iso(now + timedelta(days=7))
    since = tasks._iso(now - timedelta(days=_HISTORY))
    emps = {e["id"]: e for e in db.list_employees()}
    rows: dict[int, dict[str, Any]] = {i: {"id": i, "name": e["name"], "department": e["department"], "open": 0, "overdue": 0, "soon": 0,
                                           "done": 0, "on_time": 0, "timed": 0, "late_titles": []} for i, e in emps.items()}
    with connect() as conn:
        found = conn.execute("SELECT id, title, assignee, status, due_at, done_at FROM work_tasks WHERE type IN ('giao_viec','cho_phan_hoi') "
                             "AND assignee IS NOT NULL AND (status IN ('open','in_progress') OR (status='done' AND done_at >= ?))",
                             (since,)).fetchall()
    who = {a: [p["employee_id"] for p in tasks.resolve_people(a) if p["employee_id"]] for a in {r["assignee"] for r in found}}
    for t in found:
        for eid in who[t["assignee"]]:
            r = rows.get(eid)
            if r is None:
                continue
            if t["status"] == "done":
                r["done"] += 1
                if t["due_at"]:
                    r["timed"] += 1
                    r["on_time"] += t["done_at"] <= t["due_at"]
                continue
            r["open"] += 1
            if t["due_at"] and t["due_at"] < niso:
                r["overdue"] += 1
                r["late_titles"].append({"id": t["id"], "title": t["title"]})
            elif t["due_at"] and t["due_at"] <= soon:
                r["soon"] += 1
    end = now.date() - timedelta(days=1)
    reports = {c["name"]: c for c in db.stats((end - timedelta(days=13)).isoformat(), end.isoformat())["compliance"]}
    out = []
    for r in rows.values():
        c = reports.get(r["name"])
        r["report_pct"] = round(c["days_reported"] / c["work_days"] * 100) if c and c["work_days"] else None
        r["on_time_pct"] = round(r["on_time"] / r["timed"] * 100) if r["timed"] else None
        r["level"] = _load_level(r["open"], r["overdue"], r["soon"])
        r["level_name"] = LOADS[r["level"]]
        out.append(r)
    order = list(LOADS)
    out.sort(key=lambda r: (order.index(r["level"]), -r["overdue"], -r["open"], r["name"]))
    return {"people": out, "counts": dict(Counter(r["level"] for r in out)), "history_days": _HISTORY,
            "rule": "Quá tải: từ 6 việc mở, 5 việc đến hạn trong 7 ngày, hoặc 3 việc trễ. Cần để ý: có việc trễ."}


# --- Rủi ro -----------------------------------------------------------------------------------------------------------------------
AREAS = {"tien": "Tiền", "khach": "Khách hàng", "kinh_doanh": "Kinh doanh", "chat_luong": "Chất lượng", "quyet_dinh": "Quyết định",
         "nhan_su": "Con người"}
SEVERITY = {"high": "Cao", "medium": "Vừa", "low": "Thấp"}


def _pct(v: float) -> str:
    return f"{abs(v):.1f}".replace(".", ",") + "%"


def risks() -> dict:
    """Các rủi ro đang có, nặng nhất trước. Mỗi mục: vì sao (số liệu), câu hỏi gợi ý để đào sâu, nơi xem."""
    out: list[dict] = []

    def add(score: int, area: str, title: str, why: str, ask: str, page: str, ref: str | None = None) -> None:
        out.append({"score": score, "severity": "high" if score >= 70 else "medium" if score >= 40 else "low", "area": area,
                    "area_name": AREAS[area], "title": title, "why": why, "ask": ask, "page": page, "ref": ref})

    for t in tasks.list_tasks(type_="sep_can_lam", limit=20, brief=False)["tasks"]:
        if t["overdue"] or (t["due_at"] or "9")[:10] == db.today():
            add(88 if t["overdue"] else 78, "quyet_dinh", t["title"],
                ("Đã quá hạn quyết. " if t["overdue"] else "Phải quyết hôm nay. ") + (t.get("detail") or ""),
                f"Tóm tắt đầy đủ về: {t['title']}", "home", f"task:{t['id']}")

    c = cash.forecast()
    if c["ready"] and c["cautious"]["below_from"]:
        base, low = c["base"]["below_from"], c["cautious"]["low"]
        d = low["day"]
        add(85 if base else 62, "tien", "Tiền mặt xuống dưới mức an toàn",
            (f"Theo dự kiến thấp nhất còn {vnd(c['base']['low']['amount'])}" if base else "Dự kiến vẫn đủ")
            + f"; nếu các khoản thu chưa chắc ({vnd(c['uncertain_in'])}) không về thì còn "
            + (f"{vnd(low['amount'])}" if low["amount"] >= 0 else f"âm {vnd(-low['amount'])}")
            + f" ngày {d[8:]}/{d[5:7]}. Mức an toàn {vnd(c['safe'])}.",
            "Dòng tiền 4 tuần tới thế nào?", "insights/cash")

    f = forecast()
    if f["ready"] and f.get("projected_pct") and f["projected_pct"] < 97:
        add(72 if f["projected_pct"] < 90 else 55, "kinh_doanh", f"Tháng {f['month'][:2]} khó đạt mục tiêu doanh thu",
            f"Dự báo {vnd(f['projected'])}, bằng {_pct(f['projected_pct'])} mục tiêu {vnd(f['target'])}, thiếu {vnd(f['gap'])}.",
            "Tháng này có đạt mục tiêu doanh thu không?", "insights/month")
    for m in metrics.summary()["metrics"]:
        for d in m["by_dim"]:
            p = d["change_pct"] or 0
            if m["better"] == "up" and p <= -10:
                add(66 if p <= -15 else 48, "kinh_doanh", f"{m['name']} {d['dim']} giảm {_pct(p)}", "So với 4 tuần trước.",
                    f"Vì sao {m['name'].lower()} {d['dim']} giảm?", "home")
            elif m["better"] == "down" and p >= 15:
                add(60, "chat_luong", f"{m['name']} {d['dim'].split(' - ')[0]} tăng {_pct(p)}",
                    f"Đang ở mức {str(round(d['value'], 2)).replace('.', ',')}{m['unit']}.", "Tình hình chất lượng sản phẩm và các ca Hotline?", "home")

    if connected():
        for x in checks.listing()["mismatches"]:
            if x["code"] != "don_hang":            # đi cùng dòng doanh thu, không báo hai lần
                add(52, "tien" if x["code"] == "thu_tien" else "kinh_doanh", f"Báo cáo lệch {x['source']}: {x['name'].lower()} {x['dim']}".strip(),
                    f"Ngày {x['day'][8:]}/{x['day'][5:7]} báo cáo ghi {x['value_text']}, {x['source']} có {x['stored_text']}. " + (x["reason"] + "." if x["reason"] else "Chưa rõ vì sao."),
                    "Số liệu trong báo cáo có lệch với CRM, kế toán không?", "sources", f"email:{x['report_id']}")
        for x in sync.pipeline()["deals"]:
            if x["late"]:
                add(44, "kinh_doanh", f"Cơ hội quá ngày chốt: {x['name']}", f"{vnd(x['amount'])}, dự kiến chốt {x['close_day'][8:]}/{x['close_day'][5:7]}, "
                    f"đang ở bước {x['stage_name'].lower()}. {x['note'] or ''}", "Cơ hội bán hàng nào sắp chốt?", "sources")

    for x in customers.listing(level="red")["customers"]:
        if not x["debt_overdue"]:
            continue                      # chỉ đỏ vì việc chờ quyết: đã nêu ở mục Quyết định
        add(74, "khach", x["name"], customers.sentence(x["reasons"])
            + (f" Khách này chiếm {_pct(x['sales_share_pct'])} doanh thu." if x["sales_share_pct"] else ""),
            f"Hồ sơ khách {x['name']}", "customers", f"customer:{x['id']}")

    open_cases = hotline.list_cases("open", limit=500)["items"]
    for product, n in Counter(x["product"] for x in open_cases).items():
        if n >= 3:
            add(76 if n >= 5 else 58, "chat_luong", f"{product}: {n} ca lỗi chưa đóng",
                f"{sum(1 for x in open_cases if x['product'] == product and not x['responded'])} ca chưa ai phản hồi khách.",
                f"{product} lỗi ra sao?", "home")

    for p in workload()["people"]:
        if p["level"] == "high" or p["overdue"] >= 2:
            add(45, "nhan_su", f"{p['name']} đang quá tải", f"{p['open']} việc mở, {p['overdue']} việc trễ.",
                f"Tình hình của {p['name']} thế nào?", "insights/load")
    due = journal.listing(due_review=True)
    if due["items"]:
        add(35, "quyet_dinh", f"{len(due['items'])} quyết định tới ngày nhìn lại", "Gần nhất: " + due["items"][0]["title"] + ".",
            "Quyết định nào tới lúc nhìn lại?", "journal")
    out.sort(key=lambda r: -r["score"])
    return {"total": len(out), "counts": dict(Counter(r["severity"] for r in out)), "risks": out}
