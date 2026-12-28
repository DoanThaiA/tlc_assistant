"""Bộ não mô phỏng: chạy demo khi chưa nối LLM.

Không phải AI. Nó nhận dạng câu hỏi theo từ khoá, gọi ĐÚNG các công cụ mà Claude sẽ gọi trên dữ liệu thật trong CSDL, rồi
ghép câu trả lời theo khuôn từ kết quả. Giao diện luôn ghi rõ đang ở chế độ mô phỏng.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import groupby
from typing import Any, AsyncIterator, Callable

from .. import clock, db, tasks, zalo
from ..config import settings
from ..db import norm
from .provider import Reply, Status, TextDelta

Call = tuple[str, dict]
Results = list[tuple[str, dict, Any]]     # (công cụ, tham số, kết quả) của cả lượt, theo thứ tự gọi
REPORT_TAG = "[Báo cáo tự động"           # câu hỏi do lịch tự động gọi: chỉ tra cứu, không nhận là lệnh


class Failed(str):
    """Kết quả lỗi của một công cụ (nội dung lỗi)."""


@dataclass
class Intent:
    """steps: mỗi bước là danh sách công cụ gọi cùng lúc (hoặc hàm nhận kết quả trước đó); answer: ghép câu trả lời."""
    steps: list[list[Call] | Callable[[Results], list[Call]]]
    answer: Callable[[Results], str]


# --- Tiện ích ghép chữ --------------------------------------------------------------------------------------------------------
def money(v: float | None) -> str:
    if v is None:
        return "chưa có số"
    if abs(v) >= 1e9:
        return f"{v / 1e9:.2f}".replace(".", ",") + " tỷ"
    if abs(v) >= 1e6:
        return f"{v / 1e6:,.0f} triệu".replace(",", ".")
    return f"{v:,.0f}".replace(",", ".")


def pct(v: float | None) -> str:
    if v is None:
        return "chưa so được"
    return ("tăng " if v > 0 else "giảm " if v < 0 else "không đổi ") + (f"{abs(v):.1f}%".replace(".", ",") if v else "")


def _dm(value: str | None) -> str:
    return f"{value[8:10]}/{value[5:7]}" if value and len(value) >= 10 else ""


def _mail(r: dict) -> str:
    return f"[{r.get('employee_name') or r.get('sender_name') or r.get('sender_email')}, {_dm(r.get('sent_at'))}](email:{r['id']})"


def _msg(m: dict) -> str:
    return f"[{m.get('sender')}, nhóm {m.get('conversation')} {_dm(m.get('sent_at'))}](zalo:{m['id']})"


def _task(t: dict) -> str:
    who = f" ({t['assignee']})" if t.get("assignee") else ""
    return f"[#{t['id']} {t['title']}](task:{t['id']}){who}, hạn {t.get('due_label') or 'chưa có'}"


def _get(results: Results, name: str, nth: int = 0) -> Any:
    found = [r for n, _, r in results if n == name]
    return found[nth] if len(found) > nth else {}


def _rows(data: Any, *keys: str) -> list[dict]:
    if isinstance(data, dict):
        for k in keys:
            if isinstance(data.get(k), list):
                return data[k]
    return []


def _about(query: str, rows: list[dict]) -> list[dict]:
    """Bỏ kết quả khớp lẻ tẻ một hai chữ: phải chứa phần lớn từ trong câu hỏi."""
    words = norm(query).split()
    need = len(words) if len(words) <= 2 else -(-len(words) * 2 // 3)
    main = ("subject", "summary", "text", "title", "detail", "product", "issue")
    hay = lambda r, keys=(*main, "snippet", "tags"): " ".join(re.findall(r"\w+", norm(" ".join(str(r.get(k) or "") for k in keys))))  # noqa: E731
    if len(words) == 2:                                # "tồn kho", "Hoàng Quang": đúng cụm mới tính, ưu tiên bài có cụm đó trong tóm tắt
        for keys in (main, (*main, "snippet", "tags")):
            exact = [r for r in rows if f" {' '.join(words)} " in f" {hay(r, keys)} "]
            if exact:
                return exact
    return [r for r in rows if len(set(words) & set(hay(r).split())) >= min(need, len(set(words)))]


def _since(days: int) -> str:
    return (clock.now() - timedelta(days=days)).date().isoformat()


# --- Các tình huống --------------------------------------------------------------------------------------------------------------
def _brief(_: str) -> Intent:
    def answer(r: Results) -> str:
        mails = _rows(_get(r, "find_attention_items"), "items", "reports")[:6]
        important = _rows(_get(r, "get_zalo_messages"), "messages")[:5]
        ag = _get(r, "get_task_agenda")
        sub = _get(r, "check_submissions")
        over, today = _rows(ag, "overdue"), _rows(ag, "due_today", "today")
        rev = next((m for m in _rows(_get(r, "get_business_metrics"), "metrics") if m["code"] == "doanh_thu"), None)
        have = [f"**{len(rows)} {what}**" for rows, what in ((today, "việc đến hạn"), (over, "việc quá hạn"),
                                                              (mails, "email cần anh/chị để ý")) if rows]
        out = ["Hôm nay có " + " và ".join([", ".join(have[:-1])] * (len(have) > 1) + have[-1:]) + "."
               if have else "Hôm nay không có việc đến hạn hay tin nào cần xử lý gấp."]
        if rev:
            out.append(f"Doanh thu 4 tuần: **{money(rev['value'])}**, {pct(rev['change_pct'])} so với 4 tuần trước"
                       + (f", đạt {str(rev['target_pct']).replace('.', ',')}% mục tiêu." if rev.get("target_pct") else "."))
        if mails:
            out.append("### Email cần chú ý\n" + "\n".join(f"- {m.get('summary') or m['subject']} {_mail(m)}" for m in mails))
        if important:
            out.append("### Trên Zalo\n" + "\n".join(f"- {m.get('summary') or m['text'][:140]} {_msg(m)}" for m in important))
        meets = _rows(_get(r, "get_meetings"), "meetings")
        if meets:
            out.append("### Lịch họp hôm nay\n" + "\n".join(
                f"- **{m['time']}** [{m['title']}](meeting:{m['id']})" + (f", {m['place']}" if m.get("place") else "") for m in meets))
        if today or over:
            out.append("### Việc trong ngày\n" + "\n".join(f"- {_task(t)}" for t in (over[:4] + today[:5])))
        miss = _rows(sub, "missing")
        if miss:
            out.append(f"Còn {len(miss)} người chưa nộp báo cáo ngày {_dm(_last_work_day())}: {', '.join(m['name'] for m in miss[:6])}.")
        return "\n\n".join(out)

    return Intent([[("find_attention_items", {"date_from": _since(3), "limit": 8}),
                    ("get_zalo_messages", {"date_from": _since(1), "important_only": True, "order": "newest", "limit": 6}),
                    ("get_task_agenda", {}), ("check_submissions", {"date": _last_work_day()}),
                    ("get_business_metrics", {}), ("get_meetings", {})]], answer)


def _last_work_day() -> str:
    d = clock.now().date() - timedelta(days=1)
    while not settings.is_work_day(d):
        d -= timedelta(days=1)
    return d.isoformat()


def _decisions(_: str) -> Intent:
    def cards(r: Results) -> list[Call]:
        ids = [t["id"] for t in _rows(_get(r, "list_tasks"), "tasks", "items")][:10]
        return [("show_tasks", {"ids": ids, "title": "Đang chờ anh/chị quyết"})] if ids else []

    def answer(r: Results) -> str:
        rows = _rows(_get(r, "list_tasks"), "tasks", "items")
        if not rows:
            return "Hiện không có việc nào chờ anh/chị quyết định."
        details = [_get([x], "get_task") for x in r if x[0] == "get_task"]
        lines = []
        for t in details:
            src = f" [xem email](email:{t['source_report_id']})" if t.get("source_report_id") else ""
            lines.append(f"- **{t['title']}**, hạn {t['due_label']}. {t.get('detail') or ''}{src}")
        return (f"Có **{len(rows)} việc đang chờ anh/chị quyết**, xếp theo hạn gần nhất:\n\n" + "\n".join(lines)
                + "\n\nNên xử lý theo thứ tự hạn ở trên. Bấm vào từng thẻ để xem nguồn, hoặc nhắn \"xong #mã\" khi đã quyết.")

    return Intent([[("list_tasks", {"type": "sep_can_lam", "limit": 10})],
                   lambda r: [("get_task", {"task_id": t["id"]}) for t in _rows(_get(r, "list_tasks"), "tasks", "items")[:6]],
                   cards], answer)


def _sales(text: str) -> Intent:
    q = norm(text)
    region = next((v for k, v in {"trung": "Miền Trung", "nam": "Miền Nam", "bac": "Miền Bắc"}.items()
                   if re.search(rf"\bmien {k}\b", q)), None)

    def answer(r: Results) -> str:
        ms = {m["code"]: m for m in _rows(_get(r, "get_business_metrics"), "metrics")}
        rev, orders = ms.get("doanh_thu"), ms.get("don_hang")
        if not rev:
            return "Chưa có số liệu doanh thu trong hệ thống."
        dims = {d["dim"]: d for d in rev["by_dim"]}
        out = []
        if region and region in dims:
            d = dims[region]
            out.append(f"Doanh thu **{region}** 4 tuần gần nhất: **{money(d['value'])}**, **{pct(d['change_pct'])}** so với 4 "
                       "tuần trước.")
        else:
            out.append(f"Doanh thu toàn công ty 4 tuần gần nhất: **{money(rev['value'])}**, {pct(rev['change_pct'])}"
                       + (f", đạt {str(rev['target_pct']).replace('.', ',')}% mục tiêu." if rev.get("target_pct") else "."))
        out.append("| Vùng | 4 tuần này | 4 tuần trước | Thay đổi |\n|---|---:|---:|---:|\n" + "\n".join(
            f"| {d['dim']} | {money(d['value'])} | {money(d['previous'])} | {pct(d['change_pct'])} |" for d in rev["by_dim"]))
        if orders:
            out.append(f"Số đơn: {orders['value']:.0f} đơn, {pct(orders['change_pct'])}.")
        why = _why(r, region)
        if why:
            out.append("### Nguyên nhân và đề xuất trong báo cáo\n" + why)
        return "\n\n".join(out)

    return Intent([[("get_business_metrics", {}), ("search_reports", {"query": f"{region or 'miền'} doanh số", "limit": 12,
                                                                     "important_only": True}),
                    ("search_zalo", {"query": region or "chiết khấu", "limit": 4, "important_only": True})],
                   [("show_metric_chart", {"code": "doanh_thu", "view": "compare"}),
                    ("show_metric_chart", {"code": "doanh_thu", "view": "trend", "days": 56})]], answer)


def _why(r: Results, region: str | None) -> str:
    mails = _rows(_get(r, "search_reports"), "results", "reports")
    if region:                                         # hỏi một vùng thì chỉ dẫn email nói về vùng đó
        mails = [m for m in mails if norm(region) in norm(f"{m['subject']} {m.get('summary') or ''}")] or mails
    lines = [f"- {x.get('summary') or x['subject']} {_mail(x)}" for x in mails[:4]]
    lines += [f"- {m.get('summary') or m['text'][:140]} {_msg(m)}" for m in _rows(_get(r, "search_zalo"), "results", "messages")[:3]]
    return "\n".join(lines)


def _topic(query: str, label: str | None = None, extra: list[Call] | None = None) -> Intent:
    """Hồ sơ một chủ đề: gom email + Zalo + việc, xếp theo thời gian, tách phần đang chờ quyết."""
    def answer(r: Results) -> str:
        mails = _about(query, _rows(_get(r, "search_reports"), "results", "reports"))
        msgs = _about(query, _rows(_get(r, "search_zalo"), "results", "messages"))
        work = _about(query, _rows(_get(r, "list_tasks"), "tasks", "items"))
        cases = _rows(_get(r, "list_hotline_cases"), "items")
        main = [m for m in mails if m.get("important") or m.get("category") not in ("bao_cao_ngay", "bao_cao_tuan")]
        mails = (main if len(main) >= 2 else mails)[:8]  # báo cáo định kỳ nhắc thoáng qua thì bỏ
        name = label or query
        if not (mails or msgs or work or cases):
            return (f"Em không tìm thấy thông tin nào về \"{name}\" trong email, Zalo và bảng việc.\n\nĐang ở chế độ mô phỏng "
                    "nên em chỉ tìm theo từ khoá. Thử gọi đúng tên khách, sản phẩm hoặc nhân viên.")
        story = sorted([(m.get("sent_at") or "", m.get("summary") or m.get("subject") or "", _mail(m), m.get("important"))
                        for m in mails]
                       + [(m.get("sent_at") or "", m.get("summary") or m["text"][:160], _msg(m), m.get("important"))
                          for m in msgs])
        out = [f"Về **{name}**, em tìm thấy {len(mails)} email, {len(msgs)} tin Zalo"
               + (f", {len(work)} việc đang mở" if work else "") + (f", {len(cases)} ca Hotline" if cases else "") + "."]
        newest = [s for s in story if s[3]][-1:] or story[-1:]
        if newest:
            out.append(f"**Mới nhất:** {newest[0][1]} {newest[0][2]}")
        if len(story) > 1:
            out.append("### Diễn biến\n" + "\n".join(f"- {_dm(at)}: {s} {src}" for at, s, src, _ in story[-9:]))
        if cases:
            still = [c for c in cases if c["status"] == "open"]
            out.append(f"### Hotline\n{len(cases)} ca, còn {len(still)} ca chưa đóng, "
                       f"{sum(1 for c in cases if not c['responded'])} ca chưa ai phản hồi.")
        if work:
            out.append("### Việc đang mở\n" + "\n".join(f"- {_task(t)}" for t in work[:6]))
        return "\n\n".join(out)

    calls: list[Call] = [("search_reports", {"query": query, "limit": 20, "sort": "newest"}),
                         ("search_zalo", {"query": query, "limit": 8, "sort": "newest"}), ("list_tasks", {"q": query, "limit": 8})]
    return Intent([calls + (extra or [])], answer)


def _submissions(text: str) -> Intent:
    day = db.today() if "hom nay" in norm(text) else _last_work_day()

    def answer(r: Results) -> str:
        s = _get(r, "check_submissions")
        miss = _rows(s, "missing")
        head = f"Ngày {_dm(day)}: **{s.get('submitted_count', 0)}/{s.get('employees_active', 0)} người** đã nộp báo cáo."
        return head + ("\n\nChưa nộp:\n" + "\n".join(f"- {m['name']} ({m['department']})" for m in miss) if miss else
                       "\n\nKhông ai thiếu.") + ("\n\nMuốn nhắc, nhắn em: \"nhắn nhóm Ban Lãnh Đạo nhắc nộp báo cáo\"."
                                                 if miss else "")

    return Intent([[("check_submissions", {"date": day})]], answer)


def _agenda(text: str) -> Intent:
    late = bool(re.search(r"qua han|tre", norm(text)))

    def cards(r: Results) -> list[Call]:
        a = _get(r, "get_task_agenda")
        rows = _rows(a, "overdue") + ([] if late else _rows(a, "due_today", "today") + _rows(a, "upcoming"))
        return [("show_tasks", {"ids": [t["id"] for t in rows][:12], "title": "Việc quá hạn" if late else "Bảng việc"})] \
            if rows else []

    def answer(r: Results) -> str:
        a = _get(r, "get_task_agenda")
        over, today, soon = _rows(a, "overdue"), _rows(a, "due_today", "today"), _rows(a, "upcoming")
        if late:
            return f"Có **{len(over)} việc quá hạn**." + ("\n\n" + "\n".join(f"- {_task(t)}" for t in over) if over else "")
        return f"**{len(over)}** việc quá hạn, **{len(today)}** đến hạn hôm nay, **{len(soon)}** trong 7 ngày tới."

    return Intent([[("get_task_agenda", {})], cards], answer)


def _debt_table(r: Results) -> tuple[list[tuple[str, int]], dict]:
    """Bảng công nợ trong file đính kèm mới nhất: ([(khách, số tiền)], email chứa bảng)."""
    for x in _rows(_get(r, "search_reports"), "results", "reports"):
        rep = db.get_report(x["id"]) or {}
        for a in rep.get("attachments") or []:
            rows = [[c.strip() for c in line.split("|")] for line in (a.get("text") or "").splitlines()]
            data = [(c[0], int(re.sub(r"\D", "", c[1]))) for c in rows[1:] if len(c) > 1 and re.search(r"\d", c[1])
                    and not norm(c[0]).startswith("tong")]                # dòng cộng không phải khách
            if "no" in norm(a["name"]).replace("-", " ").split() and data:
                return sorted(data, key=lambda d: (d[0] == "Khác", -d[1])), x
    return [], {}


def _debt(_: str) -> Intent:
    base = _topic("công nợ quá hạn")

    def chart(r: Results) -> list[Call]:
        data = _debt_table(r)[0]
        return [("show_chart", {"kind": "bar", "title": "Công nợ quá hạn theo khách", "unit": "đồng",
                                "labels": [n for n, _ in data],
                                "series": [{"name": "Nợ quá hạn", "values": [v for _, v in data]}]})] if data else []

    def answer(r: Results) -> str:
        data, mail = _debt_table(r)
        if not data:
            return base.answer(r)
        total, (name, top) = sum(v for _, v in data), data[0]
        return "\n\n".join([
            f"Công nợ quá hạn **{money(total)}**, nhiều nhất ở **{name}: {money(top)}** ({top * 100 // total}%). {_mail(mail)}",
            "\n".join(f"- {n}: {money(v)}" for n, v in data),
            *base.answer(r).split("\n\n")[1:]])

    return Intent([base.steps[0], chart], answer)


def _quality(text: str) -> Intent:
    q = "SunEye" if "suneye" in norm(text) else "lỗi"
    base = _topic(q, "chất lượng SunEye 22W" if q == "SunEye" else "chất lượng sản phẩm",
                  [("list_hotline_cases", {"q": q} if q == "SunEye" else {})])
    return Intent([base.steps[0], [("show_metric_chart", {"code": "ty_le_loi", "days": 28, "title": "Tỷ lệ lỗi theo xưởng, 28 ngày"})]],
                  base.answer)


def _unanswered_cases(_: str) -> Intent:
    def answer(r: Results) -> str:
        rows = _rows(_get(r, "list_hotline_cases"), "items")
        wait = [c for c in rows if not c["responded"]]
        still = [c for c in rows if c["responded"] and c["status"] == "open"]
        line = lambda c: (f"- **{c['code']}** {c['product']}: {c['issue']}. {c['reporter']} báo {_dm(c['received_at'])} "  # noqa: E731
                          f"[xem tin](zalo:{c['source_zalo_id']})")
        out = [f"Có **{len(wait)} ca Hotline chưa ai phản hồi khách**" + (":" if wait else "."), "\n".join(map(line, wait))]
        if still:
            out.append(f"### Đã phản hồi, chưa đóng ({len(still)} ca)\n" + "\n".join(map(line, still[:6])))
        if wait:
            out.append(f"Muốn giục, nhắn em: \"nhắn nhóm Hotline: phản hồi khách ca {wait[0]['code']} trong hôm nay\".")
        return "\n\n".join(x for x in out if x)

    return Intent([[("list_hotline_cases", {"status": "open"})]], answer)


def _person(name: str, email: str) -> Intent:
    def answer(r: Results) -> str:
        p = _get(r, "get_sender_profile")
        work = _rows(_get(r, "list_tasks"), "tasks", "items")
        msgs = _rows(_get(r, "get_zalo_messages"), "messages")
        out = [f"**{name}**: {p.get('total', p.get('total_emails', 0))} email đã gửi, {len(work)} việc đang mở."]
        if work:
            out.append("### Việc đang mở\n" + "\n".join(f"- {_task(t)}" for t in work))
        mails = [m for m in _rows(_get(r, "search_reports"), "results", "reports") if m.get("category") != "bao_cao_ngay"]
        if mails:
            out.append("### Email đáng chú ý\n" + "\n".join(f"- {m.get('summary') or m['subject']} {_mail(m)}" for m in mails[:5]))
        if msgs:
            out.append("### Gần đây trên Zalo\n" + "\n".join(f"- {m.get('summary') or m['text'][:120]} {_msg(m)}" for m in msgs[:5]))
        return "\n\n".join(out)

    return Intent([[("get_sender_profile", {"sender": email}), ("list_tasks", {"assignee": name, "limit": 10}),
                    ("search_reports", {"query": name, "employee": email, "important_only": True, "limit": 6}),
                    ("get_zalo_messages", {"sender": name, "date_from": _since(7), "order": "newest", "limit": 5})]], answer)


def _meeting(_: str) -> Intent:
    def answer(r: Results) -> str:
        ag = _get(r, "get_task_agenda")
        mails = _rows(_get(r, "find_attention_items"), "items", "reports")[:7]
        ms = {m["code"]: m for m in _rows(_get(r, "get_business_metrics"), "metrics")}
        out = ["Đây là gợi ý nội dung họp giao ban, lấy từ dữ liệu 7 ngày qua."]
        if ms:
            out.append("### 1. Số liệu mở đầu\n" + "\n".join(
                f"- {m['name']}: " + (f"{str(m['value']).replace('.', ',')}%" if m["unit"] == "%" else
                                      money(m["value"]) if m["unit"] == "đồng" else f"{m['value']:,.0f} {m['unit']}".replace(",", "."))
                + f", {pct(m['change_pct'])}" for m in ms.values()))
        if mails:
            out.append("### 2. Vấn đề cần bàn\n" + "\n".join(f"- {m.get('summary') or m['subject']} {_mail(m)}" for m in mails))
        over = _rows(ag, "overdue")
        if over:
            out.append("### 3. Việc trễ cần hỏi\n" + "\n".join(f"- {_task(t)}" for t in over[:6]))
        out.append("### 4. Kết thúc\n- Chốt người làm và hạn cho từng vấn đề. Nhắn em \"giao ... cho ... trước ...\" để em ghi việc.")
        return "\n\n".join(out)

    return Intent([[("get_business_metrics", {}), ("find_attention_items", {"date_from": _since(7), "limit": 8}),
                    ("get_task_agenda", {})], [("show_metric_chart", {"code": "doanh_thu", "view": "compare"})]], answer)


# --- Hành động ---------------------------------------------------------------------------------------------------------------------
_WEEKDAY = {"hai": 1, "2": 1, "ba": 2, "3": 2, "tu": 3, "4": 3, "nam": 4, "5": 4, "sau": 5, "6": 5, "bay": 6, "7": 6}


def parse_due(text: str, now: datetime | None = None) -> str | None:
    """Hạn trong câu tiếng Việt: 'trước 5h chiều mai', 'thứ 6', 'hôm nay 15h', 'cuối tuần', '30/12'."""
    # "Mai" viết hoa giữa câu là tên người (Huỳnh Ngọc Mai, chuỗi Sao Mai), không phải ngày mai
    q, now = norm(re.sub(r"\bMai\b", "", text)), now or clock.now()
    day, found = now, False
    m = re.search(r"\bthu (hai|ba|tu|nam|sau|bay|[2-7])\b", q)
    d = re.search(r"\b(\d{1,2})/(\d{1,2})\b", q)
    if re.search(r"\bmai\b", q):
        day, found = now + timedelta(days=1), True
    elif "ngay kia" in q:
        day, found = now + timedelta(days=2), True
    elif re.search(r"hom nay|chieu nay|sang nay|toi nay|trong ngay|cuoi ngay", q):
        found = True
    elif m or "cuoi tuan" in q:
        target = _WEEKDAY[m[1]] if m else 5
        day, found = now + timedelta(days=(target - now.isoweekday()) % 7 or 7), True
    elif d:
        try:
            day = now.replace(month=int(d[2]), day=int(d[1]))
            day, found = (day.replace(year=now.year + 1) if day.date() < now.date() else day), True
        except ValueError:
            pass
    h = re.search(r"\b(\d{1,2})(?:h|:| gio)(\d{2})?", q)
    if not found and not h:
        return None
    hour, minute = (int(h[1]), int(h[2] or 0)) if h else ((9, 0) if "sang" in q else (17, 0))
    if h and hour < 12 and re.search(r"chieu|toi", q) or h and hour < 7 and "sang" not in q:
        hour += 12
    if hour > 23 or minute > 59:
        return None
    out = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if not found and out <= now:
        out += timedelta(days=1)
    return out.isoformat()


def find_person(text: str) -> dict | None:
    """Nhân viên được nhắc tới: khớp họ tên đầy đủ trước, rồi tới tên gọi (từ cuối), viết hoa trong câu."""
    q = f" {norm(text)} "
    emps = db.list_employees()
    for e in emps:
        if f" {norm(e['name'])} " in q:
            return e
    last = {norm(e["name"]).split()[-1]: e for e in emps}
    called = re.match(r"\W*@?(\w+) (oi|nhe|a)\b", q)            # "Long ơi, ..."
    if called and called[1] in last:
        return last[called[1]]
    # Tên gọi viết hoa đứng một mình; "Quảng Nam", "Sao Mai", "Miền Nam" là cụm tên riêng khác
    words = re.findall(r"\w+|[^\w\s]", text)
    lead = "giao nhac nho bao hoi cua cho anh chi em bac va voi ve".split()       # "Giao Long ...", "Anh Long ..."
    alone = {norm(w) for i, w in enumerate(words) if w[0].isupper()
             and not (i and words[i - 1][0].isupper() and norm(words[i - 1]) not in lead) and not (i + 1 < len(words) and words[i + 1][0].isupper())}
    # "chị Hương" viết thường: so cả dấu, để "ảnh hưởng" không thành anh Hương
    named = {w for w in re.findall(r"\b(?:anh|chị|em)\s+(\w+)", text.lower())}
    hits = [e for k, e in last.items() if k in alone or e["name"].split()[-1].lower() in named]
    return hits[0] if len(hits) == 1 else None


def find_conversation(text: str) -> dict | None:
    q = zalo._squash(text)
    convs = sorted(zalo.list_conversations(True), key=lambda c: -len(c["name"]))
    alias = {"bld": "ban lanh dao", "kinh doanh": "kinh doanh", "san xuat": "san xuat", "nha may": "san xuat",
             "ke toan": "ke toan", "cong no": "ke toan", "hotline": "hotline"}
    for c in convs:
        if zalo._squash(c["name"]) in q:
            return c
    for word, key in alias.items():
        if re.search(rf"\b(nhom )?{word}\b", q):
            hit = next((c for c in convs if key in zalo._squash(c["name"]) and c["kind"] == "group"), None)
            if hit:
                return hit
    return None


def _approved(content: Any) -> Any:
    """Kết quả hành động đã duyệt có vài dòng chữ đứng trước JSON; lấy phần JSON, không có thì giữ nguyên chữ."""
    for line in reversed(str(content).splitlines()) if str(content).startswith("Người dùng đã duyệt.") else ():
        try:
            return json.loads(line)
        except ValueError:
            continue
    return content


def _done(verb: str) -> Callable[[Results], str]:
    def answer(r: Results) -> str:
        last = r[-1][2] if r else ""
        if isinstance(last, Failed):
            return f"Chưa làm được: {last[:300]}"
        if isinstance(last, str) and re.search("Bỏ qua|chưa duyệt", last):
            return "Em đã bỏ qua, không thực hiện."
        return verb
    return answer


_DUE_WORDS = (r"\s*\b(trước|trong|vào|lúc|hạn|chậm nhất|muộn nhất)?\s*(\d{1,2}\s*(h|giờ|:)\s*\d{0,2})?\s*"
              r"(sáng|trưa|chiều|tối)?\s*(ngày mai|ngày kia|(?-i:mai)|hôm nay|nay|trong ngày|cuối ngày|cuối tuần|"
              r"thứ (hai|ba|tư|năm|sáu|bảy|[2-7])( tuần sau)?|\d{1,2}/\d{1,2})?\s*(nhé|nha|giúp anh|giúp em|ạ)?[.!]?\s*$")


def _create_task(text: str) -> Intent | None:
    who = find_person(text)
    m = re.match(r"\s*(?:em |trợ lý ơi,? )?(?:giao(?: việc)?|nhắc|bảo|yêu cầu|tạo việc)\s*:?\s*(.+)", text, re.I | re.S)
    if not m:
        return None
    body = m[1].strip()
    if (place := re.search(r"\s*,?\s*(?:và\s+)?(?:nhắc\s+)?(?:ở|trong|vào)\s+nhóm\s+[\w ]+[.!]?\s*$", body, re.I)):
        body = body[:place.start()]
    if who:
        short = who["name"].split()[-1]
        name = rf"(?:cho\s+)?(?:anh\s+|chị\s+|em\s+)?(?:{re.escape(who['name'])}|{re.escape(short)})\b\s*:?\s*"
        body = re.sub(name, "", body, count=1, flags=re.I)
    title = re.sub(_DUE_WORDS, "", body, flags=re.I).strip(" ,.;:") or body
    title = re.sub(r"^(việc|phải|là)\s+", "", title, flags=re.I)
    item: dict[str, Any] = {"title": title[0].upper() + title[1:], "due_at": parse_due(text),
                            "type": "giao_viec" if who else "nhac_hen" if parse_due(text) else "giao_viec"}
    if who:
        item["assignee"] = who["name"]
    if (c := find_conversation(text)):
        item["conversation"] = c["name"]
    return Intent([[("create_tasks", {"items": [item]})]],
                  _done("Đã ghi việc. Em sẽ tự nhắc trước hạn và báo anh/chị nếu trễ. [Mở bảng việc](page:tasks)"))


def _send(text: str) -> Intent | None:
    conv = find_conversation(text)
    person = None if conv else find_person(text)
    if not conv and person:
        direct = [c for c in zalo.list_conversations(True) if c["kind"] == "direct" and db.norm(c["name"]) == norm(person["name"])]
        conv = direct[0] if direct else next((c for c in zalo.list_conversations(True) if "lanh dao" in norm(c["name"])), None)
    if not conv:
        return Intent([], lambda r: "Anh/chị muốn nhắn vào nhóm nào ạ? Các nhóm em gửi được: "
                      + ", ".join(c["name"] for c in zalo.list_conversations(True) if c["notify"]) + ".")
    m = re.search(r":\s*(.+)$", text, re.S) or re.search(r"\b(?:là|rằng|nhắc|bảo|báo)\s+(.+)$", text, re.S)
    msg = (m[1] if m else re.sub(r"^\s*nhắn\s+(cho\s+|vào\s+)?(nhóm\s+)?", "", text, flags=re.I)).strip()
    head = "Em là trợ lý, nhắn thay CEO:"
    body = f"{head}\n- {msg[0].upper()}{msg[1:]}" + ("" if msg.endswith((".", "!", "?")) else ".")
    if person:
        body = f"{person['name']} ơi, " + body[0].lower() + body[1:]
    return Intent([[("send_zalo", {"conversation": conv["name"], "text": body})]],
                  _done(f"Đã xếp tin gửi vào **{conv['name']}**. [Xem hàng đợi gửi](page:outbox)"))


def _decided(text: str) -> Intent | None:
    """'Đồng ý việc #3: ...' / 'Không đồng ý việc #3: ...' -> báo người đề xuất và đóng việc."""
    m = re.match(r"\s*(khong dong y|tu choi|dong y|duyet)\s*(?:viec)?\s*#(\d+)", norm(text))
    t = tasks.get_task(int(m[2])) if m else None
    if not m or not t:
        return None
    yes = m[1] in ("dong y", "duyet")
    note = re.search(r"\bghi chú\s*:\s*(.+)$", text, re.I | re.S)
    verdict = "đồng ý" if yes else "không đồng ý"
    conv = next((c for c in zalo.list_conversations(True) if "lanh dao" in norm(c["name"])), None)
    body = f"{t.get('assigner') or 'Các bộ phận'} ơi, CEO {verdict}: {t['title']}."
    body += (f"\n- Ghi chú của CEO: {note[1].strip()}" if note else "") + ("\n- Triển khai và báo lại kết quả trong nhóm nhé." if yes
                                                                     else "\n- Dừng phương án này, đề xuất lại hướng khác nhé.")
    calls: list[Call] = [("send_zalo", {"conversation": conv["name"], "text": body})] if conv else []
    calls.append(("update_task", {"task_id": t["id"], "status": "done", "note": f"CEO {verdict}"}))
    return Intent([calls], _done(f"Đã ghi nhận quyết định **{verdict}**, báo người đề xuất và đóng việc #{t['id']}."))


def _filter_mail(_: str) -> Intent:
    def decide(r: Results) -> list[Call]:
        out = []
        for m in _rows(_get(r, "get_pending_emails"), "emails", "items"):
            q = norm(f"{m.get('subject')} {m.get('body') or m.get('body_text') or ''}")
            if re.search(r"khuyen mai|giam \d+%|uu dai|unsubscribe", q):
                out.append({"id": m["id"], "action": "discard", "note": "quảng cáo"})
            else:
                bill = re.search(r"hoa don|thanh toan", q)
                first = (m.get("body") or m.get("body_text") or m["subject"]).strip().split("\n\n")
                text = " ".join(next((x for x in first if len(x) > 60), first[0]).split())
                out.append({"id": m["id"], "action": "keep", "category": "tai_chinh" if bill else "khach_hang",
                            "summary": text[:220], "important": not bill or "han" in q.split()})
        return [("filter_emails", {"decisions": out})] if out else []

    def answer(r: Results) -> str:
        if not any(n == "filter_emails" for n, *_ in r):
            return "Không còn email nào chờ lọc."
        return _done("Đã lọc xong. Email giữ lại đã vào kho hỏi đáp. [Xem email](page:reports)")(r)

    return Intent([[("get_pending_emails", {"limit": 20})], decide], answer)


def _schedule(text: str) -> Intent:
    q = norm(text)
    h = re.search(r"\b(\d{1,2})(?:h|:| gio)(\d{2})?", q)
    hour = int(h[1]) if h else 7
    if h and hour < 12 and re.search(r"chieu|toi", q):
        hour += 12
    days = [_WEEKDAY[x] for x in re.findall(r"\bthu (hai|ba|tu|nam|sau|bay|[2-7])\b", q)]
    what = re.sub(r"^\s*(đặt lịch|lên lịch|tạo lịch)\s*:?\s*", "", text, flags=re.I).strip()
    args: dict[str, Any] = {"preset": "custom", "name": what[:60], "times": [f"{hour:02d}:{int((h and h[2]) or 0):02d}"],
                            "instructions": what}
    if days:
        args["weekdays"] = sorted(set(days))
    return Intent([[("save_report_schedule", args)]],
                  _done("Đã đặt lịch. Tới giờ em tự tổng hợp và gửi qua Zalo. [Xem lịch tự động](page:schedules)"))


def _reply_mail(text: str) -> Intent:
    topic = re.sub(r"^\s*(soạn|viết)\s*(giúp anh|giúp em|cho anh)?\s*(thư|email|mail)?\s*(trả lời|gửi)?\s*", "", text, flags=re.I).strip()

    def draft(r: Results) -> list[Call]:
        found = _rows(_get(r, "search_reports"), "results", "reports")
        src = found[0] if found else None
        to, subject, name = "", topic or "Trao đổi công việc", "anh/chị"
        if src:
            to, name = src.get("sender_email") or "", src.get("employee_name") or src.get("sender_name") or name
            subject = "Re: " + re.sub(r"^(re:\s*)+", "", src["subject"], flags=re.I)
        body = (f"Chào {name},\n\nTôi đã đọc thông tin về nội dung này" + (f": {src.get('summary')}" if src else ".")
                + "\n\nÝ kiến của tôi:\n- [điền quyết định]\n- [điền điều kiện hoặc hạn thực hiện]\n\nĐề nghị phản hồi lại tôi khi đã "
                "triển khai.\n\nTrân trọng.")
        return [("draft_email", {"to": to, "subject": subject, "body": body})]

    return Intent([[("search_reports", {"query": topic or "đề xuất", "limit": 3, "sort": "newest"})], draft],
                  lambda r: "Em đã soạn thư nháp ở trên, anh/chị sửa phần trong ngoặc vuông rồi sao chép hoặc mở bằng ứng dụng thư."
                            "\n\nKhi nối Claude, em sẽ viết trọn nội dung theo đúng ý và dữ liệu.")


_STOPWORDS = set("co gi khong nao the la thi va voi cho cua ve anh em chi toi minh cac nhung nhu dang da se duoc hay xem giup "
                 "tinh hinh sao roi a nhe oi tro ly bao nhieu ai khi hom nay qua tuan thang cong ty tom tat ke kiem tra tim tat ca moi "
                 "nhat van de hien tai toan bo phan tich danh gia tai vi ra den gio".split())


def _action(text: str) -> Intent | None:
    """Câu ra lệnh (giao việc, nhắn hộ, đặt lịch...); None nếu là câu hỏi."""
    from . import offline_ceo

    q = norm(text)
    has = lambda p: re.search(p, q) is not None  # noqa: E731
    if (own := offline_ceo.action(text)):
        return own
    if has(r"^\s*(dat|len|tao) lich|moi (sang|chieu|ngay|tuan)|hang (ngay|tuan)"):
        return _schedule(text)
    if has(r"^\s*(tro ly oi,? )?nhan (cho|vao|nhom|tin|anh|chi|ban|cac)|^\s*gui (tin|zalo)"):
        return _send(text)
    if has(r"^\s*(em |tro ly oi,? )?(giao|nhac|bao|yeu cau|tao viec)\b") and (made := _create_task(text)):
        return made
    if has(r"^\s*(soan|viet)\b.*\b(thu|email|mail|tra loi)"):
        return _reply_mail(text)
    if has(r"loc (email|thu|mail)|email cho (loc|duyet)"):
        return _filter_mail(text)
    if made := _decided(text):
        return made
    if m := re.match(r"\s*(xong|huy)\s*(?:viec)?\s*#?(\d+)", q):
        return Intent([[("update_task", {"task_id": int(m[2]), "status": "done" if m[1] == "xong" else "cancelled"})]],
                      _done(f"Đã cập nhật việc #{m[2]}."))
    return None


def detect(text: str, actions: bool = True) -> Intent:
    from . import offline_ceo

    q = norm(text)
    has = lambda p: re.search(p, q) is not None  # noqa: E731
    if actions and (cmd := _action(text)):
        return cmd
    if (own := offline_ceo.question(text)):
        return own
    if has(r"can (toi|anh|em|minh)? ?(quyet|duyet)|cho (toi|anh)? ?(quyet|duyet)|quyet dinh gi|can quyet"):
        return _decisions(text)
    if has(r"dai phuc"):
        return _topic("Đại Phúc", "hợp đồng Đại Phúc")
    if has(r"hotline") and has(r"phan hoi|tra loi|xu ly"):
        return _unanswered_cases(text)
    if has(r"suneye|hotline|ty le loi|chat luong|khieu nai|bao hanh"):
        return _quality(text)
    if has(r"\bnpp thanh cong|\bthanh cong\b.*\bno\b|\bno\b.*\bthanh cong\b"):
        return _topic("Thành Công", "công nợ NPP Thành Công")
    if has(r"cong no|no qua han"):
        return _debt(text)
    if has(r"doanh (so|thu)|ban hang|mien (bac|trung|nam)|so lieu kinh doanh"):
        return _sales(text)
    if has(r"nop bao cao|chua nop|bao cao ngay"):
        return _submissions(text)
    if has(r"giao ban|chuan bi (cuoc )?hop|cuoc hop"):
        return _meeting(text)
    if (p := find_person(text)):
        return _person(p["name"], p["email"])
    if has(r"viec|qua han|deadline|den han"):
        return _agenda(text)
    if has(r"hom nay|diem tin|tinh hinh|tom tat|co gi moi|tong hop|chao buoi sang|sang nay"):
        return _brief(text)
    names = [" ".join(g) for up, g in groupby(re.findall(r"\w+", text), lambda w: w[0].isupper()) if up]
    proper = max(names, key=len, default="")            # "Đối thủ Hoàng Quang đang làm gì": tìm theo tên riêng
    if " " in proper:
        return _topic(proper, proper)
    words = [w for w in re.findall(r"\w+", text) if norm(w) not in _STOPWORDS]
    return _topic(" ".join(words[:5]), " ".join(words[:5])) if words else _brief(text)


# --- Lớp Provider ---------------------------------------------------------------------------------------------------------------------
def _history(messages: list[dict]) -> tuple[str, bool, int, Results]:
    """Câu hỏi gần nhất, có được làm hành động không, số vòng công cụ đã chạy và kết quả của chúng."""
    start, question, actions = 0, "", True
    for i, m in enumerate(messages):
        texts = [b["text"] for b in m["content"] if b.get("type") == "text"] if m["role"] == "user" else []
        if texts:
            start, question = i, texts[-1].split("]\n", 1)[-1]
            actions = not texts[-1].startswith(REPORT_TAG)
    calls: dict[str, tuple[str, dict]] = {}
    results: Results = []
    rounds = 0
    for m in messages[start + 1:]:
        for b in m["content"]:
            if b.get("type") == "tool_use":
                calls[b["id"]] = (b["name"], b["input"])
            elif b.get("type") == "tool_result":
                try:
                    data = Failed(b["content"]) if b.get("is_error") else json.loads(b["content"])
                except ValueError:
                    data = _approved(b["content"])
                results.append((*calls[b["tool_use_id"]], data))
        rounds += m["role"] == "assistant"
    return question, actions, rounds, results


def next_step(messages: list[dict]) -> tuple[list[Call], str]:
    """(công cụ gọi tiếp, câu trả lời) — có công cụ thì chưa trả lời."""
    question, actions, rounds, results = _history(messages)
    intent = detect(question, actions)
    done = 0
    for step in intent.steps:
        calls = step(results) if callable(step) else step
        if not calls:
            continue
        if done == rounds:
            return calls, ""
        done += 1
    return [], intent.answer(results)


class OfflineProvider:
    name = "offline"
    model = "offline"

    def __init__(self, delay: float = 0.018):
        self.delay = delay

    async def stream(self, system: str, tools: list[dict], messages: list[dict]) -> AsyncIterator[TextDelta | Status | Reply]:
        yield Status("Đang chọn nguồn dữ liệu cần xem")
        calls, text = await asyncio.to_thread(next_step, messages)
        await asyncio.sleep(self.delay * 15)
        if calls:
            yield Reply([{"type": "tool_use", "id": f"off_{len(messages)}_{i}", "name": n, "input": a}
                         for i, (n, a) in enumerate(calls)], "tool_use")
            return
        for part in re.findall(r"\S+\s*|\s+", text):
            yield TextDelta(part)
            await asyncio.sleep(self.delay)
        yield Reply([{"type": "text", "text": text}], "end_turn")
