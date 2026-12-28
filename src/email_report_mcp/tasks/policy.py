"""Hằng số, chính sách nhắc (giờ yên lặng, trần số tin...) và quy tắc nhận diện việc."""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from datetime import date, datetime, time as dtime, timedelta
from typing import Any

from .. import db, zalo
from ..config import settings
from ..db import nfc


log = logging.getLogger("email_report_mcp.tasks")

TYPES = {
    "giao_viec": "Việc giao cho nhân viên (trợ lý theo dõi, nhắc người làm, báo CEO khi trễ)",
    "sep_can_lam": "Việc CEO cần làm / duyệt / quyết định",
    "cho_phan_hoi": "Đang chờ người khác phản hồi (khách, đối tác, nhân viên)",
    "tro_ly_lam": "Việc giao cho trợ lý (đến giờ trợ lý tự làm rồi gửi kết quả)",
    "nhac_hen": "Nhắc hẹn / lịch (nhắc đúng giờ)",
}

STATUSES = ("open", "in_progress", "done", "cancelled")

ACTIVE = ("open", "in_progress")

PRIORITIES = ("normal", "high")

SOURCES = ("zalo", "email", "ceo", "admin")

WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"]

DEFAULT_POLICY: dict[str, Any] = {
    "enabled": True,                    # tắt = không tự nhắc (vẫn ghi nhận việc, vẫn nhắn hộ theo lệnh)
    "before_minutes": [120],            # nhắc trước hạn bao nhiêu phút (có thể nhiều mốc)
    "morning_of_due": True,             # nhắc buổi sáng ngày đến hạn (khi hạn cách giờ đó >= 2 tiếng)
    "morning_time": "09:00",
    "nhac_hen_before_minutes": 15,      # nhắc hẹn: trước giờ hẹn bao nhiêu phút
    "overdue_after_minutes": 30,        # quá hạn bao lâu mà chưa báo xong thì báo CEO
    "max_reminders": 3,                 # tối đa số lần nhắc mỗi việc
    "quiet_start": "21:00",             # giờ không làm phiền (nhắc rơi vào khoảng này thì dời)
    "quiet_end": "07:30",
    "quiet_weekdays": [7],              # ngày không nhắc tự động: 1 = Thứ Hai ... 7 = Chủ nhật
    "daily_digest_time": "08:00",       # điểm việc buổi sáng gửi CEO (trống = tắt)
    "evening_digest_time": "17:30",     # tổng kết cuối ngày gửi CEO (trống = tắt)
    "max_per_conversation_per_hour": 6,  # trần số tin chủ động mỗi hội thoại mỗi giờ (chống Zalo khoá tài khoản)
    "expire_minutes": 240,              # tin nhắc chưa gửi được sau ngần này phút thì bỏ (máy tắt...)
    "outbox_sender": "extension",       # ai gửi tin trong hàng đợi: extension | claude (Claude in Chrome)
    "ceo_conversation": "",             # hội thoại nhận nhắc của CEO (trống = hội thoại nhắn riêng bật trả lời)
    "commanders": [],                   # thêm người được ra lệnh nhắn hộ / giao việc cho trợ lý (ngoài CEO)
    "scan_interval_minutes": 30,        # có tin Zalo / email mới thì gọi routine quét việc, tối đa 1 lần / N phút (0 = tắt)
}

IMPORTANCE_RULE = (
    "QUAN TRỌNG (important=true) khi tin / email có: sự cố, lỗi sản phẩm hàng loạt, khiếu nại khách / NPP, chậm trễ "
    "giao hàng / tiến độ, vướng mắc cần xử lý, việc GẤP / có hạn gần, cần CEO quyết định / duyệt / ý kiến, rủi ro "
    "tiền (công nợ, thanh toán, hợp đồng), số liệu bất thường (doanh số tụt mạnh, lệch số), nhân sự nghỉ / thiếu đột "
    "xuất, lệnh hoặc chỉ đạo của CEO. KHÔNG quan trọng: chào hỏi, xác nhận 'ok', báo cáo số liệu thường ngày bình "
    "thường, thông báo chung, gửi link họp. summary 1 câu: ai, việc gì, số liệu, hạn, vướng mắc — đủ để CEO hiểu "
    "không cần đọc nguyên văn. tags 1-5: sản phẩm, khách hàng / NPP, dự án, chủ đề (không dấu, gạch nối)."
)

DEFAULT_TASK_RULES = """NHẬN DIỆN VIỆC (tạo bằng save_tasks; mỗi việc 1 mục, ghi rõ nguồn):
- giao_viec: sếp / quản lý giao cho người cụ thể: "Dũng gửi báo giá Hoà Phát trước thứ 6", "nhờ chị Hướng chốt hợp
  đồng", "@Nam check lại đơn 123 nhé". Người làm = assignee (tên như trên Zalo), người giao = assigner.
- sep_can_lam: việc CEO phải làm / duyệt / quyết: "xin anh duyệt đề xuất", "anh ký giúp em hợp đồng", email xin ý
  kiến, hạn ký / thanh toán / gia hạn hợp đồng.
- cho_phan_hoi: CEO (hoặc công ty) đã hỏi / gửi yêu cầu cho khách, đối tác, nhân viên mà chưa ai trả lời; đặt hạn =
  lúc cần nhắc lại (mặc định 2 ngày làm việc sau).
- tro_ly_lam: giao cho chính trợ lý: "@Trợ lý 5h chiều tổng hợp báo cáo gửi anh", "sáng mai gửi nhóm BLĐ lịch họp".
- nhac_hen: lịch / hẹn cần nhắc đúng giờ: "nhắc anh 3h chiều mai họp với ngân hàng", "nhắc Dũng, Hướng lịch giao ban".
KHÔNG phải việc: báo đã xong, thông báo chung không ai phải làm gì, câu hỏi trả lời được ngay, chào hỏi.

HẠN (due_at ISO đầy đủ, tính từ now của start_cycle, giờ Việt Nam; luôn giữ nguyên văn ở due_text):
- "sáng nay/sáng mai" 09:00; "trưa" 12:00; "chiều nay/chiều mai" 17:00; "tối" 20:00; "cuối ngày", "EOD", "trong
  ngày" 17:30; "trước 5h" 17:00; "thứ 6" = thứ Sáu gần nhất sắp tới 17:30; "cuối tuần" = thứ Sáu 17:30; "đầu tuần
  sau" = thứ Hai 09:00; "tuần sau" = thứ Sáu tuần sau 17:30; "cuối tháng" = ngày làm việc cuối tháng 17:30.
- Không có hạn / không chắc: due_at để trống, ghi due_text nếu có. Không bịa hạn.
- Không chắc đây có phải việc, ai làm, hay hạn nào: needs_confirm=true (chưa nhắc cho tới khi CEO xác nhận).

NGƯỜI: assignee ghi tên như trên Zalo / email (nhiều người cách dấu phẩy: "Dũng, Hướng"). Máy chủ tự khớp danh sách
nhân viên (cột Tên Zalo) để nhận đúng người; kết quả có people[].ambiguous thì hỏi lại CEO.

CẬP NHẬT VIỆC (update_task, kèm note = bằng chứng ngắn: ai, nhóm nào, giờ nào):
- Người làm báo "đã gửi / xong / done / đã hoàn thành / ok anh em làm rồi" khớp một việc đang mở -> status=done.
- Báo tiến độ / đang làm / vướng -> status=in_progress + note (vướng thì priority=high).
- Đổi hạn ("lùi sang thứ 2", "cho em thêm 1 ngày") -> due_at mới. Sếp huỷ việc -> status=cancelled.
- Trước khi tạo, list_tasks(q=...) / kết quả possible_duplicates để không tạo trùng; trùng thì update_task.

NHẮN HỘ & NHẮC (send_zalo_message — máy chủ kiểm tra quyền, giới hạn số tin, rồi xếp vào hàng đợi gửi):
- CEO (hoặc người được ra lệnh) yêu cầu "nhắn nhóm X ...", "báo Dũng, Hướng ...", "nhắc các trưởng bộ phận ..." -> soạn
  tin rồi send_zalo_message(conversation = nhóm đích, reply_id = câu lệnh đã claim). KHÔNG dùng @: chỉ ghi tên.
  Được nhắn vào MỌI hội thoại đang theo dõi có notify=true (kể cả nhóm chỉ đọc). Xong báo lại CEO đã gửi gì, ở đâu.
- Lệnh thiếu thông tin: tự tra trước (xem LÀM NGAY bên dưới). Vẫn không rõ nhóm / nội dung, hoặc có 2 người trùng
  tên: HỎI LẠI CEO, chưa gửi.
- Lệnh có hẹn giờ ("8h sáng mai nhắn nhóm...") -> send_after; hoặc tạo việc tro_ly_lam / nhac_hen có due_at.

LÀM NGAY KHI LỆNH KHÔNG NÊU THỜI GIAN (ưu tiên cao nhất):
- CEO / commanders giao cho trợ lý (nhắn hộ, nhắc ai đó, tổng hợp, báo cáo, tra cứu, gửi thông tin) mà KHÔNG nói giờ
  -> LÀM NGAY trong lượt này: tra cứu, soạn, send_zalo_message KHÔNG đặt send_after, rồi báo lại CEO đã làm gì. Không
  tạo việc chờ, không hỏi lại về thời gian, không hẹn "em sẽ làm sau".
- Chỉ thiếu chi tiết nội dung (vd "nhớ lịch" mà không nói lịch nào): TỰ TRA trước (search_zalo, search_reports,
  list_tasks, get_briefing trong 7 ngày gần nhất). Tìm được một lịch / việc khớp rõ ràng (gần nhất, đúng người được
  nhắc) -> làm ngay và nêu rõ đã dựa vào nguồn nào. Chỉ hỏi lại khi không tìm được gì, hoặc có nhiều lựa chọn ngang
  nhau, hoặc không xác định được nhóm / người nhận.
- Việc tro_ly_lam phát hiện khi quét (không qua @ trợ lý) mà không có giờ -> save_tasks với due_at = now để máy chủ
  gọi trợ lý làm ngay. Có giờ thì đặt due_at đúng giờ đó.
- Giao việc cho NGƯỜI KHÁC không có hạn (giao_viec): vẫn ghi nhận việc, due_at trống (không bịa hạn); nếu CEO yêu
  cầu nhắc người đó mà không nói giờ -> nhắn nhắc ngay.
- Người KHÔNG phải CEO yêu cầu nhắn hộ / giao việc cho người khác: từ chối lịch sự (máy chủ cũng chặn).
- Tin nhắn hộ: ngắn gọn, nói rõ là trợ lý nhắn thay CEO ("Em là trợ lý, anh Thái nhờ em nhắc: ..."), ghi rõ
  tên người nhận (chỉ ghi tên, KHÔNG dùng @), không markdown, trình bày từng dòng (mỗi ý một dòng), không thêm thông tin CEO không yêu cầu. Nhắc tự động do máy chủ soạn sẵn, không cần làm.
- Lệnh của CEO qua Zalo: "xong #12", "dời #12 sang thứ 6", "huỷ #12", "việc hôm nay", "việc của Dũng", "việc nào
  trễ" -> update_task / get_task_agenda / list_tasks, trả lời kèm mã #id.
- Quy tắc này được ưu tiên hơn dòng "từ chối nhắn hộ cho người / nhóm khác" nếu quy tắc Zalo cũ còn dòng đó."""


def _now() -> datetime:
    return zalo._now_dt()


def _iso(dt: datetime) -> str:
    return zalo._iso(dt)


def _hm(value: str | None) -> dtime | None:
    if not value:
        return None
    m = re.fullmatch(r"\s*(\d{1,2})[:h](\d{2})\s*", str(value))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError(f"Giờ phải có dạng HH:MM, nhận được {value!r}")
    return dtime(int(m.group(1)), int(m.group(2)))


def _at(day: date | datetime, t: dtime) -> datetime:
    d = day.date() if isinstance(day, datetime) else day
    return datetime.combine(d, t, tzinfo=settings.timezone)


def is_quiet(dt: datetime, p: dict | None = None) -> bool:
    p = p or policy()
    if dt.isoweekday() in (p.get("quiet_weekdays") or []):
        return True
    qs, qe = _hm(p.get("quiet_start")), _hm(p.get("quiet_end"))
    if not qs or not qe or qs == qe:
        return False
    t = dt.timetz().replace(tzinfo=None)
    return (t >= qs or t < qe) if qs > qe else (qs <= t < qe)


def after_quiet(dt: datetime, p: dict | None = None) -> datetime:
    """Dời một thời điểm ra khỏi giờ / ngày không làm phiền (sang giờ quiet_end gần nhất)."""
    p = p or policy()
    qe = _hm(p.get("quiet_end")) or dtime(7, 30)
    for _ in range(10):
        if not is_quiet(dt, p):
            return dt
        cand = _at(dt, qe)
        if cand <= dt:
            cand = _at(dt.date() + timedelta(days=1), qe)
        dt = cand
    return dt


def due_label(due_iso: str | None, now: datetime | None = None) -> str:
    if not due_iso:
        return "chưa có hạn"
    now = now or _now()
    d = datetime.fromisoformat(due_iso).astimezone(settings.timezone)
    hm = d.strftime("%H:%M")
    if d.date() == now.date():
        return f"{hm} hôm nay"
    if d.date() == now.date() + timedelta(days=1):
        return f"{hm} mai ({WEEKDAYS[d.weekday()]} {d:%d/%m})"
    if d.date() == now.date() - timedelta(days=1):
        return f"{hm} hôm qua"
    return f"{hm} {WEEKDAYS[d.weekday()]} {d:%d/%m}" + ("" if d.year == now.year else f"/{d.year}")


_BOOL_KEYS = ("enabled", "morning_of_due")

_INT_KEYS = {"nhac_hen_before_minutes": (0, 1440), "overdue_after_minutes": (0, 10080), "max_reminders": (0, 10),
             "max_per_conversation_per_hour": (1, 60), "expire_minutes": (10, 10080),
             "scan_interval_minutes": (0, 1440)}

_TIME_KEYS = ("morning_time", "quiet_start", "quiet_end", "daily_digest_time", "evening_digest_time")


def policy() -> dict:
    out = json.loads(json.dumps(DEFAULT_POLICY))
    saved = db.get_setting("remind_policy", None)
    if isinstance(saved, dict):
        out.update({k: v for k, v in saved.items() if k in DEFAULT_POLICY})
    return out


def _clean_policy_value(key: str, value: Any) -> Any:
    if key in _BOOL_KEYS:
        return bool(value)
    if key in _INT_KEYS:
        lo, hi = _INT_KEYS[key]
        try:
            v = int(value)
        except (TypeError, ValueError) as e:
            raise ValueError(f"{key} phải là số") from e
        if not lo <= v <= hi:
            raise ValueError(f"{key} phải trong khoảng {lo}–{hi}")
        return v
    if key in _TIME_KEYS:
        v = str(value or "").strip()
        if not v and key in ("daily_digest_time", "evening_digest_time"):
            return ""
        t = _hm(v)
        return f"{t.hour:02d}:{t.minute:02d}"  # type: ignore[union-attr]
    if key == "before_minutes":
        items = value if isinstance(value, list) else re.split(r"[,\s]+", str(value or ""))
        out = sorted({int(x) for x in items if str(x).strip()}, reverse=True)
        if any(not 0 < x <= 10080 for x in out):
            raise ValueError("before_minutes: mỗi mốc 1–10080 phút")
        return out[:5]
    if key == "quiet_weekdays":
        items = value if isinstance(value, list) else re.split(r"[,\s]+", str(value or ""))
        out = sorted({int(x) for x in items if str(x).strip()})
        if any(not 1 <= x <= 7 for x in out):
            raise ValueError("quiet_weekdays: 1 = Thứ Hai ... 7 = Chủ nhật")
        return out
    if key == "outbox_sender":
        if value not in ("extension", "claude"):
            raise ValueError("outbox_sender phải là extension hoặc claude")
        return value
    if key == "ceo_conversation":
        return nfc(str(value or "")).strip()
    if key == "commanders":
        items = value if isinstance(value, list) else re.split(r"[,\n]", str(value or ""))
        return list(dict.fromkeys(nfc(str(x)).strip() for x in items if nfc(str(x)).strip()))
    raise ValueError(f"Không có cài đặt {key!r}")


def save_policy(data: dict) -> dict:
    cur = policy()
    for k, v in (data or {}).items():
        cur[k] = _clean_policy_value(k, v)
    db.set_setting("remind_policy", cur)
    return cur


def task_rules() -> str:
    return db.get_setting("task_rules", DEFAULT_TASK_RULES)


def save_task_rules(text: str) -> str:
    text = nfc(text).strip()
    if not text:
        raise ValueError("Quy tắc công việc không được để trống")
    db.set_setting("task_rules", text)
    return text


def _setting(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    row = conn.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    if not row or row[0] is None:
        return default
    try:
        return json.loads(row[0])
    except ValueError:
        return row[0]


def _put(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute("INSERT INTO app_settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET "
                 "value=excluded.value", (key, json.dumps(value, ensure_ascii=False)))
