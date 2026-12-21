"""Kiểm thử sổ CA HOTLINE: ghi ca từ tin Zalo nhóm Hotline, cập nhật phản hồi / nguyên nhân, API đồng bộ Google Sheet.

Chạy:  uv run python tests/hotline_test.py
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

PORT = 8781
KEY = "hotline-key"
BASE = f"http://127.0.0.1:{PORT}"
TMP = Path(tempfile.mkdtemp())
os.environ.update({"DB_PATH": str(TMP / "hotline.db"), "TIMEZONE": "Asia/Ho_Chi_Minh", "TASK_SCHEDULER": "0",
                   "OCR_SPACE_API_KEY": ""})

import httpx2 as httpx  # noqa: E402
from fastmcp import Client  # noqa: E402
from fastmcp.client.transports import StreamableHttpTransport  # noqa: E402
from fastmcp.exceptions import ToolError  # noqa: E402

GROUP = "Hotline - Xử lý phản hồi tức thời"


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)
    print("  ✓", msg)


def http(method: str, path: str, body: dict | None = None, key: str | None = KEY) -> httpx.Response:
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    return httpx.request(method, f"{BASE}{path}", json=body, headers=headers, timeout=10)


async def call(c: Client, tool: str, **args):
    res = await c.call_tool(tool, args)
    return res.structured_content if res.structured_content is not None else res.data


async def run() -> None:
    async with Client(StreamableHttpTransport(f"{BASE}/mcp?key={KEY}")) as c:
        print("1. Nhóm Hotline + tin báo lỗi / phản hồi")
        await call(c, "upsert_zalo_conversation", name=GROUP)
        await call(c, "upsert_zalo_conversation", name="Kỹ thuật")
        await call(c, "save_zalo_messages", conversation=GROUP, messages=[
            {"sender": "Ngoc Minh", "sent_at": "2026-12-17T10:01:00+07:00", "category": "khach_hang",
             "text": "Dòng sản phẩm s28 bị cháy rất nhiều, npp Minh Tuấn 2 tháng gần đây bị trả về rất nhiều"},
            {"sender": "Tuấn Anh", "sent_at": "2026-12-17T10:06:00+07:00", "category": "khach_hang",
             "text": "@Ngoc Minh ok e để a liên hệ a Hướng hỏi nhé"},
            {"sender": "Phan Manh Thuong Quan", "sent_at": "2026-12-17T15:44:00+07:00", "category": "khach_hang",
             "text": "Ốp trần eyecare 30w ngoài vỏ tích 3 chế độ. nhưng giao khách làm đc 1 chế độ"},
            {"sender": "Mr K", "sent_at": "2026-12-18T12:29:00+07:00", "category": "khach_hang",
             "text": "@Phan Manh Thuong Quan a cho e xem QR sản phẩm ạ."},
            {"sender": "Mr K", "sent_at": "2026-12-17T10:10:00+07:00", "category": "khach_hang",
             "text": "@Ngoc Minh b cho gửi hàng lỗi về nhà máy, nhờ đại lý note rõ là gửi cho phòng QAC nhé."},
        ])
        msgs = (await call(c, "get_zalo_messages", conversation="hotline"))["messages"]
        mid = {m["text"][:12]: m["id"] for m in msgs}
        s28, ta, op30, mrk_qr, mrk_qac = (mid["Dòng sản phẩ"], mid["@Ngoc Minh o"], mid["Ốp trần eyec"],
                                          mid["@Phan Manh T"], mid["@Ngoc Minh b"])

        ctx = await call(c, "get_unscanned_messages")
        h = ctx["hotline"]
        check(h["conversations"] == [GROUP] and "save_hotline_cases" in h["rules"],
              "get_unscanned_messages kèm nhóm Hotline + quy tắc ghi ca")
        check((await call(c, "start_cycle"))["hotline"]["conversations"] == [GROUP], "start_cycle cũng có hotline")

        print("2. Ghi ca mới")
        r = await call(c, "save_hotline_cases", items=[
            {"source_zalo_id": s28, "product": "Led dây S28", "issue": "Cháy nhiều, NPP Minh Tuấn bị trả về nhiều",
             "department": "Kỹ thuật", "response_zalo_id": ta},
            {"source_zalo_id": op30, "product": "Ốp eyecare 30w",
             "issue": "Vỏ hộp tích 3 chế độ nhưng hàng chỉ dùng được 1 chế độ"},
            {"product": "Thiếu", "issue": ""},
        ])
        check(len(r["created"]) == 2 and len(r["errors"]) == 1, "tạo 2 ca, ca thiếu nội dung báo lỗi")
        c1, c2 = r["created"][0]["case_id"], r["created"][1]["case_id"]
        r = await call(c, "save_hotline_cases", items=[{"source_zalo_id": s28, "product": "x", "issue": "y"}])
        check(r["duplicates"][0]["case_id"] == c1 and not r["created"], "cùng tin nguồn -> trùng, không tạo lại")
        r = await call(c, "save_hotline_cases", items=[
            {"reporter": "Ngoc Minh", "received_at": "2026-12-18T09:00", "product": "led dây s28", "issue": "Lại cháy"}])
        check(r["possible_duplicates"][0]["case_id"] == c1, "cùng người báo + sản phẩm trong 3 ngày -> cảnh báo")
        c3 = r["created"][0]["case_id"]

        lst = await call(c, "list_hotline_cases", status="open")
        one = next(x for x in lst["items"] if x["id"] == c1)
        check(one["reporter"] == "Ngoc Minh" and one["received_at"].startswith("2026-12-17T10:01")
              and one["conversation"] == GROUP, "người báo, giờ nhận, nhóm lấy từ tin nguồn")
        check(one["responded"] and one["responder"] == "Tuấn Anh" and one["response_days"] == 0,
              "phản hồi đầu tiên ghi theo tin phản hồi")
        check((await call(c, "list_hotline_cases", status="unresponded"))["total"] == 2, "lọc ca chưa phản hồi")
        check((await call(c, "list_hotline_cases", q="eyecare"))["items"][0]["id"] == c2, "tìm theo từ khoá")

        print("3. API đồng bộ cho Apps Script")
        check(http("GET", "/hotline/sync", key=None).status_code == 401, "không có API key -> 401")
        data = http("GET", "/hotline/sync").json()
        check(data["columns"][0] == "STT" and data["remaining"] == 3 and len(data["items"]) == 3,
              "GET trả cột Sheet + 3 ca chờ ghi")
        v = next(x for x in data["items"] if x["id"] == c1)["values"]
        check(v == {"Ngày nhận": "2026-12-17", "Người báo": "Ngoc Minh", "Mã SP": "Led dây S28",
                    "Nội dung vấn đề": "Cháy nhiều, NPP Minh Tuấn bị trả về nhiều", "Bộ phận phụ trách": "Kỹ thuật",
                    "Nguyên nhân": "", "Tình trạng phản hồi": "Đã phản hồi", "Ghi chú": "",
                    "Ngày phản hồi": "2026-12-17", "Số ngày phản hồi": 0}, "giá trị từng cột đúng định dạng file")
        v2 = next(x for x in data["items"] if x["id"] == c2)["values"]
        check(v2["Tình trạng phản hồi"] == "Chưa phản hồi" and v2["Ngày phản hồi"] == "" and
              v2["Số ngày phản hồi"] == "", "ca chưa phản hồi để trống ngày phản hồi")
        revs = {x["id"]: x["rev"] for x in data["items"]}
        ack = http("POST", "/hotline/sync", {"done": [{"id": c1, "rev": revs[c1], "stt": 63},
                                                      {"id": c2, "rev": revs[c2], "stt": 64}]}).json()
        check(sorted(ack["acked"]) == sorted([c1, c2]) and ack["remaining"] == 1, "báo đã ghi -> chỉ còn 1 ca")
        check(http("POST", "/hotline/sync", {"x": 1}).status_code == 400, "body sai -> 400")

        print("4. Cập nhật ca -> ghi lại vào Sheet")
        u = await call(c, "update_hotline_case", case_id=c2, response_zalo_id=mrk_qr, cause="Đang xác minh, chờ QR")
        check(u["response_days"] == 1 and set(u["changed"]) == {"cause", "first_response_at"},
              "phản hồi sau 1 ngày, ghi nhận các trường đổi")
        u = await call(c, "update_hotline_case", case_id=c1, response_zalo_id=mrk_qac)
        check(u["responder"] == "Tuấn Anh" and not u["changed"], "tin phản hồi muộn hơn không thay phản hồi đầu tiên")
        try:
            await call(c, "update_hotline_case", case_id=c2, issue="  ")
            raise AssertionError("lẽ ra phải lỗi")
        except ToolError:
            check(True, "không cho xoá trống nội dung vấn đề")
        data = http("GET", "/hotline/sync").json()
        item = next(x for x in data["items"] if x["id"] == c2)
        check({x["id"] for x in data["items"]} == {c2, c3} and item["stt"] == 64
              and item["values"]["Ngày phản hồi"] == "2026-12-18", "ca vừa sửa chờ ghi lại, kèm STT đã có")
        # Ca bị sửa tiếp trong lúc Apps Script đang ghi -> báo rev cũ không xoá trạng thái chờ ghi
        old_rev = item["rev"]
        await call(c, "update_hotline_case", case_id=c2, note="Thu hồi về QAC 19/12", closed=True)
        http("POST", "/hotline/sync", {"done": [{"id": c2, "rev": old_rev, "stt": 64}]})
        pend = await call(c, "list_hotline_cases", status="unsynced")
        check(c2 in {x["id"] for x in pend["items"]}, "sửa trong lúc đồng bộ -> vẫn chờ ghi bản mới")
        check((await call(c, "list_hotline_cases", status="closed"))["items"][0]["id"] == c2, "đóng ca")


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
