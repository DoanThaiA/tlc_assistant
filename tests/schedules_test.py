"""Kiểm thử lịch tự động (báo cáo định kỳ gửi CEO qua routine Claude gọi bằng API).

Chạy:  uv run python tests/schedules_test.py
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

PORT = 8774
KEY = "schedules-key"
BASE = f"http://127.0.0.1:{PORT}"
TZ = ZoneInfo("Asia/Ho_Chi_Minh")
TMP = Path(tempfile.mkdtemp())
DB_PATH = TMP / "schedules.db"
os.environ.update({"DB_PATH": str(DB_PATH), "TIMEZONE": "Asia/Ho_Chi_Minh", "TASK_SCHEDULER": "0",
                   "OCR_SPACE_API_KEY": "", "WORK_DAYS": "1,2,3,4,5", "ROUTINE_WEBHOOK_URL": ""})

import httpx2 as httpx  # noqa: E402
from fastmcp import Client  # noqa: E402
from fastmcp.client.transports import StreamableHttpTransport  # noqa: E402
from fastmcp.exceptions import ToolError  # noqa: E402

from email_report_mcp import schedules, tasks  # noqa: E402


class _Hook(BaseHTTPRequestHandler):
    """Routine Claude giả: ghi lại mọi POST; fail_next > 0 thì trả 500."""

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

NOW = datetime.now(TZ).replace(microsecond=0)
D = NOW.date() + timedelta(days=2)   # thứ Ba sắp tới (cách hôm nay ít nhất 2 ngày)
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
    if ok and r.status_code >= 400:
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


def wait_run(run_id: int, status: str) -> dict:
    for _ in range(100):
        r = schedules.get_run(run_id)
        if r and r["status"] == status:
            return r
        time.sleep(0.05)
    raise AssertionError(f"lượt #{run_id} không chuyển sang {status} (đang {r and r['status']})")


def by_preset(preset: str) -> dict:
    return next(s for s in api("GET", "/api/schedules")["schedules"] if s["preset"] == preset)


async def run() -> None:
    async with Client(StreamableHttpTransport(f"{BASE}/mcp?key={KEY}")) as c:
        print("1. Lịch mẫu được tạo sẵn (đang tắt), cấu hình hội thoại")
        lst = api("GET", "/api/schedules")
        check(len(lst["schedules"]) == 6 and not any(s["enabled"] for s in lst["schedules"])
              and {p["code"] for p in lst["presets"]} >= {"diem_tin_sang", "canh_bao_quan_trong", "custom"},
              "6 lịch mẫu đang tắt + danh sách loại lịch")
        err = api("PUT", f"/api/schedules/{by_preset('diem_tin_sang')['id']}", {"enabled": True}, ok=False)
        check(err["_status"] == 400 and "CEO" in err["message"], "chưa có chat riêng CEO -> không bật được lịch gửi CEO")
        await call(c, "upsert_zalo_conversation", name="Doãn Quốc Thái", kind="direct", reply=True,
                   allowed_askers=["Doãn Quốc Thái"])
        await call(c, "upsert_zalo_conversation", name="Trợ lý CEO TLC", kind="group", reply=True)
        await call(c, "upsert_zalo_conversation", name="Ban Lãnh Đạo Họp Tuần - Tháng")

        print("2. Bật / sửa lịch trên trang quản trị")
        morning = api("PUT", f"/api/schedules/{by_preset('diem_tin_sang')['id']}", {"enabled": True, "times": "07:45"})
        check(morning["enabled"] and morning["target"] == "Doãn Quốc Thái" and morning["target_is_ceo"]
              and morning["next_run"] and morning["warning"], "bật điểm tin sáng -> gửi chat CEO, có lần chạy tới, "
                                                              "cảnh báo chưa cấu hình routine")
        bad = api("POST", "/api/schedules", {"preset": "custom", "times": "08:00"}, ok=False)
        check(bad["_status"] == 400 and "instructions" in bad["message"], "lịch tuỳ chỉnh thiếu yêu cầu -> 400")
        bad = api("POST", "/api/schedules", {"preset": "custom", "times": "25:00", "instructions": "x"}, ok=False)
        check(bad["_status"] == 400, "giờ sai -> 400")

        print("3. CEO tạo lịch qua Zalo; người khác / không có lệnh thì bị chặn")
        err = await fails(c, "save_schedule", preset="custom", times=["16:00"], instructions="Tổng hợp doanh số NPP",
                          conversation="Ban Lãnh Đạo Họp Tuần - Tháng")
        check("lệnh của CEO" in err, "lịch gửi vào nhóm khác mà không có lệnh CEO -> chặn")
        mem = await call(c, "claim_zalo_question", conversation="Trợ lý CEO TLC", sender="Phạm Kế Toán",
                         sent_at=iso(NOW), text="@Trợ lý mỗi chiều gửi nhóm BLĐ doanh số nhé")
        err = await fails(c, "save_schedule", preset="custom", times=["16:00"], instructions="Doanh số",
                          conversation="Ban Lãnh Đạo Họp Tuần - Tháng", reply_id=mem["reply_id"])
        check("không phải CEO" in err, "thành viên thường ra lệnh tạo lịch -> từ chối")
        cmd = await call(c, "claim_zalo_question", conversation="Doãn Quốc Thái", sender="Doãn Quốc Thái",
                         sent_at=iso(NOW), text="4h chiều hằng ngày gửi nhóm BLĐ tổng hợp doanh số NPP")
        mine = await call(c, "save_schedule", preset="custom", times=["16:00"], weekdays=[1, 2, 3, 4, 5],
                          instructions="Tổng hợp doanh số NPP từ email + Zalo trong ngày",
                          conversation="ban lanh dao", reply_id=cmd["reply_id"])
        check(mine["target"] == "Ban Lãnh Đạo Họp Tuần - Tháng" and not mine["target_is_ceo"]
              and mine["created_by"] == "Doãn Quốc Thái", "CEO ra lệnh -> lịch gửi nhóm BLĐ, ghi người tạo")
        ceo_only = await call(c, "save_schedule", preset="nhac_nop_bao_cao", times=["09:30"], enabled=False)
        check(ceo_only["target_is_ceo"] and not ceo_only["enabled"], "lịch gửi chat CEO tạo được không cần reply_id")
        off = await call(c, "save_schedule", schedule_id=mine["id"], enabled=False)
        on = await call(c, "save_schedule", schedule_id=mine["id"], enabled=True, reply_id=cmd["reply_id"])
        check(not off["enabled"] and on["enabled"], "tắt lịch không cần lệnh; bật lại lịch gửi nhóm cần lệnh CEO")
        ls = await call(c, "list_schedules")
        check(len(ls["schedules"]) == 8 and ls["ceo_conversation"] == "Doãn Quốc Thái", "list_schedules")

        print("4. Tới giờ -> máy chủ gọi routine; routine lấy hướng dẫn, gửi báo cáo, kết thúc")
        hook = start_fake_routine()
        tasks.settings.routine_webhook_url = f"http://127.0.0.1:{hook.server_port}/fire"
        tasks.settings.routine_webhook_token = "routine-token"
        check(schedules.tick(at_d(7, 44))["created"] == [], "7h44: chưa tới giờ")
        r = schedules.tick(at_d(7, 45))
        check(len(r["created"]) == 1 and r["fired"] == r["created"], "7h45: tạo lượt + gọi routine")
        run_id = r["created"][0]
        posts = hook.wait(1)
        check(posts[0]["body"]["text"].startswith(f"[SỰ KIỆN: lich_dinh_ky] run_id={run_id}")
              and posts[0]["auth"] == "Bearer routine-token", "routine nhận [SỰ KIỆN: lich_dinh_ky] run_id=... + token")
        check(schedules.tick(at_d(7, 46))["created"] == [], "không tạo lượt trùng cho cùng giờ")
        ins = await call(c, "get_instructions", event="lich_dinh_ky", run_id=run_id)
        check(ins["target_conversation"] == "Doãn Quốc Thái" and "get_briefing(since=" in ins["steps"]
              and ins["since"] == iso(at_d(17, 0, days=-1)) and "finish_schedule_run" in ins["steps"],
              "hướng dẫn: điểm tin từ 17h ngày làm việc trước, gửi chat CEO, kết thúc bằng finish_schedule_run")
        err = await fails(c, "finish_schedule_run", run_id=run_id, status="done")
        check("Chưa gửi tin" in err, "chưa gửi gì mà báo done -> chặn")
        err = await fails(c, "send_zalo_message", conversation="Ban Lãnh Đạo Họp Tuần - Tháng", run_id=run_id,
                          text="Điểm tin")
        check("chỉ gửi vào" in err, "lượt của lịch gửi CEO không gửi được vào nhóm khác")
        sent = await call(c, "send_zalo_message", conversation="Doãn Quốc Thái", run_id=run_id,
                          text="Điểm tin sáng\n- Không có gì gấp")
        check(sent["kind"] == "report" and sent["status"] == "queued", "gửi báo cáo -> hàng đợi (kind report)")
        fin = await call(c, "finish_schedule_run", run_id=run_id, status="done", note="Đã gửi điểm tin")
        check(fin["status"] == "done" and fin["outbox_ids"] == [sent["outbox_id"]] and fin["messages"],
              "kết thúc lượt: done, ghi tin đã gửi")
        err = await fails(c, "send_zalo_message", conversation="Doãn Quốc Thái", run_id=run_id, text="thêm")
        check("đã kết thúc" in err, "lượt đã xong -> không gửi thêm")
        cl = api("POST", "/api/outbox/claim", {"limit": 10, "worker": "ext"})
        check(any(x["kind"] == "report" and x["conversation"] == "Doãn Quốc Thái" for x in cl["items"]),
              "extension lấy được tin báo cáo định kỳ")
        for it in cl["items"]:
            api("POST", f"/api/outbox/{it['id']}/result", {"status": "sent"})

        print("5. Máy chủ dừng lâu -> bỏ lượt cũ; routine lỗi -> thử lại; lượt treo -> đóng")
        daily = by_preset("tong_hop_ngay")
        api("PUT", f"/api/schedules/{daily['id']}", {"enabled": True})
        check(schedules.tick(at_d(20, 0))["created"] == [], "18h lỡ, 20h mới chạy (quá 90 phút) -> không gửi báo cáo cũ")
        alert = by_preset("canh_bao_quan_trong")
        alert = api("PUT", f"/api/schedules/{alert['id']}", {"enabled": True, "times": "10:00, 12:00"})
        check(alert["skip_if_empty"] and alert["times"] == ["10:00", "12:00"], "cảnh báo: 2 giờ, không có gì thì bỏ")
        hook.fail_next = 1
        r = schedules.tick(at_d(10, 0, days=1))
        a_run = r["created"][0]
        hook.wait(2)
        pend = wait_run(a_run, "pending")
        check(pend["error"] and pend["attempts"] == 1, "routine lỗi -> lượt chờ thử lại, ghi lỗi")
        check(schedules.tick(at_d(10, 2, days=1))["fired"] == [], "chưa tới giờ thử lại")
        check(schedules.tick(at_d(10, 6, days=1))["fired"] == [a_run], "5 phút sau gọi lại")
        hook.wait(3)
        ins = await call(c, "get_instructions", event="lich_dinh_ky", run_id=a_run)
        check(ins["skip_if_empty"] and "KHÔNG gửi tin" in ins["steps"]
              and ins["since"] == iso(at_d(10, 0) - timedelta(hours=3) + timedelta(days=1)),
              "cảnh báo lần đầu: dữ liệu 3 giờ gần nhất; không có gì mới thì không gửi")
        sk = await call(c, "finish_schedule_run", run_id=a_run, status="skipped", note="không có gì mới")
        check(sk["status"] == "skipped", "không có gì mới -> skipped")
        r = schedules.tick(at_d(12, 0, days=1))
        b_run = r["created"][0]
        hook.wait(4)
        check(schedules.get_run(b_run)["since"] == iso(at_d(10, 0, days=1)), "lượt sau tính từ lượt trước (10h)")
        r = schedules.tick(at_d(15, 30, days=1))
        check(r["closed"] >= 1 and schedules.get_run(b_run)["status"] == "expired", "lượt không báo kết quả 3 giờ -> đóng")

        print("6. Chạy ngay, không có routine -> chờ lượt 15 phút")
        now_run = schedules.run_now(mine["id"], "test", sync=True)   # tiến trình test có routine giả
        check(now_run["source"] == "manual" and now_run["status"] == "fired", "Chạy ngay -> gọi routine ngay")
        hook.wait(5)
        res = api("POST", f"/api/schedules/{ceo_only['id']}/run", {})   # máy chủ chưa cấu hình routine
        check(res["status"] == "pending" and res.get("warning"), "chưa cấu hình routine -> lượt chờ (kể cả lịch đang tắt)")
        ctx = await call(c, "start_cycle")
        check([x["run_id"] for x in ctx["schedule_runs_due"]] == [res["id"]]
              and any("lich_dinh_ky" in s for s in ctx["next_steps"]), "start_cycle (lượt 15 phút) thấy lượt chờ")
        ins = await call(c, "get_instructions", event="lich_dinh_ky", run_id=res["id"])
        check("check_submissions(date=" in ins["steps"] and schedules.get_run(res["id"])["status"] == "fired",
              "lượt 15 phút nhận lượt: hướng dẫn kiểm tra nộp báo cáo")
        runs = api("GET", f"/api/schedules/runs?schedule_id={mine['id']}")
        check(runs["total"] == 1 and runs["runs"][0]["source"] == "manual", "trang quản trị: lịch sử lượt chạy")
        closed = api("POST", f"/api/schedules/runs/{now_run['id']}/close", {})
        check(closed["status"] == "failed", "đóng tay lượt treo")
        check(api("DELETE", f"/api/schedules/{mine['id']}")["deleted"] == 1, "xoá lịch")

        print("7. Chrome extension gọi routine hộ (máy chủ không có ROUTINE_WEBHOOK_URL)")
        check(api("GET", "/api/schedules")["worker"]["mode"] == "none", "chưa có ai gọi routine -> mode none")
        p1 = api("POST", f"/api/schedules/{ceo_only['id']}/run", {})
        cl = api("POST", "/api/schedules/claim", {"worker": "extension", "limit": 5})
        check([x["run_id"] for x in cl["items"]] == [p1["id"]]
              and cl["items"][0]["text"].startswith(f"[SỰ KIỆN: lich_dinh_ky] run_id={p1['id']}"),
              "extension lấy lượt chờ + nội dung gửi routine")
        got = api("GET", f"/api/schedules/runs/{p1['id']}")
        check(got["status"] == "fired" and got["fired_by"] == "extension" and got["attempts"] == 1,
              "lượt bị khoá ngay (fired, qua extension)")
        check(api("POST", "/api/schedules/claim", {})["items"] == [], "lấy lại ngay -> không trùng")
        bad = api("POST", f"/api/schedules/runs/{p1['id']}/fired", {"ok": False, "error": "HTTP 429"})
        check(bad["status"] == "pending" and api("GET", f"/api/schedules/runs/{p1['id']}")["error"] == "HTTP 429",
              "extension gọi routine lỗi -> xếp lại, ghi lỗi")
        check(api("POST", "/api/schedules/claim", {})["items"] == [], "chưa tới giờ thử lại (5 phút)")
        st = api("GET", "/api/schedules")
        check(st["worker"]["mode"] == "extension" and st["stats"]["worker"]["extension_alive"],
              "trang quản trị: routine do extension gọi")
        ctx = await call(c, "start_cycle")
        check(ctx["schedule_runs_due"] == [], "extension đang chạy -> lượt 15 phút không nhận lượt lịch")
        p2 = api("POST", f"/api/schedules/{ceo_only['id']}/run", {})
        check(p2["status"] == "pending" and "extension" in p2["warning"], "Chạy ngay -> chờ extension gọi")
        cl = api("POST", "/api/schedules/claim", {"worker": "extension"})
        check([x["run_id"] for x in cl["items"]] == [p2["id"]], "extension lấy lượt chạy ngay")
        api("POST", f"/api/schedules/runs/{p2['id']}/fired", {"ok": True, "session_url": "https://claude.ai/code/s_1"})
        r2 = api("GET", f"/api/schedules/runs/{p2['id']}")
        check(r2["status"] == "fired" and r2["session_url"] == "https://claude.ai/code/s_1" and not r2["error"],
              "gọi được -> chờ routine báo xong, lưu link phiên")
        check(api("POST", "/api/schedules/runs/999999/fired", {"ok": True}, ok=False)["_status"] == 400,
              "lượt không tồn tại -> 400")

        tools = {t.name for t in await c.list_tools()}
        check({"list_schedules", "save_schedule", "finish_schedule_run"} <= tools, "đủ tool lịch tự động")
        st = api("GET", "/api/tasks/settings")
        check("lich_dinh_ky" in st["routine_instructions"], "hướng dẫn dán vào routine có sự kiện lich_dinh_ky")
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
