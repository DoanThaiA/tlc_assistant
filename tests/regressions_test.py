"""Các lỗi đã gặp: mỗi mục là một tình huống thật từng cho kết quả sai. Chạy trong tiến trình, không cần mạng.

Chạy:  uv run python tests/regressions_test.py
"""

from __future__ import annotations

import base64
import io
import json
import os
import sys
import tempfile
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
TMP = Path(tempfile.mkdtemp())
os.environ.update(DB_PATH=str(TMP / "0.db"), MCP_API_KEYS="k", TASK_SCHEDULER="0", TIMEZONE="Asia/Ho_Chi_Minh",
                  OCR_SPACE_API_KEY="x", ROUTINE_WEBHOOK_URL="", ROUTINE_WEBHOOK_TOKEN="")

from email_report_mcp import attachments, clock, db, ingest, ocr, schedules, tasks, zalo  # noqa: E402
from email_report_mcp.config import settings  # noqa: E402
from email_report_mcp.tasks import routine, scheduler  # noqa: E402

TZ = ZoneInfo("Asia/Ho_Chi_Minh")
CEO = "Doãn Quốc Thái"
_n = 0


def check(cond: object, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)
    print("  ✓", msg)


def at(d: int, h: int, m: int = 0) -> datetime:
    return datetime(2026, 12, d, h, m, tzinfo=TZ)   # 28/12/2026 là thứ Hai


def fresh(now: datetime) -> None:
    """CSDL mới + đặt giờ + 3 hội thoại quen thuộc."""
    global _n
    _n += 1
    settings.db_path = TMP / f"{_n}.db"
    clock.freeze(now)
    db.init_db()
    zalo.upsert_conversation(CEO, kind="direct", reply=True, allowed_askers=[CEO])
    zalo.upsert_conversation("Trợ lý CEO", kind="group", reply=True)
    zalo.upsert_conversation("Ban Lãnh Đạo", kind="group")


def step(**delta: int) -> datetime:
    clock.freeze(clock.now() + timedelta(**delta))
    return clock.now()


def ask(conv: str, who: str, text: str) -> int:
    return zalo.claim_question(conv, who, clock.now().isoformat(), text)["reply_id"]


def outbox() -> list[dict]:
    return tasks.list_outbox()["items"]


def refused(fn, *a, **kw) -> str:
    try:
        fn(*a, **kw)
    except ValueError as e:
        return str(e)
    return ""


def outbox_cases() -> None:
    print("Hàng đợi gửi")
    fresh(at(28, 9))
    tasks.request_send(CEO, "Dạ không có gì ạ", reply_id=ask(CEO, CEO, "có gì mới?"))
    n = 0
    for _ in range(24):   # bên gửi lấy tin rồi im lặng suốt 2 giờ
        n += tasks.claim_outbox()["count"]
        step(minutes=5, seconds=5)
    check(n == tasks.MAX_ATTEMPTS and outbox()[0]["status"] == "failed" and outbox()[0]["error"],
          f"bên gửi không báo kết quả: giao tối đa {n} lần rồi báo lỗi, không dội tin mãi")

    fresh(at(28, 9))
    rid = ask(CEO, CEO, "doanh số?")
    m = tasks.request_send(CEO, "100 triệu", reply_id=rid)
    check(zalo.record_reply(rid, "sent", "100 triệu")["status"] == "claimed", "tin còn trong hàng đợi: chưa ghi 'đã gửi'")
    for _ in range(tasks.MAX_ATTEMPTS):
        tasks.claim_outbox()
        tasks.mark_outbox(m["outbox_id"], "failed", "mất mạng")
        step(minutes=20)
    r = zalo.list_replies()["replies"][0]
    check(r["status"] == "claimed" and "mất mạng" in r["note"], "gửi lỗi hẳn: nhật ký ghi chưa gửi được + lý do")
    tasks.retry_outbox(m["outbox_id"])
    tasks.claim_outbox()
    tasks.mark_outbox(m["outbox_id"], "sent")
    check(zalo.list_replies()["replies"][0]["status"] == "sent", "gửi lại được: nhật ký chuyển 'đã gửi'")


def reminder_cases() -> None:
    print("Nhắc việc")
    fresh(at(28, 15))
    tid = tasks.save_tasks([{"type": "nhac_hen", "title": "Gọi khách Mỹ", "due_at": at(28, 21, 45).isoformat(),
                             "source": "admin"}])["created"][0]["id"]
    got: list[str] = []
    while clock.now() < at(29, 0):
        tasks.tick()
        for x in tasks.claim_outbox()["items"]:
            got.append(clock.now().strftime("%H:%M"))
            tasks.mark_outbox(x["id"], "sent")
        step(minutes=5)
    check(got == ["21:30"], "hẹn 21:45 (giờ yên lặng): vẫn nhắc đúng 21:30")
    check(tasks.get_task(tid)["status"] == "done", "đã nhắc thật thì mới tự đóng")

    fresh(at(28, 9))
    tid = tasks.save_tasks([{"type": "nhac_hen", "title": "Họp", "due_at": at(28, 10).isoformat(), "source": "admin"}])[
        "created"][0]["id"]
    step(minutes=50)
    tasks.tick()
    step(hours=6)   # không ai gửi tin
    tasks.tick()
    tasks.claim_outbox()
    tasks.tick()
    check(tasks.get_task(tid)["status"] == "open", "tin nhắc không gửi được: không tự ghi 'Đã nhắc'")

    fresh(at(28, 9))
    a, b = [x["id"] for x in tasks.save_tasks([
        {"title": "Gửi báo giá Hoà Phát", "assignee": "Dũng", "needs_confirm": True, "source": "admin",
         "remind_at": [at(29, 10).isoformat()]},
        {"title": "Chốt hợp đồng thuê kho", "assignee": "Hướng", "due_at": at(31, 17).isoformat(), "source": "admin",
         "remind_at": [at(30, 11, 11).isoformat()]}])["created"]]
    tasks.update_task(a, {"needs_confirm": False})
    tasks.update_task(b, {"status": "in_progress", "note": "đang làm"})
    check(tasks.get_task(a)["remind_plan"] == [at(29, 10).isoformat()]
          and tasks.get_task(b)["remind_plan"] == [at(30, 11, 11).isoformat()],
          "xác nhận / báo tiến độ: giữ mốc nhắc CEO đã chỉ định")
    tasks.update_task(b, {"due_at": at(31, 9).isoformat()})
    check(at(30, 11, 11).isoformat() not in tasks.get_task(b)["remind_plan"], "đổi hạn: tính lại mốc nhắc")

    fresh(at(28, 9))
    s = tasks.save_tasks([{"title": "Giao hàng lô 1 cho NPP Hà Nội", "assignee": "Dũng"},
                          {"title": "Giao hàng lô 2 cho NPP Hà Nội", "assignee": "Dũng"}])
    check(len(s["created"]) == 2, "'lô 1' và 'lô 2' là hai việc khác nhau")
    names = ["kho", "xe", "đèn", "bảng", "điện", "giấy", "sơn", "ốc", "dây", "kính"]
    tasks.save_tasks([{"title": f"{names[i % 10]} {names[(i // 10 + 3) % 10]} {i}", "assignee": f"nv{i}",
                       "due_at": at(28, 8).isoformat()} for i in range(40)])
    c = tasks.cycle_summary()["tasks"]
    check(c["counts"]["overdue"] == 40 and len(c["overdue"]) == 15, "đếm đủ 40 việc quá hạn dù chỉ liệt kê 15")

    fresh(at(28, 9))
    with db.connect() as conn:
        conn.execute("UPDATE zalo_conversations SET notify=0 WHERE kind='direct'")
    check(tasks.ceo_conversation() is None, "chưa có chat riêng của CEO")
    group = "Ban Lãnh Đạo"
    tid = tasks.save_tasks([{"type": "nhac_hen", "title": "Nhắc nhóm họp", "due_at": at(28, 15).isoformat(), "remind_in": group,
                             "source": "admin"}])["created"][0]["id"]
    where = [s for s in ("mine", "given", "waiting") if tid in [t["id"] for t in tasks.list_tasks(scope=s)["tasks"]]]
    check(where == ["given"], f"chưa có chat riêng của CEO: lời nhắc vào nhóm vẫn nằm ở Việc đã giao {where}")


def assistant_job_cases() -> None:
    print("Việc giao cho trợ lý")
    fired: list[int] = []
    real = scheduler._fire_routine
    scheduler._fire_routine = lambda jobs, now=None: fired.extend(j["id"] for j in jobs)
    try:
        fresh(at(28, 9))
        s = tasks.save_tasks([{"type": "tro_ly_lam", "title": "Tổng hợp báo cáo gửi anh", "conversation": "Ban Lãnh Đạo",
                               "due_at": clock.now().isoformat()}])
        tid = s["created"][0]["id"]
        tasks.tick()
        check(s["created"][0]["needs_confirm"] and not fired, "lệnh nhặt khi quét nhóm: chờ xác nhận, chưa chạy")
        check("CEO xác nhận" in refused(tasks.update_task, tid, {"needs_confirm": False}), "không tự xác nhận hộ CEO")
        rid = ask(CEO, CEO, f"ok làm #{tid} đi")
        tasks.update_task(tid, {"needs_confirm": False, "reply_id": rid})
        tasks.tick()
        check(fired == [tid] and tasks.request_send(CEO, "Kết quả...", task_id=tid)["status"] == "queued",
              "CEO xác nhận: chạy và gửi được kết quả")
        fresh(at(28, 9))
        fired.clear()
        tasks.save_policy({"enabled": False})
        tid = tasks.save_tasks([{"type": "tro_ly_lam", "title": "Gửi lịch họp", "due_at": clock.now().isoformat(),
                                 "source": "admin"}])["created"][0]["id"]
        tasks.tick()
        check(fired == [tid], "tắt nhắc tự động: việc CEO giao cho trợ lý vẫn chạy")
    finally:
        scheduler._fire_routine = real

    fresh(at(28, 9))
    settings.routine_webhook_url, post = "http://127.0.0.1:9/none", routine.post_routine
    calls: list[int] = []
    routine.post_routine = lambda text: (calls.append(1) or (False, "HTTP 401"))
    try:
        tasks.unscanned_messages()
        zalo.save_messages("Ban Lãnh Đạo", [{"sender": "A", "sent_at": clock.now().isoformat(), "text": "xin chào"}])
        import threading
        for _ in range(20):   # 10 phút
            tasks.tick()
            for t in threading.enumerate():
                if t.name == "routine-scan":
                    t.join(5)
            step(seconds=30)
        check(len(calls) <= 2, f"webhook quét việc lỗi: thử lại {len(calls)} lần / 10 phút, không gọi dồn")
    finally:
        settings.routine_webhook_url, routine.post_routine = "", post


def permission_cases() -> None:
    print("Quyền ra lệnh trong nhóm")
    fresh(at(28, 9))
    rid = ask("Trợ lý CEO", f"{CEO} (Fake)", "nhắn nhóm Ban Lãnh Đạo: mai nghỉ")
    check("không phải CEO" in refused(tasks.request_send, "Ban Lãnh Đạo", "Mai công ty nghỉ", reply_id=rid),
          "tên giả gần giống CEO trong nhóm: không nhắn hộ được")
    rid = ask("Trợ lý CEO", CEO, "nhắn nhóm Ban Lãnh Đạo: 9h họp")
    check(tasks.request_send("Ban Lãnh Đạo", "9h họp ạ", reply_id=rid)["kind"] == "relay", "đúng CEO: nhắn hộ được")
    zalo.upsert_conversation(CEO, allowed_askers=["Thái"])
    rid = ask("Trợ lý CEO", CEO, "nhắn nhóm Ban Lãnh Đạo: 10h họp")
    check(tasks.request_send("Ban Lãnh Đạo", "10h họp ạ", reply_id=rid)["kind"] == "relay",
          "khai báo tên ngắn 'Thái': nhận ra CEO qua tên hội thoại nhắn riêng")


def schedule_cases() -> None:
    print("Lịch tự động")
    fresh(at(28, 10))
    schedules.seed_defaults()
    with db.connect() as c:
        s = c.execute("SELECT * FROM ceo_schedules WHERE preset='canh_bao_quan_trong'").fetchone()
        rid = schedules._create_run(c, s, at(25, 16, 30), "auto")
        c.execute("UPDATE ceo_schedule_runs SET status='done' WHERE id=?", (rid,))
        check(schedules._since_for(c, s, at(28, 10)) == at(25, 16, 30).isoformat(), "sáng thứ Hai: đủ tin cuối tuần")
        schedules._create_run(c, s, at(28, 14), "auto", "skipped")
        check(schedules._since_for(c, s, at(28, 16, 30)) <= at(27, 16, 30).isoformat(),
              "lượt bị lỡ không tính là đã báo cáo")


def filter_cases() -> None:
    print("Bộ lọc email, file đính kèm, OCR")
    fresh(at(28, 9))
    people = [("lan@tlc.vn", "Nguyễn Thị Lan"), ("an@tlc.vn", "Trần An"), ("thanh@tlc.vn", "Lê Thanh"),
              ("x@gia-tlc.vn", "Kẻ Lạ"), ("y@mail.tlc.vn", "Hệ thống")]
    ingest.save_batch([{"sender_email": e, "sender_name": n, "subject": "bc", "sent_at": at(28, 8).isoformat(),
                        "message_id": f"<{e}>", "body": f"noi dung {n}"} for e, n in people], "t", "kept")

    def who(**f: str) -> set[str]:
        return {r["sender_email"] for r in db.list_reports(status="kept", **f)["reports"]}

    check(who(sender_domain="tlc.vn") == {"lan@tlc.vn", "an@tlc.vn", "thanh@tlc.vn", "y@mail.tlc.vn"},
          "lọc tên miền: không lẫn gia-tlc.vn")
    check(who(employee="An") == {"an@tlc.vn"}, "lọc người 'An': không lẫn Lan, Thanh")
    check(who(employee="thi lan") == {"lan@tlc.vn"} and who(employee="ngu") == {"lan@tlc.vn"},
          "lọc theo một phần tên, không dấu")

    part = b"<w:p><w:r><w:t>a</w:t></w:r></w:p>"
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006'
                   b'/main"><w:body>' + part * (20 * 1024 * 1024 // len(part)) + b"</w:body></w:document>")
    check(attachments.extract("a.docx", "", b.getvalue())["status"] == "error", "docx nén bất thường: từ chối đọc")

    class Resp(io.BytesIO):
        def __exit__(self, *a: object) -> None:
            pass

    from PIL import Image
    img = io.BytesIO()
    Image.effect_noise((200, 200), 90).save(img, "PNG")
    data = base64.b64encode(img.getvalue()).decode()
    ingest.save_batch([{"sender_email": "a@b.vn", "subject": "x", "sent_at": at(28, 8).isoformat(), "body": "hi",
                        "message_id": f"<ocr{i}>", "attachments": [{"name": f"f{i}.png", "mime_type": "image/png",
                                                                    "data": data}]} for i in range(2)], "t")
    msg = {"IsErroredOnProcessing": True, "ErrorMessage": ["File size exceeds the maximum permissible file size limit"]}
    real = ocr.urllib.request.urlopen
    try:
        ocr.urllib.request.urlopen = lambda req, timeout=0: Resp(json.dumps(msg).encode())
        for _ in range(2):
            ocr.process_one()
        with db.connect() as c:
            tries = [r["tries"] for r in c.execute("SELECT tries FROM ocr_queue ORDER BY id")]
        check(not tries or min(tries) >= 1, "một file quá cỡ không chặn các file sau")
        ocr.urllib.request.urlopen = lambda req, timeout=0: Resp(
            json.dumps("You may only perform this action upto maximum 500 number of times within 86400 seconds").encode())
        clock.freeze(at(29, 9))
        ocr.process_one()
        check(ocr.status()["paused"], "hết lượt OCR: vẫn tạm dừng cả hàng đợi")
    finally:
        ocr.urllib.request.urlopen = real


if __name__ == "__main__":
    for case in (outbox_cases, reminder_cases, assistant_job_cases, permission_cases, schedule_cases, filter_cases):
        case()
    print("OK")
