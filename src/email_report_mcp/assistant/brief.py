"""Bàn điều hành: gom sẵn những gì CEO cần thấy đầu ngày. Tính bằng luật từ dữ liệu, không gọi LLM (nhanh, miễn phí)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from .. import clock, db, hotline, metrics, schedules, tasks, zalo
from ..ceo import cash, journal, meetings
from ..ceo.customers import vnd
from ..config import settings
from ..sources import checks, connected, owner, sync
from .offline import _last_work_day, money, pct


def _headline(decisions: list[dict], agenda: dict, kpis: list[dict], cases: dict, found: dict) -> list[dict]:
    """Vài câu nói thẳng tình hình, câu gấp nhất trước. ask: câu hỏi gợi ý khi bấm vào."""
    out: list[dict[str, Any]] = []
    urgent = [t for t in decisions if t["overdue"] or (t["due_at"] or "9")[:10] <= db.today()]
    if urgent:
        out.append({"tone": "critical", "text": f"{len(urgent)} việc cần anh/chị quyết ngay, gấp nhất: {urgent[0]['title']}.",
                    "ask": "Việc nào đang chờ tôi quyết định?"})
    c = cash.forecast()
    if c["ready"] and c["base"]["below_from"]:
        low = c["base"]["low"]
        out.append({"tone": "critical", "text": f"Tiền mặt dự kiến còn {vnd(low['amount'])} ngày {low['day'][8:]}/{low['day'][5:7]}, "
                    f"dưới mức an toàn {vnd(c['safe'])}.", "ask": "Dòng tiền 4 tuần tới thế nào?"})
    drops = [(m, d) for m in kpis if m["better"] == "up" for d in m["by_dim"] if (d["change_pct"] or 0) <= -10]
    for m, d in sorted(drops, key=lambda x: x[1]["change_pct"])[:1]:
        out.append({"tone": "warning", "text": f"{m['name']} {d['dim']} {pct(d['change_pct'])} so với 4 tuần trước.",
                    "ask": f"Vì sao {m['name'].lower()} {d['dim']} giảm?"})
    for m in kpis:
        worst = max(m["by_dim"], key=lambda d: d["change_pct"] or 0, default=None)
        if m["better"] == "down" and worst and (worst["change_pct"] or 0) >= 15:
            out.append({"tone": "warning", "text": f"{m['name']} ở {worst['dim']} {pct(worst['change_pct'])}.",
                        "ask": "Tình hình chất lượng sản phẩm và các ca Hotline?"})
    if cases["unresponded"]:
        out.append({"tone": "warning", "text": f"{cases['unresponded']} ca Hotline chưa ai phản hồi khách.",
                    "ask": "Ca Hotline nào chưa ai phản hồi?"})
    if (off := [x for x in found["mismatches"] if x["code"] != "don_hang"]):
        out.append({"tone": "warning", "text": f"{len(off)} con số trong báo cáo lệch với CRM, kế toán.", "ask": "Số liệu trong báo cáo có lệch với CRM, kế toán không?"})
    late = agenda["counts"]["overdue"]
    if late:
        out.append({"tone": "warning", "text": f"{late} việc quá hạn chưa thấy báo xong.", "ask": "Việc nào quá hạn?"})
    ups = [(m, d) for m in kpis if m["better"] == "up" for d in m["by_dim"] if (d["change_pct"] or 0) >= 10]
    for m, d in sorted(ups, key=lambda x: -x[1]["change_pct"])[:1]:
        out.append({"tone": "good", "text": f"{m['name']} {d['dim']} {pct(d['change_pct'])}, đạt {money(d['value'])}.",
                    "ask": f"{d['dim']} đang làm tốt điều gì?"})
    return out


def _signals(days: int = 4) -> list[dict]:
    """Tin quan trọng gần đây từ cả email lẫn Zalo, mới nhất trước."""
    since = (clock.now() - timedelta(days=days)).date().isoformat()
    mails = [m for m in db.attention_items(since, None, limit=30)["items"] if m.get("important")]
    rows = [{"kind": "email", "id": m["id"], "at": m["sent_at"], "who": m["employee_name"] or m["sender_name"]
             or m["sender_email"], "where": "Email", "text": m["summary"] or m["subject"]} for m in mails]
    msgs = zalo.messages(date_from=since, important_only=True, order="newest", limit=30)["messages"]
    rows += [{"kind": "zalo", "id": m["id"], "at": m["sent_at"], "who": m["sender"], "where": m["conversation"],
              "text": m["summary"] or m["text"][:200]} for m in msgs]
    return sorted(rows, key=lambda r: r["at"] or "", reverse=True)[:12]


def _kpis() -> dict:
    s = metrics.summary()
    for m in s["metrics"]:
        days = metrics.series(m["code"], 28, s["date_to"])["series"]
        columns = zip(*(x["values"] for x in days)) if days else []
        merge = (lambda v: sum(v) / len(v)) if m["unit"] == "%" else sum
        m["trend"] = [round(merge(v), 2) if (v := [x for x in col if x is not None]) else None for col in columns]
    return s


def _decisions() -> list[dict]:
    rows = tasks.list_tasks(type_="sep_can_lam", limit=8)["tasks"]
    out = []
    for r in rows:
        t = tasks.get_task(r["id"])
        out.append({k: t.get(k) for k in ("id", "title", "detail", "due_at", "due_label", "overdue", "priority",
                                          "source_report_id", "source_zalo_id", "assigner")})
    return out


def build() -> dict:
    kpis, agenda, decisions = _kpis(), tasks.agenda(limit=8), _decisions()
    open_cases = hotline.list_cases("open")["items"]
    cases = {"open": len(open_cases), "unresponded": sum(1 for c in open_cases if not c["responded"]), "items": open_cases[:5]}
    found = checks.listing() if connected() else {"mismatches": [], "pending": []}
    day = _last_work_day()
    sub = db.submission_status(day)
    plans = sorted((s for s in schedules.list_schedules()["schedules"] if s["next_run"]), key=lambda s: s["next_run"])
    return {
        "now": clock.now().isoformat(timespec="seconds"), "today": db.today(), "company": settings.company,
        "headline": _headline(decisions, agenda, kpis["metrics"], cases, found), "decisions": decisions, "kpis": kpis,
        "meetings": meetings.listing(db.today(), db.today(), "planned"), "no_minutes": len(meetings.without_minutes()),
        "due_review": journal.listing(due_review=True)["due_review"], "agenda": agenda, "signals": _signals(), "hotline": cases,
        "submissions": {"date": day, "submitted": sub["submitted_count"], "total": sub["employees_active"],
                        "missing": [m["name"] for m in sub["missing"]]},
        "schedules": [{"name": s["name"], "next_run": s["next_run"]} for s in plans[:4]],
        "sources": {"from": {code: c.name for code in metrics.METRICS if (c := owner(code))}, "today": metrics.today_so_far(),
                    "mismatches": len(found["mismatches"]), "pending": len(found["pending"]),
                    "synced_at": max((s["last"]["started_at"] for s in sync.status() if s["last"] and s["last"]["status"] == "ok"), default=None) if connected() else None},
        "pending_emails": db.overview()["pending"],
    }
