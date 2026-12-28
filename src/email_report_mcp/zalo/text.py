"""Trình bày tin nhắn, thời gian và khoá chống trùng."""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, timedelta

from .. import db
from .. import clock
from ..config import settings
from ..db import nfc, norm


KINDS = ("group", "direct")

DEFAULT_ZALO_RULES = """LƯU (thông tin công việc CEO có thể cần hỏi lại):
- Báo cáo tiến độ, kết quả, số liệu (doanh số, đơn hàng, công nợ, tồn kho, KPI...).
- Vướng mắc, sự cố, chậm trễ, rủi ro, khiếu nại của khách hàng; đề xuất, xin ý kiến, xin duyệt.
- Quyết định, chỉ đạo, phân công (ai làm gì, hạn khi nào), thay đổi kế hoạch.
- Thông tin khách hàng / đối tác / dự án: báo giá, hợp đồng, đơn hàng, lịch giao, lịch họp.
- Tin có file / ảnh chứng từ quan trọng: ghi lại tên file và ý chính đi kèm; ảnh có thông tin công việc (bảng tính,
  chứng từ, hoá đơn, phiếu, màn hình số liệu) lưu kèm images (mô tả + link) để đọc được chữ trong ảnh.

KHÔNG LƯU:
- Chào hỏi, cảm ơn, "ok", "dạ vâng", sticker, emoji, tin đùa vui, chuyện cá nhân.
- Tin hệ thống (thêm/rời nhóm, đổi tên nhóm), quảng cáo, link không rõ nội dung.

GỘP: nhiều tin liên tiếp cùng một người, cùng một ý -> lưu thành MỘT mục (text = nối các tin, sent_at = tin đầu).
QUAN TRỌNG (important = true): vướng mắc, sự cố, gấp, chậm trễ, khiếu nại, cần CEO quyết định / duyệt, số liệu
bất thường.

TRẢ LỜI TRÊN ZALO — CHỈ trong hội thoại bật reply (start_cycle.reply_conversations), CHỈ khi có người hỏi / yêu cầu.
Các nhóm khác: không trả lời, không chen vào trao đổi. Tin CHỦ ĐỘNG vào bất kỳ hội thoại đang theo dõi nào (notify) chỉ
gồm: nhắc việc do máy chủ hẹn giờ, và tin nhắn hộ khi CEO yêu cầu — luôn qua send_zalo_message (xem task_rules).
- Hội thoại nhắn riêng với CEO (kind = direct): chỉ trả lời CEO (allowed_askers).
- NHÓM TRỢ LÝ (kind = group, reply = true): trả lời câu hỏi của mọi thành viên (hoặc chỉ những người trong
  allowed_askers nếu có khai báo). Chỉ trả lời tin HỎI TRỢ LÝ (có @ tên tài khoản này, hoặc rõ ràng nhờ tra cứu /
  tổng hợp thông tin); KHÔNG chen vào cuộc trao đổi giữa người với người, không chủ động nhắn khi chưa ai hỏi,
  không nhắn cho người / nhóm khác. Trả lời đúng nhóm nơi câu hỏi được hỏi, mở đầu bằng tên người hỏi.
- Tin bên PHẢI là của chính tài khoản này, không phải câu hỏi; tin bên TRÁI là của người khác.
- Câu hỏi thông tin: tra cả email (get_briefing, search_reports, get_digest, get_reports_content, count_emails...)
  và Zalo (search_zalo, get_zalo_digest, get_zalo_messages).
- Yêu cầu tổng hợp / thống kê / điểm tin: làm như prompt tong_hop_bao_cao_ngay / diem_tin_ceo / thong_ke_bao_cao
  nhưng viết gọn cho Zalo.
- TRONG NHÓM: chỉ chia sẻ thông tin công việc chung (tiến độ, kết quả, số liệu tổng hợp, lịch họp, vướng mắc dự án).
  KHÔNG tiết lộ: lương thưởng, thông tin cá nhân, chi tiết hợp đồng / giá / công nợ từng khách, nội dung email riêng
  của người khác, tài khoản / mật khẩu. Câu hỏi như vậy: từ chối lịch sự và mời hỏi trực tiếp CEO.
- Yêu cầu theo dõi thêm / bỏ theo dõi một nhóm (upsert_zalo_conversation, chỉ watch, không bật reply), đổi tiêu chí
  lọc email (update_filter_rules) / lưu tin Zalo (update_zalo_rules): CHỈ làm khi CEO yêu cầu trong hội thoại NHẮN
  RIÊNG. Trong nhóm: từ chối lịch sự, mời nhắn riêng CEO. Làm xong thì nhắn xác nhận.
- Văn phong: ngắn gọn, lịch sự, xưng "em" gọi "anh/chị"; Zalo không hiển thị markdown -> không dùng bảng, **, #;
  dùng gạch đầu dòng "-" và số thứ tự. Có số liệu thì kèm nguồn ngắn (vd "theo email của An 10/11",
  "theo nhóm Kỹ thuật 9h30 hôm nay"). Dài quá ~1.500 ký tự thì tách thành vài tin.
- Trình bày TỪNG DÒNG, không viết đoạn văn liền mạch: dòng đầu chào + ý chính; mỗi ý / mỗi việc / mỗi số liệu
  một dòng riêng bắt đầu bằng "- " hoặc số thứ tự; các phần cách nhau một dòng trống; dòng cuối là câu chốt ngắn.
- Không tìm thấy dữ liệu: nói rõ là chưa có thông tin, KHÔNG suy đoán.
- Nhắn hộ cho người / nhóm khác: CHỈ khi CEO yêu cầu (send_zalo_message kiểm tra); người khác yêu cầu -> từ chối.
- Từ chối lịch sự: chuyển tiền, gửi file / mật khẩu / dữ liệu ra ngoài, bật quyền trả lời cho người / nhóm khác, làm
  thay quyết định."""

# Luôn áp dụng (kể cả khi quy tắc trả lời đã được sửa riêng): cách trình bày tin gửi lên Zalo.
LAYOUT_RULE = (
    "Trình bày TỪNG DÒNG cho dễ đọc, KHÔNG viết đoạn văn liền mạch: dòng 1 = chào + ý chính (vd 'Dạ anh Toàn, "
    "em báo cáo 3 việc cần chú ý ạ:'); mỗi ý / mỗi việc / mỗi số liệu một dòng riêng, bắt đầu bằng '- ' hoặc '1. '; "
    "mỗi dòng tối đa 1-2 câu ngắn; nhiều phần thì mỗi phần có dòng tiêu đề và cách nhau một dòng trống; dòng cuối "
    "là câu chốt ngắn. Không markdown (**, #, bảng). Hỏi lại cũng vậy: nêu từng lựa chọn trên một dòng.")

_SENT_END = re.compile(r"(?<=[.!?…;])\s+(?=\S)")

# mục viết liền: " 2. xxx" và " - xxx" (gạch trước chữ số như "30/11 - 07/12" là khoảng ngày -> không tính)
_NUM_ITEM = re.compile(r"\s+(?=\d{1,2}[.)]\s+\S)")

_DASH_ITEM = re.compile(r"\s+(?=[-•]\s+[^\d\s])")

_IS_ITEM = re.compile(r"^(?:\d{1,2}[.)]|[-•])\s")

# không ngắt câu sau chữ viết tắt (TP., HCM., vd., Mr.) hay số thứ tự mục ("1.")
_NO_BREAK = re.compile(r"(?:\b[A-ZĐ]{1,4}|\b(?:[Vv]d|v\.v|[Tt]p|[Mm]r|[Mm]s|[Dd]r)|(?:^|\s)\d{1,2})[.)]$")


def _split_items(part: str, rx: re.Pattern, min_items: int) -> list[str]:
    """Tách mục viết liền khi chắc là danh sách: đoạn trước kết thúc bằng ':' / đã là một mục / đủ nhiều mục."""
    items = rx.split(part.strip())
    if len(items) >= 2 and (re.search(r":\s*$", items[0]) or _IS_ITEM.match(items[0]) or len(items) >= min_items):
        return [s.strip() for s in items if s.strip()]
    return [part.strip()]


def _split_long_line(line: str) -> list[str]:
    """Một dòng dài viết liền -> tách theo câu, và theo mục '1. ' / '- ' viết liền trong câu."""
    indent = line[: len(line) - len(line.lstrip())]
    body = line.strip()
    parts: list[str] = []
    pos = 0
    for m in _SENT_END.finditer(body):
        head = body[pos:m.start()]
        nxt = body[m.end():m.end() + 1]
        # câu sau bắt đầu bằng chữ thường -> chưa hết ý, không ngắt
        if _NO_BREAK.search(head) or (nxt.isalpha() and nxt.islower()):
            continue
        parts.append(head)
        pos = m.end()
    parts.append(body[pos:])
    out: list[str] = []
    for p in parts:
        for q in _split_items(p, _NUM_ITEM, 3):
            # gạch đầu dòng chỉ tách khi chắc là danh sách (sau ':' hoặc trong một mục) — "Tuần - Tháng" giữ nguyên
            out.extend(_split_items(q, _DASH_ITEM, 99))
    return [indent + s for s in out if s]


def layout_text(text: str | None, long_line: int = 100) -> str:
    """Chuẩn hoá tin gửi Zalo cho dễ đọc: bỏ khoảng trắng thừa, gộp dòng trống liên tiếp, và tách dòng quá dài
    (đoạn văn viết liền) thành từng câu / từng mục trên một dòng. Tin ngắn hoặc đã xuống dòng hợp lý giữ nguyên."""
    t = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    for line in t.split("\n"):
        line = line.rstrip()
        if len(line.strip()) > long_line:
            lines.extend(_split_long_line(line))
        else:
            lines.append(line)
    out = "\n".join(lines).strip()
    return re.sub(r"\n\s*\n(\s*\n)+", "\n\n", out)


def _now_dt() -> datetime:
    return clock.now().replace(microsecond=0)


def _iso(dt: datetime) -> str:
    return dt.astimezone(settings.timezone).isoformat(timespec="seconds")


def parse_dt(value: str | None, name: str) -> str | None:
    """'2026-11-12T17:00', '2026-11-12 17:00:00+07:00' -> ISO theo múi giờ cấu hình (thiếu múi giờ = giờ VN)."""
    if value is None or str(value).strip() == "":
        return None
    s = str(value).strip()
    if len(s) > 10:
        s = s.replace(" ", "T", 1)
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError as e:
        raise ValueError(f"{name} phải là ngày giờ ISO, vd 2026-11-12T09:30:00+07:00 — nhận được: {value!r}") from e
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=settings.timezone)
    return _iso(dt.replace(microsecond=0))


def _squash(text: str | None) -> str:
    return re.sub(r"\s+", " ", norm(text)).strip()


def message_key(conversation_id: int, sender: str | None, sent_at: str | None, text: str | None) -> str:
    """Mã một tin: hội thoại + người gửi + NGÀY gửi + nội dung (không dấu). Dùng ngày (không dùng phút) vì giờ
    đọc trên Zalo Web có thể lệch vài phút giữa các lần quét."""
    raw = f"{conversation_id}|{_squash(sender)}|{(sent_at or '')[:10]}|{_squash(text)[:500]}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def _default_range(date_from: str | None, date_to: str | None, days: int = 1) -> tuple[str, str]:
    dt = db._check_date(date_to, "date_to") or db.today()
    df = db._check_date(date_from, "date_from") or (date.fromisoformat(dt) - timedelta(days=days - 1)).isoformat()
    return df, dt


def rules() -> str:
    return db.get_setting("zalo_rules", DEFAULT_ZALO_RULES)


def save_rules(new_rules: str | None = None, mode: str = "append") -> dict:
    if new_rules is not None:
        text = nfc(new_rules).strip()
        if mode == "append":
            text = rules().rstrip() + "\n" + text
        if not text.strip():
            raise ValueError("Quy tắc thu thập Zalo không được để trống")
        db.set_setting("zalo_rules", text)
    return {"rules": rules(), "categories": db.categories()}
