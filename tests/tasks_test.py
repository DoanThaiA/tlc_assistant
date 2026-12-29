"""Kiểm thử công việc & nhắc việc: ghi nhận việc, nhắn hộ theo lệnh CEO, hàng đợi gửi (extension), hẹn giờ nhắc.

Chạy:  uv run python tests/tasks_test.py
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

PORT = 8784
KEY = "tasks-key"
BASE = f"http://127.0.0.1:{PORT}"
TZ = ZoneInfo("Asia/Ho_Chi_Minh")
TMP = Path(tempfile.mkdtemp())
DB_PATH = TMP / "tasks.db"
# Tiến trình kiểm thử dùng chung CSDL với server (gọi tasks.tick với giờ giả lập)
os.environ.update({"DB_PATH": str(DB_PATH), "TIMEZONE": "Asia/Ho_Chi_Minh", "TASK_SCHEDULER": "0",
                   "OCR_SPACE_API_KEY": "", "WORK_DAYS": "1,2,3,4,5"})

import httpx2 as httpx  # noqa: E402
from fastmcp import Client  # noqa: E402
from fastmcp.client.transports import StreamableHttpTransport  # noqa: E402
from fastmcp.exceptions import ToolError  # noqa: E402

from email_report_mcp import tasks  # noqa: E402

NOW = datetime.now(TZ).replace(microsecond=0)
# Ngày D: thứ Ba sắp tới (cách hôm nay ít nhất 2 ngày) -> không rơi vào Chủ nhật / giờ yên lặng
D = NOW.date() + timedelta(days=2)
while D.isoweekday() != 2:
    D += timedelta(days=1)


def at_d(hh: int, mm: int = 0, days: int = 0) -> datetime:
    return datetime.combine(D + timedelta(days=days), datetime.min.time(), tzinfo=TZ).replace(hour=hh, minute=mm)


def iso(dt: datetime) -> str:
    return dt.isoformat()


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)
    print("  ✓", msg)


def api(method: str, path: str, body: dict | None = None, ok: bool = True) -> dict:
    r = httpx.request(method, f"{BASE}{path}", json=body, headers={"Authorization": f"Bearer {KEY}"}, timeout=10)
    if ok:
        if r.status_code >= 400:
            raise AssertionError(f"{method} {path} -> {r.status_code} {r.text}")
    data = r.json() if r.content else {}
    return {"_status": r.status_code, **(data if isinstance(data, dict) else {"items": data})}


async def call(c: Client, tool: str, **args):
    res = await c.call_tool(tool, args)
    return res.structured_content if res.structured_content is not None else res.data


async def fails(c: Client, tool: str, **args) -> str:
    try:
        await c.call_tool(tool, args)
    except ToolError as e:
        return str(e)
    raise AssertionError(f"{tool} lẽ ra phải báo lỗi")


class _Hook(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        srv = self.server
        srv.posts.append({"body": body, "auth": self.headers.get("Authorization")})  # type: ignore[attr-defined]
        if srv.fail_next > 0:  # type: ignore[attr-defined]
            srv.fail_next -= 1  # type: ignore[attr-defined]
            self.send_response(500)
        else:
            self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *a):  # noqa: D102
        pass


def start_fake_routine() -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Hook)
    srv.posts, srv.fail_next = [], 0  # type: ignore[attr-defined]

    def wait(n: int) -> list:
        for _ in range(100):
            if len(srv.posts) >= n:  # type: ignore[attr-defined]
                return srv.posts  # type: ignore[attr-defined]
            time.sleep(0.05)
        raise AssertionError(f"routine chỉ nhận {len(srv.posts)} lần, cần {n}")  # type: ignore[attr-defined]

    srv.wait = wait  # type: ignore[attr-defined]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


async def run() -> None:
    async with Client(StreamableHttpTransport(f"{BASE}/mcp?key={KEY}")) as c:
        print("1. Cấu hình: CEO, nhóm trợ lý, nhóm Ban lãnh đạo (chỉ đọc), nhân viên có tên Zalo")
        await call(c, "upsert_zalo_conversation", name="Doãn Quốc Thái", kind="direct", reply=True,
                   allowed_askers=["Doãn Quốc Thái"])
        await call(c, "upsert_zalo_conversation", name="Trợ lý CEO TLC", kind="group", reply=True)
        g = await call(c, "upsert_zalo_conversation", name="Ban Lãnh Đạo Họp Tuần - Tháng")
        check(g["notify"] and not g["reply"], "nhóm mới: chỉ đọc nhưng mặc định được nhắn chủ động (notify)")
        for e in ({"email": "dung@tlc.vn", "name": "Nguyễn Văn Dũng", "zalo_name": "Dũng TLC", "department": "KD"},
                  {"email": "huong@tlc.vn", "name": "Trần Thị Hướng", "department": "KT"},
                  {"email": "tuan1@tlc.vn", "name": "Lê Minh Tuấn"}, {"email": "tuan2@tlc.vn", "name": "Đỗ Tuấn"}):
            api("POST", "/api/employees", e)
        emps = api("GET", "/api/employees")
        check(any(x.get("zalo_name") == "Dũng TLC" for x in emps["items"]), "nhân viên lưu được tên Zalo")
        ctx = await call(c, "start_cycle")
        check(ctx["commanders"] == ["Doãn Quốc Thái"] and ctx["outbox"]["sender"] == "extension"
              and "NHẮN HỘ" in ctx["task_rules"] and ctx["tasks"]["counts"]["active_total"] == 0,
              "start_cycle có công việc, hàng đợi gửi, task_rules, commanders = CEO")

        print("2. CEO nhắn: 'nhắn lưu ý nhóm ban lãnh đạo cho Dũng và Hướng nhớ lịch' -> nhắn hộ luôn")
        cmd = await call(c, "claim_zalo_question", conversation="Doãn Quốc Thái", sender="Doãn Quốc Thái",
                         sent_at=iso(NOW), text="em nhắn lưu ý trong nhóm ban lãnh đạo cho các trưởng bộ phận nhớ "
                                               "lịch gồm Dũng và Hướng nhé")
        check(cmd["allowed"], "CEO ra lệnh trong chat riêng -> được xử lý")
        relay = await call(c, "send_zalo_message", conversation="ban lanh dao", reply_id=cmd["reply_id"],
                           text="@Dũng TLC @Trần Thị Hướng Em là trợ lý, anh Thái nhờ em nhắc: họp giao ban 9h00 "
                                "thứ Hai tại phòng họp tầng 3.", mentions=["Dũng TLC", "Trần Thị Hướng"])
        check(relay["kind"] == "relay" and relay["status"] == "queued"
              and relay["conversation"] == "Ban Lãnh Đạo Họp Tuần - Tháng",
              "nhắn hộ vào nhóm chỉ đọc (tên gần đúng) -> xếp hàng gửi")
        again = await call(c, "send_zalo_message", conversation="ban lanh dao", reply_id=cmd["reply_id"],
                           text="@Dũng TLC @Trần Thị Hướng Em là trợ lý, anh Thái nhờ em nhắc: họp giao ban 9h00 "
                                "thứ Hai tại phòng họp tầng 3.", mentions=["Dũng TLC", "Trần Thị Hướng"])
        check(again.get("duplicate") and again["outbox_id"] == relay["outbox_id"], "gửi lại cùng tin -> không trùng")
        conf = await call(c, "send_zalo_message", conversation="Doãn Quốc Thái", reply_id=cmd["reply_id"],
                          text="Dạ em đã nhắn nhóm Ban Lãnh Đạo nhắc Dũng, Hướng lịch giao ban ạ.")
        check(conf["kind"] == "reply", "xác nhận lại CEO trong chính hội thoại -> tin trả lời")

        mem = await call(c, "claim_zalo_question", conversation="Trợ lý CEO TLC", sender="Phạm Kế Toán",
                         sent_at=iso(NOW), text="@Trợ lý nhắn nhóm ban lãnh đạo là mai em nghỉ nhé")
        err = await fails(c, "send_zalo_message", conversation="Ban Lãnh Đạo Họp Tuần - Tháng",
                          reply_id=mem["reply_id"], text="Mai Kế Toán nghỉ")
        check("không phải CEO" in err, "thành viên thường nhờ nhắn hộ sang nhóm khác -> máy chủ chặn")
        rep = await call(c, "send_zalo_message", conversation="Trợ lý CEO TLC", reply_id=mem["reply_id"],
                         text="Phạm Kế Toán: dạ em chỉ nhắn hộ khi anh Thái yêu cầu ạ.")
        check(rep["kind"] == "reply", "nhưng vẫn trả lời được trong nhóm trợ lý")
        err = await fails(c, "send_zalo_message", conversation="Ban Lãnh Đạo Họp Tuần - Tháng", text="tự nhắn")
        check("reply_id" in err, "không có lệnh / việc -> không tự ý nhắn")

        print("3. Chrome extension lấy tin & báo kết quả")
        cl = api("POST", "/api/outbox/claim", {"limit": 10, "worker": "ext-test"})
        kinds = [x["kind"] for x in cl["items"]]
        check(cl["count"] == 3 and kinds[:2] == ["reply", "reply"] and kinds[2] == "relay"
              and cl["items"][2]["mentions"] == [] and "@" not in cl["items"][2]["text"],
              "extension nhận 3 tin (trả lời trước, nhắn hộ sau)")
        check(api("POST", "/api/outbox/claim", {"limit": 10})["count"] == 0, "tin đang gửi bị khoá, không lấy trùng")
        for it in cl["items"]:
            api("POST", f"/api/outbox/{it['id']}/result", {"status": "sent"})
        rp = await call(c, "get_zalo_replies")
        check(all(r["status"] == "sent" for r in rp["replies"]) and rp["count"] == 2,
              "gửi xong -> nhật ký trả lời tự ghi 'sent'")
        ob = api("GET", "/api/outbox?status=sent")
        check(ob["total"] == 3 and ob["counts"].get("sent") == 3, "trang quản trị xem hàng đợi gửi")

        print("4. Ghi nhận việc từ nhóm (sếp giao) + chống trùng + khớp tên")
        due = at_d(17)
        st = await call(c, "save_tasks", items=[
            {"type": "giao_viec", "title": "Gửi báo giá đèn LED cho Hoà Phát", "assignee": "anh Dũng",
             "assigner": "Doãn Quốc Thái", "conversation": "Ban Lãnh Đạo Họp Tuần - Tháng", "due_at": iso(due),
             "due_text": "trước 5h chiều thứ 3", "detail": "Dũng gửi báo giá đèn LED cho Hoà Phát trước 5h chiều t3"},
            {"type": "giao_viec", "title": "Chốt hợp đồng Infoplus", "assignee": "Tuấn", "due_at": iso(at_d(17, 30))},
            {"type": "sep_can_lam", "title": "Duyệt đề xuất mua máy chiếu", "due_at": "ngày mai"},
        ])
        t1 = st["created"][0]
        check(len(st["created"]) == 2 and len(st["errors"]) == 1 and "ISO" in st["errors"][0]["error"],
              "tạo 2 việc; hạn không phải ISO -> báo lỗi")
        check(t1["people"][0]["employee_id"] and t1["people"][0]["zalo_name"] == "Dũng TLC"
              and t1["remind_plan"] == [iso(at_d(9)), iso(at_d(15))],
              "'anh Dũng' khớp nhân viên (@Dũng TLC); mốc nhắc 9h sáng ngày hạn + 2 tiếng trước hạn")
        t2 = st["created"][1]
        check(t2["needs_confirm"] and st.get("warnings") and "Tuấn" in st["warnings"][0],
              "tên 'Tuấn' trùng 2 nhân viên -> cần xác nhận, cảnh báo")
        dup = await call(c, "save_tasks", items=[
            {"type": "giao_viec", "title": "Gửi báo giá đèn LED cho Hoà Phát", "assignee": "anh Dũng",
             "conversation": "Ban Lãnh Đạo Họp Tuần - Tháng", "due_at": iso(due)},
            {"type": "giao_viec", "title": "Gửi báo giá đèn LED cho Hoà Phát nhé", "assignee": "anh Dũng",
             "conversation": "Ban Lãnh Đạo Họp Tuần - Tháng"}])
        check(not dup["created"] and len(dup["duplicates"]) == 2 and dup["duplicates"][0]["task_id"] == t1["id"],
              "cùng việc (hoặc gần như trùng) -> không tạo thêm")

        print("5. Lệnh của CEO: nhắc hẹn trong nhóm, việc giao cho trợ lý")
        cmd2 = await call(c, "claim_zalo_question", conversation="Doãn Quốc Thái", sender="Doãn Quốc Thái",
                          sent_at=iso(NOW + timedelta(minutes=1)),
                          text="nhắc Dũng, Hướng 15 phút trước giờ giao ban 9h thứ 3 trong nhóm BLĐ; 5h chiều thứ 3 "
                               "tổng hợp báo cáo gửi anh")
        st = await call(c, "save_tasks", items=[
            {"type": "nhac_hen", "title": "Họp giao ban", "assignee": "Dũng, Hướng", "due_at": iso(at_d(9)),
             "remind_in": "ban lanh dao", "reply_id": cmd2["reply_id"]},
            {"type": "tro_ly_lam", "title": "Tổng hợp báo cáo ngày gửi CEO", "due_at": iso(at_d(17)),
             "reply_id": cmd2["reply_id"]}])
        hen, job = st["created"]
        check(hen["remind_plan"] == [iso(at_d(8, 45))] and [p["zalo_name"] for p in hen["people"]]
              == ["Dũng TLC", "Trần Thị Hướng"], "nhắc hẹn: 15 phút trước giờ họp, @ đủ 2 người")
        check(job["remind_plan"] == [], "việc của trợ lý: không nhắc, tới giờ thì làm")
        err = (await call(c, "save_tasks", items=[{"type": "tro_ly_lam", "title": "Gửi lương",
                                                   "reply_id": mem["reply_id"]}]))["errors"][0]["error"]
        check("không phải CEO" in err, "người không phải CEO giao việc cho trợ lý -> từ chối")

        print("6. Cập nhật việc, tra cứu, bảng việc")
        u = await call(c, "update_task", task_id=t2["id"], assignee="Lê Minh Tuấn", needs_confirm=False,
                       note="CEO xác nhận là Lê Minh Tuấn")
        check(not u["needs_confirm"] and u["assignee"] == "Lê Minh Tuấn" and u["remind_plan"],
              "CEO xác nhận -> hết cần xác nhận, có mốc nhắc")
        u = await call(c, "update_task", task_id=t2["id"], due_at=iso(at_d(17, 30, days=3)), note="xin lùi 3 ngày")
        check(u["due_at"] == iso(at_d(17, 30, days=3)) and u["remind_plan"][-1] == iso(at_d(15, 30, days=3)),
              "dời hạn -> tính lại mốc nhắc")
        lt = await call(c, "list_tasks", assignee="dung")
        check(lt["total"] == 2 and {t["type"] for t in lt["tasks"]} == {"giao_viec", "nhac_hen"},
              "list_tasks theo người (không dấu)")
        check((await call(c, "list_tasks", q="hoa phat"))["total"] == 1, "list_tasks tìm từ khoá không dấu")
        ag = await call(c, "get_task_agenda", date=D.isoformat())
        check(len(ag["due_today"]) == 3 and ag["counts"]["active_total"] == 4, "bảng việc ngày D")
        gt = await call(c, "get_task", task_id=hen["id"])
        check(gt["source_request"]["asker"] == "Doãn Quốc Thái" and gt["authorized"]
              and gt["events"][0]["type"] == "created", "chi tiết việc: nguồn lệnh CEO, lịch sử")
        b = await call(c, "get_briefing")
        check("tasks" in b and "overdue" in b["tasks"], "get_briefing kèm bảng việc")

        print("7. Hẹn giờ nhắc (giờ giả lập)")
        r = tasks.tick(at_d(8, 0))
        check(r["digests"] == ["morning"], "8h sáng ngày làm việc -> điểm việc gửi CEO")
        check(tasks.tick(at_d(8, 1))["digests"] == [], "điểm việc không gửi 2 lần trong ngày")
        r = tasks.tick(at_d(8, 45))
        check(r["reminders"] == 1 and r["reminder_messages"] == 1, "8h45 nhắc lịch họp")
        r = tasks.tick(at_d(9, 0))
        check(r["reminders"] == 1, "9h nhắc việc gửi báo giá (sáng ngày đến hạn)")
        items = tasks.claim_outbox(10, "ext", now=at_d(9, 1))["items"]
        by_kind = {}
        for it in items:
            by_kind.setdefault(it["kind"], []).append(it)
        digest = by_kind["digest"][0]
        check(digest["conversation"] == "Doãn Quốc Thái" and "Điểm việc" in digest["text"]
              and "Hoà Phát" in digest["text"], "điểm việc vào chat riêng CEO")
        rem = by_kind["reminder"]
        check(len(rem) == 2 and all(x["conversation"] == "Ban Lãnh Đạo Họp Tuần - Tháng" for x in rem)
              and "Dũng TLC, Trần Thị Hướng:" in rem[0]["text"] and "Trợ lý nhắc lịch" in rem[0]["text"]
              and "@" not in rem[0]["text"] + rem[1]["text"] and "Dũng TLC:" in rem[1]["text"] and "Hoà Phát" in rem[1]["text"],
              "nhắc trong nhóm nơi giao việc, ghi đúng tên Zalo (không gắn thẻ @)")
        for it in items:
            tasks.mark_outbox(it["id"], "sent")
        r = tasks.tick(at_d(15, 0))
        check(r["reminders"] == 1, "15h nhắc lần 2 (2 tiếng trước hạn)")
        r = tasks.tick(at_d(17, 0))
        check([j["id"] for j in r["jobs"]] == [job["id"]], "17h: tới giờ việc của trợ lý -> gọi routine")
        ctx = await call(c, "start_cycle")
        check([j["id"] for j in ctx["tasks"]["assistant_jobs_due"]] == [job["id"]],
              "start_cycle báo việc của trợ lý tới giờ")
        await call(c, "send_zalo_message", conversation="Doãn Quốc Thái", task_id=job["id"],
                   text="Dạ tổng hợp báo cáo hôm nay: ...")
        await call(c, "update_task", task_id=job["id"], status="done", note="Đã gửi tổng hợp")
        r = tasks.tick(at_d(17, 31))
        check(r["overdue"] == 1, "17h31: việc Hoà Phát quá hạn 30' chưa báo xong -> báo CEO")
        check(r["digests"] == ["evening"], "sau 17h30: tổng kết cuối ngày")
        r = tasks.tick(at_d(17, 40))
        check(r["overdue"] == 0 and r["digests"] == [], "không báo quá hạn / tổng kết lặp lại")
        items = tasks.claim_outbox(10, "ext", now=at_d(17, 42))["items"]
        over = [x for x in items if x["kind"] == "overdue"]
        check(over and over[0]["conversation"] == "Doãn Quốc Thái" and f"#{t1['id']}" in over[0]["text"],
              "tin quá hạn vào chat riêng CEO")
        check(any(x["kind"] == "job" for x in items), "kết quả việc của trợ lý nằm trong hàng đợi")
        gt = await call(c, "get_task", task_id=t1["id"])
        check([e["type"] for e in gt["events"]].count("reminded") == 2 and any(
            e["type"] == "escalated" for e in gt["events"]), "lịch sử việc: 2 lần nhắc + báo quá hạn")
        await call(c, "update_task", task_id=t1["id"], status="done", note="Dũng báo đã gửi lúc 18h")
        h = await call(c, "get_task", task_id=hen["id"])
        check(h["status"] == "done" and "qua giờ hẹn" in (h["done_note"] or ""), "nhắc hẹn đã qua giờ -> tự đóng")

        print("8. Giờ yên lặng, giới hạn tin, tắt nhắn")
        pol = api("PUT", "/api/tasks/settings", {"policy": {"max_per_conversation_per_hour": 1}})["policy"]
        check(pol["max_per_conversation_per_hour"] == 1, "đổi chính sách nhắc trên trang quản trị")
        bad = api("PUT", "/api/tasks/settings", {"policy": {"quiet_start": "25:00"}}, ok=False)
        check(bad["_status"] == 400, "giờ sai -> 400")
        cmd3 = await call(c, "claim_zalo_question", conversation="Doãn Quốc Thái", sender="Doãn Quốc Thái",
                          sent_at=iso(NOW + timedelta(minutes=5)), text="nhắn nhóm BLĐ 2 tin")
        for i in range(2):
            await call(c, "send_zalo_message", conversation="Ban Lãnh Đạo Họp Tuần - Tháng",
                       reply_id=cmd3["reply_id"], text=f"Tin số {i}")
        cl = api("POST", "/api/outbox/claim", {"limit": 10})
        check(cl["count"] == 0, "nhóm đã nhận đủ trần tin trong giờ -> chờ giờ sau")
        api("PUT", "/api/tasks/settings", {"policy": {"max_per_conversation_per_hour": 6}})
        cl = api("POST", "/api/outbox/claim", {"limit": 10})
        check(cl["count"] == 2, "nâng trần -> lấy được")
        res = api("POST", f"/api/outbox/{cl['items'][0]['id']}/result", {"status": "failed", "error": "không mở được"})
        check(res["status"] == "queued" and res["error"] == "không mở được", "gửi lỗi -> tự thử lại sau")
        api("POST", f"/api/outbox/{cl['items'][1]['id']}/cancel", {})
        check(api("GET", f"/api/outbox?status=cancelled")["total"] == 1, "huỷ tin trên trang quản trị")
        dl = datetime(2026, 12, 13, 22, 0, tzinfo=TZ)  # thứ Bảy 22h
        check(tasks.is_quiet(dl) and tasks.after_quiet(dl).isoformat() == "2026-12-14T07:30:00+07:00",
              "22h thứ Bảy -> dời sang 7h30 thứ Hai (bỏ qua Chủ nhật)")
        convs = api("GET", "/api/zalo/conversations")["conversations"]
        bld = next(x for x in convs if x["name"].startswith("Ban"))
        api("PUT", f"/api/zalo/conversations/{bld['id']}", {"notify": False})
        err = await fails(c, "send_zalo_message", conversation="Ban Lãnh Đạo Họp Tuần - Tháng",
                          reply_id=cmd3["reply_id"], text="Tin số 3")
        check("notify" in err, "tắt nhắn chủ động ở nhóm -> không nhắn hộ vào nhóm đó")

        print("9. Trang quản trị: việc")
        cr = api("POST", "/api/tasks", {"type": "cho_phan_hoi", "title": "Chờ Hoà Phát phản hồi báo giá",
                                        "due_at": iso(at_d(9, days=2))})
        check(cr["_status"] == 201 and cr["source"] == "admin" and cr["remind_plan"], "thêm việc trên trang quản trị")
        dupe = api("POST", "/api/tasks", {"type": "cho_phan_hoi", "title": "Chờ Hoà Phát phản hồi báo giá"}, ok=False)
        check(dupe["_status"] == 409, "thêm trùng -> 409")
        up = api("PUT", f"/api/tasks/{cr['id']}", {"status": "done", "note": "Khách đã trả lời"})
        check(up["status"] == "done" and up["events"][-1]["type"] == "done", "đánh dấu xong")
        lst = api("GET", "/api/tasks?status=all")
        check(lst["total"] == 5 and "stats" in lst and "overdue" in lst["stats"], "danh sách + thống kê việc")
        check(api("DELETE", f"/api/tasks/{cr['id']}")["deleted"] == 1, "xoá việc")
        ids = {k: api("POST", "/api/tasks", {"title": f"Thử nhóm việc {k}", "due_at": iso(at_d(9, days=3)), **v})["id"] for k, v in {
            "quyet": {"type": "sep_can_lam"}, "hen": {"type": "nhac_hen"},
            "hen_nhom": {"type": "nhac_hen", "remind_in": "Trợ lý CEO TLC"}, "hen_ceo": {"type": "nhac_hen", "remind_in": "Doãn Quốc Thái"},
            "giao": {"type": "giao_viec"}, "cho": {"type": "cho_phan_hoi"}, "tro_ly": {"type": "tro_ly_lam"}}.items()}
        got = {s: api("GET", f"/api/tasks?status=all&limit=200&scope={s}") for s in ("mine", "given", "waiting")}
        names = {s: {k for k, i in ids.items() if i in {t["id"] for t in r["tasks"]}} for s, r in got.items()}
        check(names == {"mine": {"quyet", "hen", "hen_ceo"}, "given": {"hen_nhom", "giao", "tro_ly"}, "waiting": {"cho"}},
              f"nhóm việc: của CEO, đã giao, chờ phản hồi {names}")
        check(sum(r["total"] for r in got.values()) == api("GET", "/api/tasks?status=all")["total"], "mỗi việc thuộc đúng một nhóm")
        act = {s: api("GET", f"/api/tasks?scope={s}") for s in got}
        check(all(r["stats"]["active"] == r["total"] == r["stats"]["by_scope"][s] for s, r in act.items()), "ô số đếm theo nhóm đang mở")
        check(api("GET", "/api/tasks?scope=la", ok=False)["_status"] == 400, "nhóm lạ -> 400")
        for i in ids.values():
            api("DELETE", f"/api/tasks/{i}")
        st = api("GET", "/api/tasks/settings")
        check(st["ceo_conversation"] == "Doãn Quốc Thái" and "giao_viec" in st["types"], "cài đặt nhắc việc")

        tools = {t.name for t in await c.list_tools()}
        check({"save_tasks", "update_task", "list_tasks", "get_task", "get_task_agenda", "send_zalo_message",
               "get_zalo_outbox", "mark_zalo_outbox"} <= tools, "đủ tool công việc + gửi tin")
        prompts = {p.name for p in await c.list_prompts()}
        check({"tra_loi_zalo", "lam_viec_tro_ly"} <= prompts, "prompt xử lý tin Zalo + làm việc của trợ lý")
        txt = (await c.get_prompt("tra_loi_zalo", {"conversation": "X", "sender": "Y", "sent_at": "Z",
                                                   "text": "nhắn nhóm BLĐ"})).messages[0].content.text
        check("NHẮN HỘ" in txt and "send_zalo_message" in txt and "nhắn nhóm BLĐ" in txt, "prompt tra_loi_zalo")

        print("10. Chạy theo sự kiện (không còn lượt 15 phút): máy chủ gọi routine qua API")
        hook = start_fake_routine()
        tasks.settings.routine_webhook_url = f"http://127.0.0.1:{hook.server_port}/fire"
        tasks.settings.routine_webhook_token = "routine-token"
        tasks.save_policy({"scan_interval_minutes": 30, "quiet_weekdays": [7]})
        tasks.unscanned_messages()   # lần đầu: mốc = tin mới nhất hiện có, không quét lại lịch sử
        await call(c, "save_zalo_messages", conversation="Ban Lãnh Đạo Họp Tuần - Tháng", messages=[
            {"sender": "Doãn Quốc Thái", "sent_at": iso(at_d(9, 0, days=3)),
             "text": "Hướng chốt hợp đồng Infoplus trước 5h chiều thứ 2 nhé"},
            {"sender": "Hướng", "sent_at": iso(at_d(9, 5, days=3)), "text": "Dạ em nhận ạ"}])
        await call(c, "save_zalo_messages", conversation="Doãn Quốc Thái", messages=[
            {"sender": "Doãn Quốc Thái", "sent_at": iso(at_d(9, 6, days=3)), "text": "@Maria việc hôm nay?"}])
        r = tasks.tick(at_d(10, 0, days=3))
        check(r.get("scan") == {"zalo_messages": 2, "pending_emails": 0},
              "có tin mới -> gọi routine quét việc (bỏ tin trong chat riêng CEO)")
        posts = hook.wait(1)
        check(posts[0]["body"] == {"text": posts[0]["body"]["text"]} and posts[0]["body"]["text"].startswith(
            "[SỰ KIỆN: quet_viec]"), "routine nhận đúng {'text': '[SỰ KIỆN: quet_viec] ...'}")
        check(posts[0]["auth"] == "Bearer routine-token", "gửi kèm token của routine")
        r = tasks.tick(at_d(10, 10, days=3))
        check("scan" not in r, "trong 30 phút không gọi quét lại")
        ins = await call(c, "get_instructions", event="quet_viec")
        check("get_unscanned_messages" in ins["steps"] and "KHÔNG gửi tin Zalo" in ins["steps"],
              "get_instructions(quet_viec) trả các bước")
        un = await call(c, "get_unscanned_messages")
        check([m["sender"] for m in un["messages"]] == ["Doãn Quốc Thái", "Hướng"] and un["remaining"] == 0
              and un["open_tasks"], "tin chưa quét + việc đang mở để đối chiếu")
        done = await call(c, "mark_messages_scanned", upto_id=un["upto_id"])
        check(done["remaining"] == 0 and not (await call(c, "get_unscanned_messages"))["messages"],
              "đánh dấu đã quét -> lần sau không đưa lại")
        r = tasks.tick(at_d(10, 45, days=3))
        check("scan" not in r, "không có tin mới -> không gọi routine")

        job = (await call(c, "save_tasks", items=[{"type": "tro_ly_lam", "title": "Tổng hợp doanh số tuần gửi anh",
                                                    "source_zalo_id": un["messages"][0]["id"],
                                                    "due_at": iso(at_d(11, 0, days=3)),
                                                    "remind_in": "Doãn Quốc Thái"}]))["created"][0]
        hook.fail_next = 1
        r = tasks.tick(at_d(11, 0, days=3))
        check([j["id"] for j in r["jobs"]] == [job["id"]], "tới giờ việc của trợ lý -> gọi routine")
        posts = hook.wait(2)
        for _ in range(50):
            if tasks.get_task(job["id"])["job_fired_at"] is None:
                break
            time.sleep(0.1)
        check(tasks.get_task(job["id"])["job_fired_at"] is None, "routine lỗi -> chờ thử lại")
        check(tasks.tick(at_d(11, 2, days=3))["jobs"] == [], "chưa tới giờ thử lại -> chưa gọi")
        r = tasks.tick(at_d(11, 6, days=3))
        check([j["id"] for j in r["jobs"]] == [job["id"]], "5 phút sau thử lại")
        posts = hook.wait(3)
        check(posts[-1]["body"]["text"].startswith(f"[SỰ KIỆN: viec_tro_ly] task_id={job['id']}"),
              "routine nhận [SỰ KIỆN: viec_tro_ly] task_id=...")
        ins = await call(c, "get_instructions", event="viec_tro_ly", task_id=job["id"])
        check(f"get_task({job['id']})" in ins["steps"], "get_instructions(viec_tro_ly) trả các bước")
        ins = await call(c, "get_instructions", event="tin_zalo")
        check("claim_zalo_question" in ins["steps"] and ins["commanders"] == ["Doãn Quốc Thái"],
              "get_instructions(tin_zalo) trả các bước + người được ra lệnh")
        st = api("GET", "/api/tasks/settings")
        check("[SỰ KIỆN: quet_viec]" in st["routine_instructions"] and st["policy"]["scan_interval_minutes"] == 30,
              "trang quản trị có hướng dẫn dán vào routine")
        hook.shutdown()


def main() -> None:
    env = {**os.environ, "MCP_PORT": str(PORT), "MCP_API_KEYS": KEY, "PYTHONIOENCODING": "utf-8"}
    log_path = TMP / "server.log"
    with open(log_path, "wb") as log:
        proc = subprocess.Popen([sys.executable, "-m", "email_report_mcp", "serve"], env=env,
                                stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(60):
                try:
                    if httpx.get(f"{BASE}/health", timeout=1).status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.3)
            asyncio.run(run())
            print("\nTẤT CẢ ĐỀU QUA ✅")
        except Exception:
            proc.terminate()
            proc.wait(timeout=10)
            print("---- log server ----\n" + log_path.read_text("utf-8", "replace")[-3000:])
            raise
        finally:
            proc.terminate()


if __name__ == "__main__":
    main()
