"""Kiểm thử trang "Tin nhắn Zalo đã thu thập" trên trang quản trị (/api/zalo/messages...).

Chạy:  uv run python tests/zalo_messages_admin_test.py
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx2 as httpx
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

PORT = 8777
KEY = "zalo-msgs-key"
BASE = f"http://127.0.0.1:{PORT}"
H = {"Authorization": f"Bearer {KEY}"}
TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)
    print("  ✓", msg)


def req(method: str, path: str, body: dict | None = None) -> httpx.Response:
    return httpx.request(method, f"{BASE}{path}", json=body, headers=H, timeout=10)


def ok(method: str, path: str, body: dict | None = None) -> dict:
    r = req(method, path, body)
    if r.status_code >= 400:
        raise AssertionError(f"{method} {path} -> {r.status_code} {r.text}")
    return r.json()


async def call(c: Client, tool: str, **args):
    res = await c.call_tool(tool, args)
    return res.structured_content if res.structured_content is not None else res.data


async def run() -> None:
    now = datetime.now(TZ).replace(microsecond=0)
    today = now.date().isoformat()
    yday = (now - timedelta(days=1)).date().isoformat()
    print("1. Chuẩn bị: 2 hội thoại, trợ lý lưu tin")
    bld = ok("POST", "/api/zalo/conversations", {"name": "Ban Lãnh Đạo", "mode": "read"})
    ok("POST", "/api/zalo/conversations", {"name": "Dự án Hà Nam", "mode": "read"})
    tl = ok("POST", "/api/zalo/conversations", {"name": "Trợ lý CEO", "mode": "reply"})
    check(ok("GET", "/api/zalo/messages")["total"] == 0, "chưa có tin")
    async with Client(StreamableHttpTransport(f"{BASE}/mcp?key={KEY}")) as c:
        await call(c, "save_zalo_messages", conversation="Ban Lãnh Đạo", messages=[
            {"sender": "An", "sent_at": now.isoformat(), "text": "Công nợ khách ABC quá hạn 2 tỷ, cần anh duyệt",
             "category": "tai_chinh", "summary": "Công nợ ABC quá hạn 2 tỷ", "important": True, "tags": ["cong-no"]},
            {"sender": "Bình", "sent_at": (now - timedelta(days=1)).isoformat(), "text": "Họp giao ban 8h sáng thứ Hai",
             "category": "hop_lich", "images": [{"description": "Lịch họp tuần", "text": "Thứ Hai 8h: giao ban"}]},
        ])
        r = await call(c, "save_zalo_messages", conversation="Dự án Hà Nam", messages=[
            {"sender": "An", "sent_at": now.isoformat(), "text": "Tiến độ đổ bê tông móng đạt 80% " + "x" * 600,
             "category": "du_an"}])
        mid_hn = r["ids"][0]
        cl = await call(c, "claim_zalo_question", conversation="Trợ lý CEO", sender="Minh", sent_at=now.isoformat(),
                        text="Tiến độ Hà Nam?")
        await call(c, "record_zalo_reply", reply_id=cl["reply_id"], status="sent", reply_text="80% ạ",
                   source_zalo_ids=[mid_hn])

    print("2. Danh sách + bộ lọc")
    lst = ok("GET", "/api/zalo/messages")
    check(lst["total"] == 3 and lst["messages"][-1]["sender"] == "Bình", "3 tin, mới nhất trước")
    first = next(m for m in lst["messages"] if m["id"] == mid_hn)
    check(first["text"].endswith("…") and len(first["text"]) <= 402, "nguyên văn dài được cắt trong danh sách")
    check(ok("GET", f"/api/zalo/messages?conversation_id={bld['id']}")["total"] == 2, "lọc theo hội thoại")
    check(ok("GET", "/api/zalo/messages?q=cong no")["total"] == 1, "tìm không dấu")
    check(ok("GET", "/api/zalo/messages?q=giao ban")["total"] == 1, "tìm thấy cả chữ trong ảnh / nguyên văn")
    check(ok("GET", "/api/zalo/messages?q=ha nam")["total"] == 1, "tìm theo tên hội thoại")
    check(ok("GET", "/api/zalo/messages?important=1")["total"] == 1, "chỉ tin quan trọng")
    check(ok("GET", "/api/zalo/messages?has_images=1")["messages"][0]["images"] == 1, "chỉ tin có ảnh, đếm ảnh")
    check(ok("GET", "/api/zalo/messages?sender=an")["total"] == 2, "lọc người gửi")
    check(ok("GET", "/api/zalo/messages?category=du_an")["total"] == 1, "lọc nhóm")
    check(ok("GET", f"/api/zalo/messages?date_from={today}&date_to={today}")["total"] == 2, "lọc ngày")
    p = ok("GET", "/api/zalo/messages?limit=2&offset=2")
    check(p["count"] == 1 and p["total"] == 3, "phân trang")
    check(req("GET", "/api/zalo/messages?date_from=abc").status_code == 400, "ngày sai -> 400")
    check(httpx.get(f"{BASE}/api/zalo/messages").status_code == 401, "chưa đăng nhập -> 401")

    print("3. Thống kê")
    st = ok("GET", f"/api/zalo/messages/stats?date_from={yday}&date_to={today}")
    check(st["total"] == 3 and st["important"] == 1 and st["conversations"] == 2 and st["images"] == 1,
          "tổng, quan trọng, hội thoại, ảnh")
    check({d["day"]: d["total"] for d in st["per_day"]} == {yday: 1, today: 2}, "theo ngày")
    check(st["by_conversation"][0]["name"] == "Ban Lãnh Đạo" and st["by_conversation"][0]["total"] == 2,
          "theo hội thoại")
    check(st["top_senders"][0] == {"sender": "An", "total": 2} and len(st["by_category"]) == 3,
          "người gửi nhiều nhất, theo nhóm")
    st = ok("GET", f"/api/zalo/messages/stats?date_from={today}&date_to={today}&conversation_id={tl['id']}")
    check(st["total"] == 0, "thống kê theo hội thoại không có tin")

    print("4. Chi tiết + sửa phân loại")
    d = ok("GET", f"/api/zalo/messages/{mid_hn}")
    check(len(d["text"]) > 600 and d["used_in_replies"][0]["question"] == "Tiến độ Hà Nam?",
          "nguyên văn đầy đủ + câu trả lời đã dùng tin này")
    bid = next(m["id"] for m in lst["messages"] if m["sender"] == "Bình")
    d = ok("GET", f"/api/zalo/messages/{bid}")
    check(d["images"][0]["description"] == "Lịch họp tuần" and d["images"][0]["status"] == "ok", "ảnh trong tin")
    check(req("GET", "/api/zalo/messages/9999").status_code == 404, "không có -> 404")
    u = ok("PUT", f"/api/zalo/messages/{mid_hn}", {"important": True, "category": "khac", "summary": "Móng 80%",
                                                   "tags": "tien-do, ha-nam"})
    check(u["important"] and u["category"] == "khac" and u["summary"] == "Móng 80%"
          and u["tags"] == ["tien-do", "ha-nam"], "sửa quan trọng / nhóm / tóm tắt / tag")
    check(ok("GET", "/api/zalo/messages?q=mong 80")["total"] == 1, "tìm theo tóm tắt mới")
    check(req("PUT", f"/api/zalo/messages/{mid_hn}", {"category": "abc"}).status_code == 400, "nhóm sai -> 400")

    print("5. Xoá")
    check(req("POST", "/api/zalo/messages/delete", {"ids": []}).status_code == 400, "ids rỗng -> 400")
    r = ok("POST", "/api/zalo/messages/delete", {"ids": [mid_hn, 9999]})
    check(r["deleted"] == 1 and ok("GET", "/api/zalo/messages")["total"] == 2, "xoá tin")
    check(ok("GET", "/api/zalo/messages?q=ha nam")["total"] == 0, "tin đã xoá không còn trong tìm kiếm")
    rep = ok("GET", "/api/replies")["replies"][0]
    check(ok("GET", f"/api/replies/{rep['id']}")["source_zalo"][0].get("missing"), "lịch sử trả lời báo nguồn đã xoá")

    html, js = httpx.get(f"{BASE}/").text, httpx.get(f"{BASE}/assets/app.js").text
    check("Tin đã thu thập" in html and "viewMessages" in js, "giao diện có mục Tin đã thu thập")


def main() -> None:
    tmp = tempfile.mkdtemp()
    env = {**os.environ, "OCR_SPACE_API_KEY": "", "MCP_API_KEYS": KEY, "MCP_PORT": str(PORT), "MCP_HOST": "127.0.0.1",
           "DB_PATH": str(Path(tmp) / "t.db"), "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen([sys.executable, "-m", "email_report_mcp", "serve"], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        for _ in range(60):
            try:
                if httpx.get(f"{BASE}/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.3)
        asyncio.run(run())
        print("\nTẤT CẢ ĐỀU QUA ✅")
    finally:
        proc.terminate()
        try:
            out = proc.communicate(timeout=10)[0].decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            out = ""
        if "Traceback" in out:
            print(out[-3000:])


if __name__ == "__main__":
    main()
