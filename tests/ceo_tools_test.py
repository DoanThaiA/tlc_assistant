"""Phần điều hành của CEO: lịch họp, sổ CEO, khách hàng, dòng tiền, rủi ro, câu hỏi cho bộ não mô phỏng, API, và dữ liệu mẫu có khớp nhau.

Chạy:  uv run python tests/ceo_tools_test.py
"""

from __future__ import annotations

import asyncio
import base64
import io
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

from email_report_mcp import clock, db, export, hotline, ocr, tasks, zalo  # noqa: E402
from email_report_mcp.assistant import dossier, engine, offline, prompt, store, toolbox  # noqa: E402
from email_report_mcp.assistant.toolbox import Context  # noqa: E402
from email_report_mcp.ceo import cash, customers, files, goal, insights, journal, meetings  # noqa: E402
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
    check("CEO ĐÃ DẶN" not in prompt.build(True), "chỉ dẫn không có mục dặn dò khi sổ trống")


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


def test_goal() -> None:
    print("Tìm theo ô Cần chốt")
    check(goal.split("Miền Trung giảm: chốt cách giữ khách. Lịch thu hồi SunEye.\n- Trả 1,27 tỷ; 2) Ngày giao") ==
          ["Miền Trung giảm: chốt cách giữ khách", "Lịch thu hồi SunEye", "Trả 1,27 tỷ", "Ngày giao"], "tách ý theo câu, dòng; số 1,27 không bị cắt")
    check(goal.split("Có thu hồi 1.200 bộ không, ai báo NPP, văn bản của Minh Phát") == ["Có thu hồi 1.200 bộ không", "ai báo NPP", "văn bản của Minh Phát"]
          and len(goal.split("Hợp đồng khung: sản lượng, giá, lịch trả")) == 1, "dấu phẩy chỉ tách khi vế nào cũng đủ ý")
    check(goal.terms("chờ Minh Phát trả lời") == ["minh phat", "phat tra", "tra loi"] and goal.terms("của mình") == [], "tên Minh Phát được giữ, từ 'mình' bị bỏ")
    find = lambda text: goal.search({"id": 0, "title": "Thử", "goal": text})  # noqa: E731
    p = find("Có thu hồi 1.200 bộ SunEye không")[0]
    check(len({x["kind"] for x in p["items"]}) >= 2 and all("thu hồi" in x["text"].lower() for x in p["items"]), "ra đúng nguồn nói về việc thu hồi")
    blank = find("Mua máy bay trực thăng Bell 505")[0]
    check(not blank["items"] and not blank["numbers"], "không có dữ liệu thì để trống, không gán bừa")
    check(find("Miền Trung giảm")[0]["numbers"][0]["name"] == "Doanh thu Miền Trung", "nhắc vùng nào lấy số vùng đó")
    check(find("dòng tiền tháng tới")[0]["numbers"][0]["value"] == 2_500_000_000, "hỏi dòng tiền thì có ngày tiền thấp nhất")
    check(find("nang han muc no cho An Khanh")[0]["items"][0]["kind"] == "email", "gõ không dấu vẫn tìm được")
    for odd in ('"', "* OR NEAR(", "%_'; --", "🙂", "a" * 1900):
        goal.search({"id": 0, "title": odd, "goal": odd})
    check(True, "ký tự lạ không làm hỏng câu tìm")
    m = next(m for m in meetings.listing("2026-12-28", "2027-01-08") if m["title"].startswith("Phỏng vấn"))
    check(any(x["kind"] == "email" and "chuyền 2" in x["text"] for x in meetings.prep(m["id"])["points"][0]["items"]), "ô trống thì tìm theo tên cuộc họp")


async def test_files() -> None:
    print("Tài liệu đính kèm")
    b64 = lambda s: base64.b64encode(s if isinstance(s, bytes) else s.encode()).decode()  # noqa: E731
    m = next(m for m in meetings.listing("2026-12-28", "2027-01-08") if "Thành Công" in m["title"])
    f = files.listing(m["id"])[0]
    check(f["status"] == "ok" and "1270000000" in files.get(f["id"])["text"].replace(".", ""), "file mẫu đọc được, tổng khớp 1,27 tỷ")
    nums = [int(x) for x in re.findall(r"\b(\d{9})\b", files.get(f["id"])["text"])]
    check(sum(nums[:3]) == sum(nums[3:]) == 1_270_000_000, "các hoá đơn và ba đợt trả đều cộng đúng 1,27 tỷ")
    first = meetings.prep(m["id"])["points"][0]["items"]
    check(first[0]["kind"] == "file" and "400.000.000" in first[0]["text"] and any(x["kind"] == "zalo" for x in first), "tài liệu đứng đầu, số dễ đọc, không lấn mất tin Zalo")
    new = meetings.save({"title": "Chọn nhà thầu mái xưởng", "start_at": "2027-01-06T09:00:00+07:00", "goal": "Đơn giá tôn chống nóng của Hoà Bình"}, CEO)
    check(not meetings.prep(new["id"])["points"][0]["items"], "chưa có tài liệu thì chưa thấy gì")
    a = files.add(new["id"], {"name": "C:\\bao gia\\Hoà Bình.txt", "data": b64("Báo giá\nĐơn giá tôn chống nóng: 185.000 đồng/m2\nBảo hành 10 năm")}, CEO)
    item = meetings.prep(new["id"])["points"][0]["items"][0]
    check(a["name"] == "Hoà Bình.txt" and item["kind"] == "file" and "185.000" in item["text"], "đính kèm xong thì trích đúng dòng đơn giá, bỏ đường dẫn")
    check("đã có file" in fails(files.add, new["id"], {"name": "Hoà Bình.txt", "data": b64("x")}) and "trống" in fails(files.add, new["id"], {"name": "a.txt", "data": ""})
          and "không hợp lệ" in fails(files.add, new["id"], {"name": "a.txt", "data": "@@"}) and "quá lớn" in fails(files.add, new["id"], {"name": "a.txt", "data": b64(b"x" * (files.MAX_BYTES + 1))})
          and "Không có cuộc họp" in fails(files.add, 9999, {"name": "a.txt", "data": b64("x")}), "trùng tên, trống, hỏng, quá lớn, sai cuộc họp đều bị từ chối")
    big = files.add(new["id"], {"name": "dai.txt", "data": b64("Điều khoản hợp đồng. " * 3000)}, CEO)
    odd = files.add(new["id"], {"name": "ban-ve.dwg", "data": b64(b"AC1032\x00\x01")}, CEO)
    check(odd["status"] == "unsupported" and odd["note"] and files.content(odd["id"]) == ("ban-ve.dwg", b"AC1032\x00\x01"), "file không đọc được vẫn giữ, nói rõ lý do")
    tools = await toolbox.tools()
    r = await toolbox.run(tools["prepare_meeting"], {"meeting_id": new["id"]}, Context(CEO))
    got = {x["name"]: x for x in r.data["files"]}
    check("185.000" in got["Hoà Bình.txt"]["text"] and got["dai.txt"]["next_offset"] and len(r.text()) < toolbox.MAX_RESULT_CHARS, "trợ lý nhận chữ trong tài liệu, vừa một lần đọc")
    seen, at = got["dai.txt"]["text"], got["dai.txt"]["next_offset"]
    while at:
        part = (await toolbox.run(tools["read_meeting_file"], {"file_id": big["id"], "offset": at}, Context(CEO))).data
        seen, at = seen + part["text"], part["next_offset"]
    check(seen == files.get(big["id"])["text"], "tài liệu dài đọc tiếp được tới hết, không sót")
    r = await toolbox.run(tools["read_meeting_file"], {"file_id": big["id"]}, Context(CEO, private=False))
    check(r.is_error, "tài liệu họp không đưa ra nhóm Zalo")
    settings.ocr_api_key, real, ocr.ocr_file = "thu", ocr.ocr_file, lambda name, mime, data: ("Đơn giá tôn chống nóng loại B: 172.000 đồng", None)
    try:
        img = files.add(new["id"], {"name": "chup.png", "mime_type": "image/png", "data": b64(b"\x89PNG\r\n\x1a\n" + b"0" * 20000)}, CEO)
        check(img["status"] == "ocr_pending" and ocr._process_meeting() and "172.000" in files.get(img["id"])["text"] and not ocr._process_meeting(), "ảnh chờ OCR, đọc xong thì có chữ")
        ocr.ocr_file = lambda *_: (_ for _ in ()).throw(RuntimeError("mạng lỗi"))
        img = files.add(new["id"], {"name": "hong.png", "mime_type": "image/png", "data": b64(b"\x89PNG\r\n\x1a\n" + b"1" * 20000)}, CEO)
        for _ in range(ocr.MAX_TRIES):
            ocr._process_meeting()
            with db.connect() as conn:
                conn.execute("UPDATE ceo_meeting_files SET next_try_at=? WHERE status='ocr_pending'", (db._now(),))
        check(files.get(img["id"])["status"] == "error" and "mạng lỗi" in files.get(img["id"])["note"], "OCR lỗi mãi thì dừng, ghi lý do")
    finally:
        settings.ocr_api_key, ocr.ocr_file = "", real
    meetings.remove(new["id"])
    check(files.get(a["id"]) is None, "xoá cuộc họp thì xoá luôn tài liệu")


def _read(fmt: str, data: bytes) -> str:
    if fmt == "pdf":
        from pypdf import PdfReader
        return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages)
    from docx import Document
    d = Document(io.BytesIO(data))
    return "\n".join([p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells])


def test_export() -> None:
    print("Xuất Word, PDF")
    formats = ["docx"] + (["pdf"] if export.fonts() else [])
    text = ("### Số liệu\n| Vùng | Doanh thu |\n|---|---:|\n| Miền Trung | 5,57 tỷ |\n\n- Nợ **quá hạn** [Đỗ Minh Phương, 22/12](email:708)\n1. Việc `một`\n\n"
            "Xem [Mở trang](page:tasks) [NPP Thành Công](customer:1) và [web](https://a.example/x)")
    for fmt in formats:
        name, _, data = export.render(fmt, "Báo cáo: tháng 12/2026", text)
        got = " ".join(_read(fmt, data).split())
        check(name == f"Báo cáo - tháng 12 -2026.{fmt}" and all(x in got for x in ("Báo cáo: tháng 12/2026", "Miền Trung", "5,57 tỷ", "Nợ quá hạn (Đỗ Minh Phương, 22/12)", "1. Việc một"
              if fmt == "pdf" else "Việc một", "NPP Thành Công và web (https://a.example/x)")), f"{fmt}: tiếng Việt, bảng, danh sách đọc lại đủ")
        check(not re.search(r"\*\*|email:|page:|customer:|###|Mở trang", got), f"{fmt}: không sót ký hiệu và liên kết nội bộ")
        odd = "THÔNG BÁO\n\x00\x0b" + "x" * 900 + " 😀 → ✓\n|" + "a|" * 14 + "\n|" + "-|" * 14 + "\n|" + "dài dài|" * 9 + "\n| lệch cột |\n" + "Dòng.\n" * 300
        got = _read(fmt, export.render(fmt, "Tên khác", odd)[2])
        check(got.count("THÔNG BÁO") == 1 and "Tên khác" not in got and got.count("Dòng.") == 300, f"{fmt}: chữ lạ, bảng rộng, nhiều trang; tiêu đề có sẵn không in hai lần")
    check("trống" in fails(export.render, "docx", "a", " \n") and "Định dạng" in fails(export.render, "exe", "a", "b") and "dài quá" in fails(export.render, "docx", "a", "b" * 200_001),
          "văn bản trống, định dạng lạ, quá dài bị từ chối")
    m = next(x for x in meetings.listing("2026-12-29", "2027-01-08") if "Thành Công" in x["title"])
    title, body = dossier.export(m["id"])
    check(title.startswith("Hồ sơ họp:") and "Doi-chieu-cong-no" in body and "Người dự:" in body and "ký tự đã đọc" not in body, "hồ sơ họp có người dự, bằng chứng, tài liệu")
    old = next(x for x in meetings.listing("2026-12-01", "2026-12-20") if "Hoàng Quang" in x["title"])
    check(dossier.export(old["id"])[0].startswith("Biên bản họp:") and "giữ giá" in dossier.export(old["id"])[1], "họp xong thì xuất biên bản")
    check(dossier._amount(104234.0, "bộ đèn") == "104.234 bộ đèn" and dossier._amount(1.28, "%") == "1,28 %", "số trong hồ sơ viết đúng kiểu Việt")


def test_demo_data() -> None:
    print("Dữ liệu demo đủ cho từng trang")
    with db.connect() as conn:
        n = lambda q: conn.execute(q).fetchone()[0]  # noqa: E731
        check(n("SELECT COUNT(*) FROM zalo_messages") >= 140 and n("SELECT COUNT(*) FROM zalo_messages WHERE sent_at > '2026-12-28T10:20:00+07:00'") == 0, "đủ tin Zalo, không có tin ở tương lai")
        check(n("SELECT MIN(c) FROM (SELECT COUNT(m.id) c FROM zalo_conversations z LEFT JOIN zalo_messages m ON m.conversation_id=z.id GROUP BY z.id)") >= 3, "hội thoại nào cũng có tin")
        check(n("SELECT COUNT(*) FROM work_tasks WHERE type='cho_phan_hoi'") == 5 and n("SELECT COUNT(*) FROM hotline_cases") == 15, "việc chờ phản hồi, ca Hotline")
    with_files = {f["name"]: f for m in meetings.listing("2026-12-28", "2027-01-08") for f in meetings.get(m["id"])["files"]}
    check(len(with_files) == 8 and all(f["status"] == "ok" and f["chars"] > 200 for f in with_files.values()), "tám cuộc họp có tài liệu đọc được")
    recall = files.get(with_files["Phuong-an-thu-hoi-SunEye-L2211.docx"]["id"])["text"]
    parts = [int(re.search(rf"{who} \| ([\d.]+)", recall)[1].replace(".", "")) for who in ("Thành Công", "Hải Đăng", "Tây Đô", "Phú Khánh", "khác")]
    check(sum(parts) == 1200 and "186 triệu" in recall, "số bộ thu hồi cộng đúng 1.200")


def test_journal() -> None:
    print("Sổ CEO")
    due = journal.listing(due_review=True)
    check(due["items"] and all(i["review_at"] <= "2026-12-28" and not i["rating"] for i in due["items"]), "chỉ nhắc quyết định tới ngày nhìn lại")
    t = next(x for x in tasks.list_tasks(type_="sep_can_lam", limit=20)["tasks"] if "triển lãm" in x["title"])
    first, again = (journal.from_task(tasks.get_task(t["id"]), "Đồng ý", CEO) for _ in range(2))
    check(first and "triển lãm" in first["title"] and again is None, "việc đã duyệt tự vào sổ, đúng một lần")
    journal.save({"kind": "remember", "title": "Luôn nêu tên khách trước số tiền"}, CEO)
    check("Luôn nêu tên khách trước số tiền" in prompt.build(True), "điều CEO dặn được đưa vào chỉ dẫn")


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
    th, turn = await engine.ask(None, CEO, q, private=True)
    async for _ in turn.watch():
        pass
    items = store.items(th["id"])
    return " ".join(i["text"] for i in items if i["kind"] == "text"), items


async def test_questions() -> None:
    print("Hỏi bộ não mô phỏng")
    for q, *want in [("Lịch hôm nay của tôi có gì?", "Chốt phương án chip"), ("Chuẩn bị cuộc họp với NPP Thành Công", "1,27 tỷ", "Cần chốt", "### Lịch trả 1,27 tỷ", "Doi-chieu-cong-no-Thanh-Cong.xlsx"),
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
            made = c.post("/api/meetings", json={"title": "Có tài liệu", "start_at": f"{date.today() + timedelta(days=90)}T09:00"}).json()
            up = c.post(f"/api/meetings/{made['id']}/files", json={"name": 'báo "giá".html', "data": base64.b64encode(b"<script>1</script><p>12 trieu</p>").decode()})
            f = f"/api/meetings/files/{up.json().get('id')}"
            down = c.get(f + "/download")
            check(up.status_code == 201 and c.get(f"/api/meetings/{made['id']}").json()["files"][0]["name"] == 'báo "giá".html' and "12 trieu" in c.get(f).json()["text"],
                  "đính kèm và đọc chữ qua API")
            check(down.content.startswith(b"<script>") and down.headers["content-type"] == "application/octet-stream" and down.headers["content-disposition"].startswith("attachment;"),
                  "tải về đúng file gốc, trình duyệt không mở tại chỗ")
            check([c.delete(f).status_code, c.get(f).status_code, c.get(f + "/download").status_code, c.post("/api/meetings/99999/files", json={}).status_code] == [200, 404, 404, 404],
                  "xoá tài liệu; sai mã thì 404")
            got = c.get(f"/api/meetings/{made['id']}/export?format=docx")
            sent = c.post("/api/assistant/export", json={"format": "docx", "title": "Thông báo", "text": "Nghỉ Tết"})
            check(all(r.status_code == 200 and r.content[:2] == b"PK" and r.headers["content-disposition"].startswith("attachment;") for r in (got, sent)) and "Nghỉ Tết" in _read("docx", sent.content),
                  "tải hồ sơ họp và văn bản qua API")
            check([c.get("/api/meetings/99999/export").status_code, c.get(f"/api/meetings/{made['id']}/export?format=exe").status_code, c.post("/api/assistant/export", json={}).status_code]
                  == [404, 400, 400], "xuất file: sai mã, sai định dạng, thiếu nội dung")
            c.delete(f"/api/meetings/{made['id']}")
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
    test_goal()
    test_demo_data()
    asyncio.run(test_files())
    test_export()
    test_journal()
    test_api()
    print("\nTẤT CẢ ĐẠT")


if __name__ == "__main__":
    main()
