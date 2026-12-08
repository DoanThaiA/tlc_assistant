"""Chuẩn hoá dữ liệu email báo cáo do client (Claude) gửi vào trước khi lưu."""

from __future__ import annotations

import base64
import hashlib
import re
from datetime import date, datetime, timedelta
from typing import Any

from bs4 import BeautifulSoup

from . import attachments as att_mod
from . import db
from .config import settings

# ---------------------------------------------------------------------------
# Làm sạch nội dung
# ---------------------------------------------------------------------------
# Dòng mở đầu phần THƯ ĐƯỢC CHUYỂN TIẾP (Gmail, Apple Mail, Thunderbird, Gmail tiếng Việt...): luôn giữ phần sau
_FORWARD_MARKERS = [
    re.compile(r"^[-=_ ]*\s*Forwarded message\s*[-=_ ]*$", re.I),
    re.compile(r"^[-=_ ]*\s*Forwarded Message\s*[-=_ ]*$", re.I),
    re.compile(r"^Begin forwarded message\s*:?\s*$", re.I),
    re.compile(r"^[-=_ ]*\s*(Thư|Tin nhắn|Email|Thông điệp)( đã| được)? chuyển tiếp\s*[-=_ ]*:?$", re.I),
    re.compile(r"^[-=_ ]*\s*Chuyển tiếp thư\s*[-=_ ]*:?$", re.I),
]
# Dòng mở đầu phần thư cũ được trích dẫn (trả lời / chuyển tiếp kiểu Outlook). Thư trả lời: bỏ phần này
# (thư cũ thường đã có riêng trong luồng); thư CHUYỂN TIẾP (tiêu đề Fw:/Fwd:/TR:...): giữ lại.
_QUOTE_MARKERS = [
    re.compile(r"^-{2,}\s*(Original Message|Thư gốc|Tin nhắn gốc)\s*-{2,}", re.I),
    re.compile(r"^On .{5,200} wrote:\s*$", re.I),
    re.compile(r"^Vào .{5,200} đã viết:\s*$", re.I),
    re.compile(r"^_{20,}\s*$"),
]
# Khối tiêu đề thư cũ kiểu Outlook: "From: ..." rồi ngay sau là "Sent:/Date:/To:..." (cả tiếng Việt)
_HEADER_FROM = re.compile(r"^\*?(From|Từ|Người gửi)\s*:\*?\s*\S", re.I)
_HEADER_NEXT = re.compile(r"^\*?(Sent|Date|To|Đã gửi|Ngày|Ngày gửi|Đến|Gửi)\s*:\*?\s*\S", re.I)
_FORWARD_SUBJECT = re.compile(r"^\s*(fwd?|tr|wg|rv|chuyển tiếp|ct)\s*(\[\d+\])?\s*:", re.I)
_HTML_HINT = re.compile(r"<(html|body|div|p|br|table|span)\b", re.I)
FORWARD_HEADING = "===== THƯ ĐƯỢC CHUYỂN TIẾP ====="


_HTML_BLOCKS = ["p", "div", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "blockquote", "pre", "hr",
                "section", "article", "header", "footer", "ul", "ol", "dl", "dt", "dd", "address", "center"]


def html_to_text(html: str) -> str:
    """HTML -> văn bản: xuống dòng theo khối (đoạn, div, dòng bảng...), ô bảng nối bằng ' | ';
    chữ in đậm / liên kết... nằm cùng dòng (trước đây mỗi thẻ bị tách thành 1 dòng)."""
    from bs4 import Comment, NavigableString

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["style", "script", "head", "title", "xml"]):
        tag.decompose()
    for s in list(soup.find_all(string=True)):
        if isinstance(s, Comment) or type(s) is not NavigableString:
            continue
        if s.find_parent("pre") is None:
            s.replace_with(re.sub(r"[ \t\r\n]+", " ", str(s)))
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for cell in soup.find_all(["td", "th"]):
        cell.append(" | ")
    for tag in soup.find_all(_HTML_BLOCKS):
        tag.insert_before("\n")
        tag.insert_after("\n")
    text = soup.get_text("")
    return "\n".join(s.strip() for s in text.split("\n"))


def is_forward_subject(subject: str | None) -> bool:
    """Tiêu đề thư chuyển tiếp: 'Fw:', 'Fwd:', 'TR:', 'Chuyển tiếp:'... (KHÔNG tính 'RE: Fw: ...' = trả lời)."""
    return bool(_FORWARD_SUBJECT.match(subject or ""))


def _outlook_header_at(lines: list[str], i: int) -> bool:
    """Dòng i là đầu khối 'From: ... / Sent: ... / To: ...' của thư cũ (Outlook chuyển tiếp / trả lời)."""
    if not _HEADER_FROM.match(lines[i].strip()):
        return False
    nxt = [s.strip() for s in lines[i + 1:i + 5] if s.strip()]
    return bool(nxt) and _HEADER_NEXT.match(nxt[0]) is not None


def _squash(text: str) -> str:
    text = re.sub(r"[ \t ]+", " ", text)
    text = "\n".join(s.rstrip() for s in text.split("\n"))
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()


def clean_body(text: str, subject: str | None = None) -> str:
    """Làm sạch nội dung thư.
    - Thư CHUYỂN TIẾP (dòng 'Forwarded message' / 'Begin forwarded message', hoặc tiêu đề Fw:/Fwd: kèm khối
      'From: / Sent:' kiểu Outlook): giữ cả lời nhắn của người chuyển tiếp lẫn TOÀN BỘ thư gốc (người gửi gốc,
      ngày, tiêu đề, nội dung), phân cách bằng dòng FORWARD_HEADING.
    - Thư trả lời: bỏ phần thư cũ được trích dẫn bên dưới (dòng 'On ... wrote:', '> ...')."""
    if _HTML_HINT.search(text or ""):
        text = html_to_text(text)
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    forward_subj = is_forward_subject(subject)
    lines: list[str] = []
    for i, line in enumerate(raw):
        s = line.strip()
        fwd_marker = any(p.match(s) for p in _FORWARD_MARKERS)
        quote_marker = any(p.match(s) for p in _QUOTE_MARKERS)
        if fwd_marker or (forward_subj and (quote_marker or _outlook_header_at(raw, i))):
            # Giữ nguyên phần thư gốc (kể cả các thư cũ hơn nằm trong đó)
            rest = raw[i + 1:] if (fwd_marker or quote_marker) else raw[i:]
            head = _squash("\n".join(lines))
            return ((head + "\n\n") if head else "") + FORWARD_HEADING + "\n" + _squash("\n".join(rest))
        if quote_marker:
            break  # thư trả lời: bỏ phần thư cũ được trích dẫn bên dưới
        if s.startswith(">"):
            continue
        lines.append(line)
    return _squash("\n".join(lines))


# ---------------------------------------------------------------------------
# Ngày
# ---------------------------------------------------------------------------
_DATE_PATTERNS = [
    (re.compile(r"(?<!\d)(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)"), "ymd"),
    (re.compile(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](20\d{2}|\d{2})(?!\d)"), "dmy"),
    (re.compile(r"(?<!\d)(\d{1,2})[/.-](\d{1,2})(?![\d/.-])"), "dm"),
]


def date_from_subject(subject: str, sent: date) -> date | None:
    """Tìm ngày trong tiêu đề (vd 'Báo cáo ngày 10/11/2026'). Chỉ nhận nếu gần ngày gửi."""
    for pattern, kind in _DATE_PATTERNS:
        for m in pattern.finditer(subject or ""):
            try:
                if kind == "ymd":
                    y, mo, d = int(m[1]), int(m[2]), int(m[3])
                elif kind == "dmy":
                    d, mo, y = int(m[1]), int(m[2]), int(m[3])
                    y += 2000 if y < 100 else 0
                else:
                    d, mo, y = int(m[1]), int(m[2]), sent.year
                    if sent.month == 1 and mo == 12:
                        y -= 1
                cand = date(y, mo, d)
            except ValueError:
                continue
            if sent - timedelta(days=31) <= cand <= sent + timedelta(days=1):
                return cand
    return None


def parse_sent_at(value: str | None) -> datetime:
    """Nhận ISO 8601 hoặc định dạng RFC 2822 (header Date của email)."""
    if not value:
        return datetime.now(settings.timezone)
    v = value.strip()
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        from email.utils import parsedate_to_datetime

        try:
            dt = parsedate_to_datetime(v)
        except Exception as e:
            raise ValueError(f"sent_at không hợp lệ: {value!r} (dùng ISO 8601, vd 2026-11-11T17:30:00+07:00)") from e
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=settings.timezone)
    return dt.astimezone(settings.timezone)


# ---------------------------------------------------------------------------
# Chuẩn hoá 1 bản ghi
# ---------------------------------------------------------------------------
_EMAIL_RE = re.compile(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+")


def parse_sender(value: str) -> tuple[str, str]:
    """'"Tên" <a@b.vn>' / '"a@b.vn" <a@b.vn>' / 'a@b.vn' -> (email chữ thường, tên). Ưu tiên địa chỉ trong <...>,
    bỏ dấu nháy (trước đây '"a@b.vn" <a@b.vn>' bị lưu cả dấu nháy -> không khớp nhân viên)."""
    from email.utils import parseaddr

    value = (value or "").strip()
    name, addr = parseaddr(value)
    m = _EMAIL_RE.search(addr or "") or _EMAIL_RE.search(value)
    if not m:
        return "", ""
    email = m.group(0).strip("\"'<>()[];,").lower()
    name = (name or "").strip().strip("\"'").strip()
    if name.lower() == email:
        name = ""
    return email, name


def normalize(item: dict[str, Any], source: str | None) -> dict[str, Any]:
    sender = (item.get("sender_email") or "").strip()
    sender_email, parsed_name = parse_sender(sender)
    if not sender_email:
        raise ValueError(f"sender_email không hợp lệ: {sender!r}")

    subject = (item.get("subject") or "").strip()
    sent_dt = parse_sent_at(item.get("sent_at"))
    if item.get("report_date"):
        rdate = date.fromisoformat(str(item["report_date"]).strip())
    else:
        rdate = date_from_subject(subject, sent_dt.date()) or sent_dt.date()

    body = clean_body(item.get("body") or "", subject)
    message_id = (item.get("message_id") or "").strip()
    if not message_id:
        # Không có Message-ID: tạo khoá chống trùng từ người gửi + thời điểm + tiêu đề
        key = f"{sender_email}|{sent_dt.isoformat()}|{db.norm(subject)}"
        message_id = "gen:" + hashlib.sha1(key.encode("utf-8")).hexdigest()

    attachments = att_mod.process_list(item.get("attachments") or [])
    # Thư được chuyển tiếp DƯỚI DẠNG TỆP ĐÍNH KÈM mà Gmail không liệt kê trong getAttachments(): Apps Script gửi
    # nguyên bản thư (raw_message, base64) -> lấy riêng các thư đính kèm bên trong
    if item.get("raw_message"):
        try:
            extra = att_mod.attached_messages(base64.b64decode(str(item["raw_message"]), validate=False))
        except Exception:  # noqa: BLE001
            extra = []
        have = {a.get("name") for a in attachments}
        attachments += [a for a in extra if a.get("name") not in have]
    sender_name = (item.get("sender_name") or "").strip().strip("\"'").strip()
    if not sender_name or sender_name.lower() == sender_email:
        sender_name = parsed_name
    return {
        "message_id": message_id,
        "source": source,
        "sender_email": sender_email,
        "sender_name": sender_name or None,
        "subject": subject,
        "report_date": rdate.isoformat(),
        "sent_at": sent_dt.isoformat(timespec="seconds"),
        "body_text": body,
        "attachments": attachments,
        "to_addrs": item.get("to"),
        "cc_addrs": item.get("cc"),
        "thread_id": (str(item.get("thread_id") or "").strip() or None),
        "labels": ", ".join(item["labels"]) if isinstance(item.get("labels"), list) else item.get("labels"),
        "category": item.get("category"),
        "tags": item.get("tags"),
        "summary": item.get("summary"),
    }


MAX_BATCH = 50


def save_batch(items: list[dict[str, Any]], source: str | None, status: str = "kept") -> dict[str, Any]:
    """Lưu một lô email; lỗi từng dòng được báo riêng, không làm hỏng cả lô.
    status="pending": chờ Claude duyệt (luồng Apps Script); "kept": lưu thẳng."""
    if len(items) > MAX_BATCH:
        raise ValueError(f"Tối đa {MAX_BATCH} báo cáo mỗi lần gửi, hãy chia nhỏ lô.")
    results: list[dict[str, Any]] = []
    inserted = duplicate = failed = updated = body_updated = 0
    for i, item in enumerate(items):
        try:
            r = normalize(item, source)
            r["status"] = status
            if status == "kept" and r.get("category"):
                valid = {c["code"] for c in db.categories()}
                if r["category"] not in valid:
                    raise ValueError(f"category '{r['category']}' không có trong danh mục: {sorted(valid)}")
            new_id = db.insert_report(r)
            if new_id:
                inserted += 1
                results.append({"index": i, "status": "inserted", "id": new_id, "report_date": r["report_date"],
                                "review_status": status})
            else:
                duplicate += 1
                old_id = db.find_by_message_id(r["message_id"])
                res: dict[str, Any] = {"index": i, "status": "duplicate", "id": old_id}
                # Gửi lại email cũ kèm nội dung file đính kèm (vd backfillAttachments) -> bổ sung văn bản file
                if (old_id and any(att_mod.has_text(a) or a.get("_ocr") for a in r["attachments"])
                        and db.merge_attachments(old_id, r["attachments"])):
                    updated += 1
                    res["attachments_updated"] = True
                # Gửi lại email cũ (backfillEmails) mà nội dung nay đầy đủ hơn (vd thư chuyển tiếp trước đây bị
                # cắt mất thư gốc) -> cập nhật nội dung + sửa địa chỉ người gửi lưu sai
                if old_id and db.refresh_content(old_id, r["body_text"], r["sender_email"], r["sender_name"]):
                    body_updated += 1
                    res["body_updated"] = True
                results.append(res)
        except Exception as e:  # noqa: BLE001
            failed += 1
            results.append({"index": i, "status": "error", "error": str(e)})
    if items:
        db.log_import(source, len(items), inserted, duplicate, failed)
    return {"received": len(items), "inserted": inserted, "duplicate": duplicate, "failed": failed,
            "attachments_updated": updated, "body_updated": body_updated, "results": results}
