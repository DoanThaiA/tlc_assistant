"""Phần điều hành của CEO: lịch họp, sổ CEO, khách hàng, dòng tiền, rủi ro, câu hỏi cho bộ não mô phỏng, API, và dữ liệu mẫu có khớp nhau.

Chạy:  uv run python tests/ceo_tools_test.py
"""

from __future__ import annotations

import asyncio
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
TMP = Path(tempfile.mkdtemp())
os.environ.update(DB_PATH=str(TMP / "c.db"), MCP_API_KEYS="", ADMIN_PASSWORD="", TASK_SCHEDULER="0", LLM_PROVIDER="offline",
                  ROUTINE_WEBHOOK_URL="", OCR_SPACE_API_KEY="", ANTHROPIC_API_KEY="", PYTHONUTF8="1")

import httpx2 as httpx  # noqa: E402

from email_report_mcp import clock, db, hotline, tasks, zalo  # noqa: E402
from email_report_mcp.assistant import engine, offline, prompt, store, toolbox  # noqa: E402
from email_report_mcp.assistant.toolbox import Context  # noqa: E402
from email_report_mcp.ceo import cash, customers, insights, journal, meetings  # noqa: E402
from email_report_mcp.config import settings  # noqa: E402
from email_report_mcp.demo import seed, timeline  # noqa: E402

PORT = 8793
CEO = "Nguyễn Minh Khang"
TZ = ZoneInfo("Asia/Ho_Chi_Minh")
NOW = datetime(2026, 12, 28, 10, 20, tzinfo=TZ)      # thứ Hai, đang trong giờ làm việc; 01/01 là ngày nghỉ


def check(cond: object, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)
    print("  ✓", msg)


def fails(fn, *args) -> str:
    try:
        fn(*args)
    except (ValueError, db.Conflict) as e:
        return str(e)
    raise AssertionError(f"phải báo lỗi: {fn.__name__}{args}")


def test_empty() -> None:
    print("Chưa nhập gì")
    db.init_db()
    check(not cash.forecast()["ready"] and not insights.forecast()["ready"], "chưa có số liệu thì nói chưa có")
    check(insights.risks()["risks"] == [] and meetings.listing() == [] and customers.listing()["customers"] == [], "các trang trống, không lỗi")
    check("CEO ĐÃ DẶN" not in prompt.build(), "chỉ dẫn không có mục dặn dò khi sổ trống")


def test_meetings() -> None:
    print("Lịch họp")
    rows = {m["title"]: m for m in meetings.listing("2026-12-28", "2027-01-08")}
    a, b = rows["Làm việc với NPP Thành Công về công nợ"], rows["Duyệt mẫu đèn đường SunRoad"]
    check(a["clash"] and b["clash"] and not rows["Họp giao ban"]["clash"], "chỉ hai cuộc trùng giờ bị đánh dấu")
    check(a["customer"] == "NPP Thành Công", "tên khách trong tiêu đề tự gắn vào hồ sơ khách")
    slots = meetings.free_slots(5, 60)
    days = {s["day"] for s in slots}
    check("2027-01-01" not in days and "2027-01-02" not in days and "2027-01-04" in days, "giờ trống bỏ qua ngày lễ và cuối tuần")
    check(all(s["from"] >= "10:30" for s in slots if s["day"] == "2026-12-28"), "hôm nay chỉ đề xuất giờ chưa qua")
    m = meetings.save({"title": "Gặp Sao Mai lần hai", "start_at": "2026-12-28T10:45:00+07:00", "minutes": 30, "remind_minutes": 30, "place": "Quán Nắng"}, CEO)
    ceo = next(c for c in zalo.list_conversations() if c["name"] == CEO)
    with db.connect() as conn:
        first, again = meetings.remind(conn, NOW, ceo), meetings.remind(conn, NOW, ceo)
        text = conn.execute("SELECT text FROM zalo_outbox ORDER BY id DESC LIMIT 1").fetchone()[0]
    check(first >= 1 and again == 0 and "Gặp Sao Mai lần hai" in text and "Quán Nắng" in text, "nhắc trước giờ họp đúng một lần")
    check("chưa diễn ra" in fails(meetings.finish, m["id"], "x"), "họp chưa diễn ra thì chưa ghi biên bản được")
    p = meetings.prep(a["id"])
    check(p["customer"]["level"] == "red" and p["to_decide"] and {x["name"] for x in p["people"]} == {"Phạm Văn Long", "Đỗ Minh Phương"},
          "hồ sơ trước họp có tình trạng khách, việc phải chốt, việc người dự đang giữ")


def test_journal() -> None:
    print("Sổ CEO")
    due = journal.listing(due_review=True)
    check(due["items"] and all(i["review_at"] <= "2026-12-28" and not i["rating"] for i in due["items"]), "chỉ nhắc quyết định tới ngày nhìn lại")
    t = next(x for x in tasks.list_tasks(type_="sep_can_lam", limit=20)["tasks"] if "triển lãm" in x["title"])
    first, again = (journal.from_task(tasks.get_task(t["id"]), "Đồng ý", CEO) for _ in range(2))
    check(first and "triển lãm" in first["title"] and again is None, "việc đã duyệt tự vào sổ, đúng một lần")
    journal.save({"kind": "remember", "title": "Luôn nêu tên khách trước số tiền"}, CEO)
    check("Luôn nêu tên khách trước số tiền" in prompt.build(), "điều CEO dặn được đưa vào chỉ dẫn")


def test_customers() -> None:
    print("Khách hàng")
    all_ = customers.listing()
    by = {c["name"]: c for c in all_["customers"]}
    check(by["NPP Thành Công"]["level"] == "red" and all_["customers"][0]["level"] == "red", "khách nặng nhất đứng đầu")
    check(by["NPP Đồng Khởi"]["level"] == "green" and by["NPP Quảng Thịnh"]["level"] == "amber", "trễ dưới một tuần chưa báo động, trên một tuần thì có")
    quiet = {c["name"] for c in customers.listing(quiet_days=customers.QUIET_DAYS)["customers"]}
    check(quiet == {"NPP Vĩnh Hưng", "NPP Tràng An"}, "đúng hai khách im lặng lâu")
    check([c["name"] for c in customers.mentioned("Chúc mừng thành công của đội")] == [], "'thành công' viết thường không phải khách Thành Công")
    check("Đã có khách hàng" in fails(customers.save, {"name": "NPP Thành Công"}, by["NPP Hải Đăng"]["id"]), "không đổi tên đè lên khách khác")
    check(by["NPP Gia Định"]["recent"].startswith("NPP Gia Định"), "tin mới nhất là tin nói riêng về khách đó")


def test_cash() -> None:
    print("Dòng tiền")
    f = cash.forecast(28)
    check(f["base"]["low"] == {"day": "2027-01-04", "amount": 2_500_000_000} and f["base"]["below_from"] == "2027-01-04", "thấp nhất 2,5 tỷ ngày 04/01")
    check(f["cautious"]["low"]["amount"] == 2_100_000_000, "bỏ khoản chưa chắc thì còn 2,1 tỷ")
    item = next(i for i in f["items"] if i["label"].startswith("Minh Phát"))
    w = cash.forecast(28, [{"item_id": item["id"], "day": "2027-01-18"}])["what_if"]
    check(w["low"]["amount"] == 3_200_000_000 and w["below_from"] is None, "giãn khoản Minh Phát thì giữ được mức an toàn")
    check(cash.forecast(28)["base"]["low"]["amount"] == 2_500_000_000, "thử giả định không đổi kế hoạch thật")
    check("lớn hơn 0" in fails(cash.save, {"label": "x", "day": "2027-01-05", "kind": "in", "amount": 0}), "không nhận khoản 0 đồng")


def test_story() -> None:
    print("Dữ liệu mẫu khớp nhau")
    with db.connect() as conn:
        body = lambda like: conn.execute("SELECT body_text FROM reports WHERE subject LIKE ? ORDER BY id LIMIT 1", (like,)).fetchone()[0]  # noqa: E731
        debt, plan, dates, hot = body("Công nợ quá hạn: NPP%"), body("Kế hoạch dòng tiền%"), body("Lịch thu tiền%"), body("Hotline: tăng%")
        days = {r[0] for r in conn.execute("SELECT DISTINCT report_date FROM reports WHERE category='bao_cao_ngay'")}
        quote = conn.execute("SELECT id FROM reports WHERE subject LIKE 'Re: Báo giá chiếu sáng%'").fetchone()[0]
        cash_day = {r[0]: r[1] for r in conn.execute("SELECT day, SUM(value) FROM business_metrics WHERE code='thu_tien' GROUP BY day")}
    owed = sum(c["debt_overdue"] or 0 for c in customers.listing()["customers"])
    check("2,94 tỷ" in debt and owed == 2_940_000_000, "tổng nợ quá hạn: email bằng cộng từ hồ sơ khách")
    rows = [i for i in cash.items() if i["day"] <= "2027-01-04"]
    into, out = (sum(i["amount"] for i in rows if i["kind"] == k) for k in ("in", "out"))
    check((into, out) == (6_100_000_000, 10_000_000_000) and "6,1 tỷ" in plan and "10 tỷ" in plan and "6,1 tỷ" in dates, "kế hoạch dòng tiền bằng email kế toán và lịch thu")
    week = sum(v for d, v in cash_day.items() if "2026-12-21" <= d <= "2026-12-25")
    check(abs(week - into) / into < 0.15, "tiền dự kiến thu cùng cỡ với số đang thu mỗi tuần")
    lines = [[int(re.sub(r"\D", "", c) or 0) for c in line.split("|")[1:]] for line in db.get_report(quote)["attachments"][0]["text"].splitlines()[1:]]
    check(all(n * price == total for n, price, total in lines[:3]) and sum(r[2] for r in lines[:-1]) == lines[-1][2] == 4_860_000_000,
          "báo giá Đại Phúc cộng đúng 4,86 tỷ")
    cases = [c for c in hotline.list_cases(limit=100)["items"] if "L2211" in c["issue"] and c["received_at"][:10] <= "2026-12-22"]
    check(len(cases) == 4 and "4 ca" in hot and sum(int(re.search(r"(\d+) (đèn|bộ)", c["issue"])[1]) for c in cases) == 32, "số ca và số đèn lỗi: email bằng sổ Hotline")
    check(all(date.fromisoformat(d).isoweekday() < 6 for d in days), "báo cáo ngày chỉ có ở ngày làm việc")
    top = {c["name"]: c["monthly_sales"] for c in customers.listing()["customers"] if c["region"] == "Miền Trung" and c["monthly_sales"]}
    region = next(r["projected"] for r in insights.forecast()["by_dim"] if r["dim"] == "Miền Trung")
    check(sum(top.values()) < region, "doanh số các khách miền Trung không vượt doanh thu cả vùng")


async def _ask(q: str) -> tuple[str, list[dict]]:
    th, turn = await engine.ask(None, CEO, q)
    async for _ in turn.watch():
        pass
    items = store.items(th["id"])
    return " ".join(i["text"] for i in items if i["kind"] == "text"), items


async def test_questions() -> None:
    print("Hỏi bộ não mô phỏng")
    for q, *want in [("Lịch hôm nay của tôi có gì?", "Chốt phương án chip"), ("Chuẩn bị cuộc họp với NPP Thành Công", "1,27 tỷ", "Cần chốt"),
                     ("Tuần này ai phải trả tiền cho mình?", "NPP Gia Định", "chưa chắc", "quá hạn"), ("Công nợ quá hạn đang nằm ở ai?", "**2,94 tỷ**", "NPP Thành Công: 1,27 tỷ"),
                     ("Báo cáo kinh doanh tuần trước", "Tuần 21/12 - 26/12: doanh thu", "nợ quá hạn 2,94 tỷ"), ("Nếu giãn khoản Minh Phát 2 tuần thì sao?", "3,20 tỷ"),
                     ("Khách nào lâu rồi chưa liên hệ?", "NPP Vĩnh Hưng", "NPP Tràng An"), ("Ai đang quá tải việc?", "Ngô Quang Huy"),
                     ("Rủi ro lớn nhất hiện nay là gì?", "Tiền mặt xuống dưới mức an toàn"), ("Quyết định nào tới lúc nhìn lại?", "Hoàng Quang"),
                     ("Tháng này có đạt mục tiêu doanh thu không?", "mục tiêu")]:
        text, _ = await _ask(q)
        check(all(w in text for w in want), f"{q}")
    _, items = await _ask("Đặt họp với Mai lúc 15h ngày mai về chuỗi Nhà Xanh")
    card = next(i for i in items if i["kind"] == "action")
    check(card["status"] == "pending" and not [m for m in meetings.listing("2026-12-29", "2026-12-29") if "Mai" in m["title"]], "đặt lịch phải chờ duyệt")
    tools = await toolbox.tools()
    r = await toolbox.run(tools["get_cash_forecast"], {}, Context(CEO, private=False))
    check(r.is_error and "tỷ" not in r.text(), "số dư tiền không đưa ra nhóm Zalo")


def test_api() -> None:
    print("API")
    with sqlite3.connect(TMP / "c.db") as src, sqlite3.connect(TMP / "demo.db") as dst:
        src.backup(dst)
    env = {**os.environ, "DEMO_DB_PATH": str(TMP / "demo.db"), "DB_PATH": str(TMP / "that.db")}
    proc = subprocess.Popen([sys.executable, "-c", f"import sys; sys.argv=['x','demo','--port','{PORT}']; from email_report_mcp import main; main()"],
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{PORT}", timeout=20) as c:
            for _ in range(160):
                try:
                    c.get("/api/me")
                    break
                except httpx.TransportError:
                    time.sleep(0.25)
            for path, key in (("/api/meetings", "meetings"), ("/api/journal", "items"), ("/api/customers", "customers"), ("/api/cash", "forecast"),
                              ("/api/insights", "risks"), ("/api/meetings/slots", "slots")):
                r = c.get(path)
                check(r.status_code == 200 and r.json()[key], f"GET {path}")
            for path, new, change, field in (
                    ("/api/meetings", {"title": "Thử", "start_at": f"{date.today() + timedelta(days=90)}T09:00", "minutes": 30}, {"title": "Thử lại"}, "title"),
                    ("/api/journal", {"kind": "note", "title": "Thử"}, {"title": "Thử lại"}, "title"),
                    ("/api/customers", {"name": "NPP Thử"}, {"name": "NPP Thử lại"}, "name"),
                    ("/api/cash/items", {"label": "Thử", "day": "2030-01-08", "kind": "in", "amount": 5e6}, {"label": "Thử lại"}, "label")):
                made = c.post(path, json=new)
                check(made.status_code == 201, f"thêm {path} {made.text[:120] if made.status_code != 201 else ''}")
                one = f"{path}/{made.json()['id']}"
                changed = c.put(one, json=change)
                gone = c.delete(one)
                check((made.status_code, changed.status_code, gone.status_code) == (201, 200, 200) and changed.json()[field] == change[field],
                      f"thêm, sửa, xoá {path}")
                check(c.delete(one).status_code == 404, f"xoá lần hai {path} -> 404")
            check(c.post("/api/customers", json={"name": "NPP Thành Công"}).status_code == 400, "thêm khách trùng tên bị từ chối")
            check(c.post("/api/meetings", json={"title": "Thiếu giờ"}).status_code == 400, "đặt lịch thiếu giờ bị từ chối")
            check(c.post("/api/cash/try", json={"days": 28, "changes": [{"kind": "out", "label": "Mua máy", "amount": 1e9, "day": "2030-01-01"}]}).json()["what_if"],
                  "thử giả định qua API")
    finally:
        proc.terminate()
        proc.wait(10)


def main() -> None:
    clock.freeze(NOW)
    settings.holidays = list(timeline.HOLIDAYS)
    offline.OfflineProvider.__init__.__defaults__ = (0,)
    test_empty()
    seed.seed()
    test_story()
    test_customers()
    test_cash()
    asyncio.run(test_questions())
    test_meetings()
    test_journal()
    test_api()
    print("\nTẤT CẢ ĐẠT")


if __name__ == "__main__":
    main()
