"""Nạp công ty mẫu vào CSDL demo, đi qua đúng các hàm nghiệp vụ (chống trùng, chỉ mục tìm kiếm, nhắc việc, hàng đợi)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta

from .. import clock, db, hotline, ingest, metrics, schedules, sources, tasks, zalo
from ..config import settings
from . import company as co
from ..sources import reports, sync
from . import ceo_life, daily, external, more, story
from .timeline import Timeline

MARK = "demo_seed"   # dấu trong app_settings: chỉ CSDL có dấu này mới được xoá để nạp lại
VERSION = 6         # tăng khi dữ liệu mẫu đổi cấu trúc: CSDL demo cũ sẽ được nạp lại


def _emails(t: Timeline, biz: daily.Business, drop: str) -> tuple[dict[tuple[str, date], int], dict[str, int]]:
    """Trả về (id báo cáo ngày theo người + ngày, id email theo tiêu đề)."""
    items: list[tuple[datetime, dict, bool]] = []
    for r in [*daily.reports(t, biz), *daily.weekly(t, biz)]:
        h, m = map(int, r["hm"].split(":"))
        items.append((datetime(r["day"].year, r["day"].month, r["day"].day, h, m, tzinfo=settings.timezone), r, False))
    for r in [*story.emails(t, drop), *daily.corrections(t)]:
        items.append((t.at(r["day"], r["hm"]), r, r["important"]))
    items.sort(key=lambda x: x[0])
    daily_ids: dict[tuple[str, date], int] = {}
    by_subject: dict[str, int] = {}
    important: list[dict] = []
    for start in range(0, len(items), ingest.MAX_BATCH):
        batch = items[start:start + ingest.MAX_BATCH]
        payload = [{"message_id": f"<demo-{start + i}@{co.DOMAIN}>", "sender_email": co.email(r["who"]),
                    "sender_name": co.name(r["who"]), "subject": r["subject"], "sent_at": at.isoformat(),
                    "report_date": at.date().isoformat(), "body": r["body"], "category": r["category"],
                    "summary": r["summary"], "tags": r["tags"], "to": f"ceo@{co.DOMAIN}",
                    "thread_id": r.get("thread"), "attachments": r.get("attachments") or []}
                   for i, (at, r, _) in enumerate(batch)]
        res = ingest.save_batch(payload, "gmail", "kept")
        if res["failed"]:
            raise RuntimeError(next(x for x in res["results"] if x["status"] == "error"))
        for (at, r, imp), saved in zip(batch, res["results"]):
            if isinstance(r["day"], date):
                daily_ids[r["who"], r["day"]] = saved["id"]
            else:
                by_subject[r["subject"]] = saved["id"]
            if imp:
                important.append({"id": saved["id"], "action": "keep", "category": r["category"], "important": True})
    db.review(important)
    ingest.save_batch([{"message_id": f"<demo-new-{i}@{co.DOMAIN}>", "sender_email": p["sender"],
                        "sender_name": p["name"], "subject": p["subject"], "body": p["body"],
                        "sent_at": t.at(p["day"], p["hm"]).isoformat()}
                       for i, p in enumerate(story.pending_emails(t) + more.pending_emails(t))], "gmail", "pending")
    return daily_ids, by_subject


def _zalo(t: Timeline) -> dict[str, int]:
    """Trả về id tin theo khoá đặt trong story.zalo()."""
    keys: dict[str, int] = {}
    groups: dict[str, list[dict]] = defaultdict(list)
    for m in story.zalo(t) + more.zalo(t):
        groups[m["conv"]].append(m | {"at": t.at(m["day"], m["hm"])})
    for conv, msgs in groups.items():
        msgs.sort(key=lambda m: m["at"])
        last = msgs[-1]
        res = zalo.save_messages(conv, [
            {"sender": co.name(m["who"]), "sent_at": m["at"].isoformat(), "text": m["text"], "category": m["category"],
             "summary": m["summary"], "tags": m["tags"], "important": m["important"]} for m in msgs],
            {"sender": co.name(last["who"]), "sent_at": last["at"].isoformat(), "text": last["text"]})
        if res["errors"]:
            raise RuntimeError(res["errors"][0])
        keys.update({m["key"]: i for m, i in zip(msgs, res["ids"]) if m["key"]})
    return keys


def _hotline(t: Timeline) -> None:
    for i, (who, product, issue, day, hm, hours, cause, dept, closed) in enumerate(sorted(more.HOTLINE + story.HOTLINE, key=lambda x: t.at(x[3], x[4]))):
        asked = t.at(day, hm)
        msgs = [{"sender": who, "sent_at": asked.isoformat(), "text": f"{product}: {issue}.", "category": "khieu_nai",
                 "summary": f"{product}: {issue}.", "tags": ["hotline", product], "important": "L2211" in issue}]
        if hours:
            msgs.append({"sender": "Ngô Quang Huy", "sent_at": (asked + timedelta(hours=hours)).isoformat(),
                         "text": f"QA đã nhận ca {product}, đang kiểm tra và phản hồi khách.", "category": "chat_luong",
                         "summary": f"QA nhận xử lý ca {product}."})
        with clock.at(asked + timedelta(minutes=10)):
            ids = zalo.save_messages(co.GROUP_HOTLINE, msgs)["ids"]
            saved = hotline.save_cases([{"source_zalo_id": ids[0], "product": product, "issue": issue,
                                         "department": dept, "response_zalo_id": ids[1] if hours else None}])
        if cause or closed:
            with clock.at(asked + timedelta(hours=(hours or 1) + 2)):
                hotline.update_case(saved["created"][0]["case_id"], {"cause": cause, "closed": closed})


def _tasks(t: Timeline, zalo_ids: dict[str, int], subjects: dict[str, int]) -> None:
    for it in story.tasks(t) + more.tasks(t):
        created = t.at(*it["created"])
        src = next((i for s, i in subjects.items() if it.get("email") and it["email"] in s), None)
        zid = zalo_ids.get(it.get("zalo", ""))
        with clock.at(created):
            res = tasks.save_tasks([{
                "type": it["type"], "title": it["title"], "detail": it.get("detail"), "assignee": it.get("assignee"),
                "assigner": it.get("assigner"), "due_at": t.due(*it["due"]).isoformat(), "conversation": it.get("conv"),
                "priority": it.get("priority"), "source_report_id": src, "source_zalo_id": zid,
                "needs_confirm": it.get("needs_confirm", False),
                "source": "email" if src else "zalo" if zid or it.get("conv") else "admin"}])
        if res["errors"] or not res["created"]:
            raise RuntimeError(res)
        for day, hm, status, note in it.get("events", []):
            with clock.at(t.at(day, hm)):
                tasks.update_task(res["created"][0]["id"], {"status": status, "note": note}, authorized=True)


def _sent(outbox_id: int, at: datetime) -> None:
    with clock.at(at):
        tasks.mark_outbox(outbox_id, "sent", worker="zalo-demo")


def _history(t: Timeline, drop: str) -> None:
    """Hỏi đáp và báo cáo tự động đã gửi những ngày trước."""
    for conv, who, day, hm, question, answer in sorted(story.qa(t) + more.qa(t), key=lambda x: t.at(x[2], x[3])):
        at = t.at(day, hm)
        with clock.at(at):
            rid = zalo.claim_question(conv, co.name(who), at.isoformat(), question)["reply_id"]
            sent = tasks.request_send(conv, answer, reply_id=rid)
        _sent(sent["outbox_id"], at + timedelta(minutes=1))
    with db.connect() as conn:
        plans = {r["preset"]: r for r in conn.execute("SELECT * FROM ceo_schedules")}
    for preset, day, hm, text in sorted(story.past_reports(t, drop) + more.past_reports(), key=lambda x: t.at(x[1], x[2])):
        at = t.at(day, hm)
        with clock.at(at):
            with db.connect() as conn:
                run = schedules._create_run(conn, plans[preset], at, "auto")
            schedules.instructions(run)
            sent = tasks.request_send(co.CEO, text, run_id=run)
        _sent(sent["outbox_id"], at + timedelta(minutes=1))
        with clock.at(at + timedelta(minutes=2)):
            schedules.finish_run(run, "done", "Đã gửi CEO")


def seed(now: datetime | None = None) -> dict:
    """Nạp toàn bộ dữ liệu mẫu vào CSDL đang cấu hình (phải là CSDL trống)."""
    db.init_db()
    with db.connect() as conn:
        if conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0]:
            raise RuntimeError(f"{settings.db_path} đã có dữ liệu — không nạp dữ liệu mẫu đè lên")
    with db.single_transaction():
        db.set_setting(MARK, {"company": co.COMPANY, "version": VERSION})
        t = Timeline(now or clock.now())
        db.save_rules(cats=story.CATEGORIES)
        for key, (full, dept, _) in co.PEOPLE.items():
            db.create_employee({"email": co.email(key), "name": full, "department": dept, "zalo_name": full})
        for c in co.CONVERSATIONS:
            zalo.upsert_conversation(**c)
        # Demo lúc nào cũng chạy được: bỏ giờ yên lặng, không giới hạn số tin mỗi giờ
        tasks.save_policy({"scan_interval_minutes": 5, "quiet_start": "00:00", "quiet_end": "00:00", "quiet_weekdays": [],
                           "max_per_conversation_per_hour": 60})
        biz = daily.Business(t)
        drop = biz.drop("Miền Trung")
        daily_ids, subjects = _emails(t, biz, drop)
        metrics.save(biz.metrics(daily_ids))
        db.set_setting(metrics.TARGETS_KEY, daily.TARGETS)
        zalo_ids = _zalo(t)
        _hotline(t)
        with clock.at(t.at(-10, "08:00")):
            schedules.seed_defaults()
        _tasks(t, zalo_ids, subjects)
        _history(t, drop)
        ceo_life.fill(t, subjects)
        external.build(t, biz)
        external.history(t)
        sources.set_connectors(external.connectors())
        for name in sources.connected():
            if (done := sync.run(name, "nạp dữ liệu mẫu"))["error"]:
                raise RuntimeError(done["error"])
        reports.scan()
        for s in schedules.list_schedules()["schedules"]:
            if s["preset"] in ("diem_tin_sang", "viec_can_xu_ly", "tong_hop_ngay", "thong_ke_tuan"):
                schedules.save_schedule({"enabled": True}, co.CEO, s["id"], via_admin=True)
        tasks.mark_scanned(10 ** 9)   # dữ liệu mẫu đã phân loại sẵn, chỉ quét tin phát sinh khi demo
    ov = db.overview()
    return {"company": co.COMPANY, "emails": ov["total_reports"], "employees": len(co.PEOPLE)}


def is_demo_db() -> bool:
    if not settings.db_path.exists():
        return False
    try:
        return bool(db.get_setting(MARK))
    except Exception:  # noqa: BLE001 - file chưa có bảng app_settings
        return False


def is_outdated() -> bool:
    return is_demo_db() and (db.get_setting(MARK) or {}).get("version") != VERSION


def reset() -> dict:
    """Xoá sạch bảng dữ liệu rồi nạp lại. Chỉ chạy trên CSDL có dấu demo."""
    if not is_demo_db():
        raise ValueError("CSDL này không phải CSDL demo — không xoá")
    with db.connect() as conn:
        conn.execute("PRAGMA foreign_keys=OFF")
        rows = conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table'").fetchall()
        virtual = [r["name"] for r in rows if "VIRTUAL TABLE" in (r["sql"] or "").upper()]
        for r in rows:
            n = r["name"]
            if n in ("users", "sqlite_sequence") or n in virtual or any(n.startswith(v + "_") for v in virtual):
                continue
            conn.execute(f'DELETE FROM "{n}"')
        for v in virtual:
            conn.execute(f'DELETE FROM "{v}"')
    return seed()
