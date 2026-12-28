"""Kiểm thử email / tin Zalo QUAN TRỌNG, lọc theo giờ (since / until), chấm tin Zalo do extension lưu nguyên văn.

Gọi thẳng các hàm (không cần chạy server).
Chạy:  uv run python tests/importance_test.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
os.environ["DB_PATH"] = str(Path(tempfile.mkdtemp()) / "imp.db")
os.environ["TIMEZONE"] = "Asia/Ho_Chi_Minh"
os.environ.setdefault("TASK_SCHEDULER", "0")

from email_report_mcp import db, tasks, zalo  # noqa: E402

TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def ago(hours: float) -> str:
    return (datetime.now(TZ) - timedelta(hours=hours)).replace(microsecond=0).isoformat()


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)
    print("  ✓", msg)


def main() -> None:
    db.init_db()
    today = db.today()

    print("parse_moment")
    now = datetime.now(TZ)
    s = datetime.fromisoformat(db.parse_moment("3h"))
    check(abs((now - s).total_seconds() - 3 * 3600) < 60, "'3h' = 3 giờ trước")
    check(abs((now - datetime.fromisoformat(db.parse_moment("2 ngày"))).total_seconds() - 2 * 86400) < 60,
          "'2 ngày' = 2 ngày trước")
    check(db.parse_moment("2026-12-09") == "2026-12-09T00:00:00+07:00", "ngày -> 00:00 giờ VN")
    check(db.parse_moment("2026-12-09T08:00") == "2026-12-09T08:00:00+07:00", "giờ thiếu múi giờ = giờ VN")
    check(db.parse_moment("2026-12-09T01:00:00Z") == "2026-12-09T08:00:00+07:00", "đổi UTC sang giờ VN")
    check(db.parse_moment("hom nay") == f"{today}T00:00:00+07:00", "'hôm nay' = 0h hôm nay")
    check(db.parse_moment(None) is None and db.parse_moment("") is None, "trống = không lọc")
    try:
        db.parse_moment("abc")
        raise AssertionError("phải báo lỗi")
    except ValueError:
        print("  ✓ giá trị sai -> ValueError")

    print("Email quan trọng")
    ids = []
    for i, (hours, subj, body) in enumerate([
        (30, "Báo cáo ngày", "Doanh số bình thường"),
        (5, "Lỗi lô hàng Eyecare", "Lô ốp Eyecare 22w lỗi sơn hàng loạt"),
        (1, "Lịch họp", "Họp giao ban 9h sáng mai"),
    ]):
        rid = db.insert_report({"message_id": f"m{i}", "sender_email": f"a{i}@tlc.vn", "subject": subj,
                                "report_date": ago(hours)[:10], "sent_at": ago(hours), "body_text": body,
                                "status": "pending"})
        ids.append(rid)
    res = db.review([{"id": ids[0], "action": "keep", "category": "bao_cao_ngay", "summary": "Doanh số"},
                     {"id": ids[1], "action": "keep", "category": "khac", "summary": "Lỗi Eyecare",
                      "important": True},
                     {"id": ids[2], "action": "keep", "category": "khac", "summary": "Họp", "important": False}])
    check(res["kept"] == 3, "giữ 3 email")
    check(db.get_report(ids[1])["important"] is True, "email đánh dấu quan trọng")
    check(db.get_report(ids[0])["important"] is False, "email thường không quan trọng")
    dg = db.digest(None, None, important_only=True)
    check([x["id"] for x in dg["important"]] == [ids[1]] and dg["total_matching"] == 1, "digest important_only")
    dg = db.digest(None, None, since="6h")
    check({x["id"] for g in dg["groups"] for x in g["items"]} == {ids[1], ids[2]}, "digest since='6h' bỏ email cũ")
    check(dg["important_total"] == 1 and dg["important"][0]["id"] == ids[1], "digest có danh sách important")
    dg = db.digest(None, None, limit=1)
    check(dg["truncated"] and dg["groups"][0]["items"][0]["id"] == ids[1], "vượt limit giữ email quan trọng")
    att = db.attention_items(None, None)
    check(att["items"][0]["id"] == ids[1], "attention: email quan trọng xếp đầu")
    check(db.search_reports("eyecare", important_only=True)["count"] == 1, "search_reports important_only")
    check(db.search_reports("hop", since="2h")["count"] == 1, "search_reports since")
    check(db.aggregate("category", important_only=True)["total"] == 1, "count_emails important_only")
    full = db.reports_full(None, None, None, 1000, 10, since=ago(2))
    check([r["id"] for r in full["reports"]] == [ids[2]], "reports_full since = ngày giờ ISO")
    check(db.overview()["important"] == 1, "overview đếm email quan trọng")

    print("Zalo: chấm tin extension lưu nguyên văn")
    zalo.upsert_conversation("Ban Lãnh Đạo", kind="group", watch=True)
    tasks.unscanned_messages()  # đặt mốc quét lần đầu: chỉ tin lưu SAU đó mới tính là chưa quét
    sv = zalo.save_messages("Ban Lãnh Đạo", [
        {"sender": "Lê Hùng Trình", "sent_at": ago(20), "text": "Dòng ốp Eyecare lỗi nhiều, 22w chưa thể ra thị trường"},
        {"sender": "Hoàng Dũng", "sent_at": ago(2), "text": "ok anh"},
        {"sender": "Hoa", "sent_at": ago(1), "text": "Đã chốt họp 9h mai", "summary": "Họp 9h mai"},
    ])
    z1, z2, z3 = sv["ids"]
    m = zalo.messages(date_from=ago(48)[:10])
    check(m["unreviewed"] == 2, "đếm 2 tin chưa chấm")
    un = zalo.messages(unreviewed_only=True, date_from=ago(48)[:10])
    check({x["id"] for x in un["messages"]} == {z1, z2}, "unreviewed_only chỉ lấy tin chưa chấm")
    us = tasks.unscanned_messages()
    check(any(x["id"] == z1 and x["reviewed"] is False for x in us["messages"]) and us["importance_rule"],
          "get_unscanned_messages có reviewed + importance_rule")
    r = zalo.classify_messages([
        {"id": z1, "category": "khach_hang", "summary": "Eyecare 22w lỗi sơn, chưa thể bán", "tags": ["eyecare"],
         "important": True},
        {"id": z2, "summary": "Dũng xác nhận", "important": False},
        {"id": 999999, "summary": "x"},
        {"id": z3, "category": "khong_co"},
    ])
    check(r["updated"] == 2 and len(r["errors"]) == 2, "chấm 2 tin, báo lỗi id sai / category sai")
    check(r["unreviewed_remaining"] == 0, "hết tin chưa chấm")
    check(zalo.search("eyecare", important_only=True)["count"] == 1, "tin đã chấm tìm được theo important")
    check(zalo.search("loi son")["count"] == 1, "tìm được theo tóm tắt mới (đã index lại)")
    zd = zalo.digest(since="3h")
    check({x["id"] for c in zd["conversations"] for x in c["items"]} == {z2, z3}, "zalo digest since='3h'")
    zd = zalo.digest(date_from=ago(48)[:10], important_only=True)
    check([x["id"] for x in zd["important"]] == [z1], "zalo digest important_only")
    zd = zalo.digest(date_from=ago(48)[:10], limit=1)
    check(zd["truncated"] and zd["conversations"][0]["items"][0]["id"] == z1, "zalo digest vượt limit giữ tin quan trọng")

    print("Điểm tin tổng hợp")
    b = zalo.briefing(since="1d")
    check([x["id"] for x in b["email"]["important"]] == [ids[1]], "briefing: email.important")
    check(all(a["id"] != ids[1] for a in b["email"]["attention"]), "briefing: attention không lặp email quan trọng")
    check([x["id"] for x in b["zalo"]["important"]] == [z1], "briefing: zalo.important")
    check(b["since"] and b["zalo"]["unreviewed"] == 0, "briefing có since, không còn tin chưa chấm")
    b = zalo.briefing(date_from=today, email_important_only=True)
    check(b["email"]["total"] <= 1, "briefing email_important_only")

    print("Quy tắc làm ngay khi lệnh không có giờ")
    check("LÀM NGAY KHI LỆNH KHÔNG NÊU THỜI GIAN" in tasks.DEFAULT_TASK_RULES, "task_rules có mục làm ngay")

    print("Trình bày tin Zalo từng dòng")
    lt = zalo.layout_text
    check(lt("Dạ anh, em nhận rồi ạ.") == "Dạ anh, em nhận rồi ạ.", "tin ngắn giữ nguyên")
    kept = "Dạ anh:\n- Việc A\n\n\n- Việc B  "
    check(lt(kept) == "Dạ anh:\n- Việc A\n\n- Việc B", "tin đã xuống dòng giữ nguyên, gộp dòng trống thừa")
    t = lt("Dạ anh, tuần 30/11 - 07/12 có: 1. Doanh số GT đạt 6,5 tỷ. 2. Hotline có 3 phản hồi lỗi tại TP. HCM "
           "3. Họp liên phòng ban 03/12. Anh cần thêm gì em gửi ạ.")
    check(t.split("\n") == ["Dạ anh, tuần 30/11 - 07/12 có:", "1. Doanh số GT đạt 6,5 tỷ.",
                            "2. Hotline có 3 phản hồi lỗi tại TP. HCM", "3. Họp liên phòng ban 03/12.",
                            "Anh cần thêm gì em gửi ạ."], "đoạn liền -> từng mục, không cắt khoảng ngày / TP.")
    t = lt("Dạ anh Phúc, em báo: - Email AOP gấp chưa có phản hồi - KPI doanh số chưa có báo cáo mới từ 07/12 "
           "- Không có việc quá hạn. Anh cần thêm gì anh nhắn em ạ.")
    check(len(t.split("\n")) == 5 and t.split("\n")[3] == "- Không có việc quá hạn.", "gạch đầu dòng viết liền")
    s = ("Nhóm \"Ban Lãnh Đạo Họp Tuần - Tháng\" đã nhận lịch 8h30 ngày 11/12 - phòng họp tầng 3, anh Dũng và anh "
         "Hướng tham gia, em sẽ nhắc lại trước 30 phút ạ.")
    check(lt(s) == s, "gạch nối trong câu không bị tách")
    print("OK")


if __name__ == "__main__":
    main()
