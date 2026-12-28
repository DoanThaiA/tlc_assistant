"""Bộ não mô phỏng, phần việc riêng của CEO: lịch họp, sổ CEO, khách hàng, dòng tiền, dự báo, rủi ro, tải việc, văn bản."""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta
from typing import Any

from .. import clock, db
from ..ceo import cash, customers, meetings
from ..db import norm
from . import offline_sources
from .offline import (_DUE_WORDS, _dm, _done, _get, _mail, _msg, _rows, _task, _topic, Call, Failed, find_person,
                      Intent, money, parse_due, pct, Results)


def _failed(r: Results, name: str) -> str | None:
    x = _get(r, name)
    return str(x) if isinstance(x, Failed) else None


def _vi(v: float | None, unit: str = "%") -> str:
    return str(v).replace(".", ",") + unit


def span(text: str) -> tuple[str, str, str] | None:
    """Khoảng ngày nói trong câu: (từ, đến, cách gọi)."""
    q, today = norm(re.sub(r"\bMai\b", "", text)), clock.now().date()
    monday = today - timedelta(days=today.weekday())
    first = today.replace(day=1)
    prev = (first - timedelta(days=1)).replace(day=1)
    end = lambda d: d.replace(day=calendar.monthrange(d.year, d.month)[1])  # noqa: E731
    out: tuple[date, date, str] | None = None
    if "tuan truoc" in q or "tuan qua" in q:
        out = monday - timedelta(days=7), monday - timedelta(days=1), "tuần trước"
    elif re.search(r"tuan (sau|toi)", q):
        out = monday + timedelta(days=7), monday + timedelta(days=13), "tuần sau"
    elif "tuan" in q:
        out = monday, monday + timedelta(days=6), "tuần này"
    elif re.search(r"thang (truoc|qua)", q):
        out = prev, end(prev), "tháng trước"
    elif "thang nay" in q:
        out = first, end(first), "tháng này"
    elif (due := parse_due(text)):
        d = datetime.fromisoformat(due).date()
        out = d, d, "hôm nay" if d == today else "ngày mai" if d == today + timedelta(days=1) else f"ngày {d:%d/%m}"
    return (out[0].isoformat(), out[1].isoformat(), out[2]) if out else None


# --- Lịch họp ------------------------------------------------------------------------------------------------------------------
def _meeting_line(m: dict, day: bool = False) -> str:
    extra = [m.get("place"), ", ".join((m.get("attendees") or [])[:4])]
    return (f"- **{m['when'] if day else m['time']}** [{m['title']}](meeting:{m['id']})"
            + "".join(f", {x}" for x in extra if x) + (". **Trùng giờ với cuộc khác**" if m.get("clash") else "")
            + (f"\n  Cần chốt: {m['goal']}" if m.get("goal") else ""))


def calendar_view(text: str) -> Intent:
    df, dt, label = span(text) or (db.today(), db.today(), "hôm nay")
    half = "chiều" if re.search(r"\bchieu\b", norm(text)) else "sáng" if re.search(r"\bsang (nay|mai)\b", norm(text)) else ""

    def answer(r: Results) -> str:
        if (bad := _failed(r, "get_meetings")):
            return bad
        rows = [m for m in _rows(_get(r, "get_meetings"), "meetings") if not half or (m["start_at"][11:13] >= "12") == (half == "chiều")]
        when = f"{half} {label}".strip()
        due = [] if half else _rows(_get(r, "list_tasks"), "tasks", "items")
        due = [t for t in due if (t.get("due_at") or "")[:10] <= dt and t["due_at"]]
        if not rows:
            free = _rows(_get(r, "find_free_time"), "slots")
            head = f"{when.capitalize()} anh/chị không có cuộc họp nào trong lịch."
            head += f" Giờ trống gần nhất: {free[0]['from']}–{free[0]['to']} {free[0]['weekday']} {_dm(free[0]['day'])}." if free else ""
        else:
            head = f"{when.capitalize()} có **{len(rows)} cuộc họp**:\n\n" + "\n".join(_meeting_line(m, df != dt) for m in rows)
        if due:
            head += "\n\n### Việc chờ anh/chị quyết trong khoảng này\n" + "\n".join(f"- {_task(t)}" for t in due[:5])
        coming = next((m for m in rows if m["status"] == "planned" and not m["past"]), None)
        if coming:
            head += f"\n\nCần hồ sơ đọc trước, nhắn em: \"Chuẩn bị cuộc họp {coming['title']}\"."
        return head

    return Intent([[("get_meetings", {"date_from": df, "date_to": dt}), ("find_free_time", {"date_from": max(df, db.today())}),
                    ("list_tasks", {"type": "sep_can_lam", "limit": 10})]], answer)


def free_time(text: str) -> Intent:
    m = re.search(r"(\d+)\s*(phut|tieng|gio)\b", norm(text))
    minutes = int(m[1]) * (1 if m[2] == "phut" else 60) if m else 60
    s = span(text)
    start = max(s[0], db.today()) if s else None

    def answer(r: Results) -> str:
        if (bad := _failed(r, "find_free_time")):
            return bad
        days: dict[str, list[str]] = {}
        for x in _rows(_get(r, "find_free_time"), "slots"):
            if not s or x["day"] <= s[1]:
                days.setdefault(f"{x['weekday']} {_dm(x['day'])}", []).append(f"{x['from']}–{x['to']}")
        if not days:
            return f"Không còn khoảng trống nào đủ {minutes} phút" + (f" trong {s[2]}." if s else ".")
        return (f"Các khoảng trống từ {minutes} phút trở lên:\n\n" + "\n".join(f"- **{d}**: {', '.join(v)}" for d, v in days.items())
                + "\n\nChọn được giờ thì nhắn em: \"Đặt lịch họp với ... lúc ...\".")

    return Intent([[("find_free_time", {"days": 5, "minutes": max(15, min(minutes, 480))} | ({"date_from": start} if start else {}))]], answer)


def _people_in(text: str) -> list[str]:
    """Mọi nhân viên được nhắc: 'với Dũng, Hà và chị Mai'."""
    out = [p["name"] for part in re.split(r",|;|\bvà\b|\bvới\b|\bcùng\b", text) if (p := find_person(part))]
    return list(dict.fromkeys(out))


def _pick_meeting(text: str) -> dict | None:
    """Cuộc họp sắp tới hợp với câu nói nhất: theo mã, theo khách, theo tên cuộc họp; không rõ thì cuộc gần nhất."""
    coming = [m for m in meetings.listing(db.today(), status="planned") if not m["past"]]
    if (n := re.search(r"#(\d+)", text)):
        return next((m for m in coming if m["id"] == int(n[1])), None)
    clients = {c["name"] for c in customers.mentioned(text)}
    if clients:
        return next((m for m in coming if m["customer"] in clients), None)
    words = set(norm(text).split()) - set("chuan bi cho cuoc hop gap lich doi huy sang lan toi truoc khi vao voi em anh giup toi ngay mai hom nay sap".split())
    score = lambda m: len(words & set(norm(m["title"] + " " + " ".join(m["attendees"])).split()))  # noqa: E731
    best = max(coming, key=score, default=None)
    return best if best and score(best) else None if words else coming[0] if coming else None


def book(text: str) -> Intent:
    start = parse_due(text)
    if not start or not re.search(r"\b\d{1,2}\s*(h|:|gio)", norm(text)):
        return Intent([], lambda r: "Anh/chị muốn họp lúc mấy giờ, ngày nào ạ? Ví dụ: \"Đặt lịch họp với Dũng 9h sáng thứ 4\".")
    who, client = _people_in(text), customers.mentioned(text)
    core = re.sub(r"^\s*(em\s+)?(đặt|lên|xếp|tạo|thêm)?\s*(giúp\s+(anh|em|tôi)\s+)?(lịch\s+)?", "", text, flags=re.I)
    note = re.search(r"\b(?:để|về việc|bàn(?: về)?|nội dung)\s*:?\s+(.+)$", core, re.I)
    goal = re.sub(_DUE_WORDS, "", note[1], flags=re.I).strip(" ,.") if note else None
    title = re.sub(_DUE_WORDS, "", core[:note.start()] if note else core, flags=re.I).strip(" ,.:") or "Họp"
    title = re.sub(r"\s*(lúc|vào|ngày|sáng|chiều)?\s*\d{1,2}\s*(h|:|giờ)\s*\d{0,2}.*$", "", title, flags=re.I).strip(" ,.:") or "Họp"
    minutes = re.search(r"(\d+)\s*phut", norm(text))
    args: dict[str, Any] = {"title": title[0].upper() + title[1:], "start_at": start}
    args |= {"attendees": who} if who else {}
    args |= {"customer": client[0]["name"]} if client else {}
    args |= {"goal": goal[0].upper() + goal[1:]} if goal else {}
    args |= {"minutes": int(minutes[1])} if minutes else {}
    return Intent([[("save_meeting", args)]], _done("Đã đặt lịch, em sẽ nhắc trước 30 phút. [Mở lịch họp](page:meetings)\n\nNgười dự chưa được báo. Cần báo thì "
                                                     "nhắn em: \"nhắn nhóm Ban Lãnh Đạo: ...\"."))


def change(text: str, cancel: bool) -> Intent:
    m = _pick_meeting(text)

    def answer(r: Results) -> str:                                   # đọc từ kết quả: huỷ xong thì lịch không còn cuộc đó nữa
        x = _get(r, "save_meeting")
        if not r:
            return "Em không tìm thấy cuộc họp đó trong lịch sắp tới. [Mở lịch họp](page:meetings)"
        return _done(f"Đã {'huỷ' if cancel else 'dời'} **{x['title']}** ({x['when']}). [Mở lịch họp](page:meetings)" if isinstance(x, dict) and x else "")(r)

    if not m:
        return Intent([], answer)
    if cancel:
        return Intent([[("save_meeting", {"meeting_id": m["id"], "status": "cancelled"})]], answer)
    start = parse_due(text)
    if not start:
        return Intent([], lambda r: f"Dời **{m['title']}** ({m['when']}) sang lúc nào ạ?")
    if not re.search(r"\b\d{1,2}\s*(h|:|gio)", norm(text)):          # chỉ đổi ngày, giữ giờ cũ
        start = start[:10] + m["start_at"][10:]
    return Intent([[("save_meeting", {"meeting_id": m["id"], "start_at": start})]], answer)


def prepare(text: str) -> Intent | None:
    m = _pick_meeting(text)
    if not m:
        return None

    def answer(r: Results) -> str:
        p = _get(r, "prepare_meeting")
        if isinstance(p, Failed):
            return str(p)
        c, out = p.get("customer"), [f"**{m['title']}**, {m['when']}" + (f", {m['place']}" if m["place"] else "") + "."]
        if m["goal"]:
            out.append(f"**Cần chốt:** {m['goal']}")
        if c:
            facts = [f"- Mức: **{c['level_name']}**" + (f" ({'; '.join(c['reasons'])})" if c["reasons"] else "")]
            if c["monthly_sales"]:
                facts.append(f"- Doanh số bình quân {money(c['monthly_sales'])}/tháng" + (f", {_vi(c['sales_share_pct'])} doanh thu công ty" if c["sales_share_pct"] else ""))
            facts += [f"- Người liên hệ: {c['contact']}"] if c["contact"] else []
            out.append(f"### Điều phải biết về [{c['name']}](customer:{c['id']})\n" + "\n".join(facts))
            news = sorted([(x["sent_at"], x["summary"] or x["subject"], _mail(x)) for x in c["emails"]]
                          + [(x["sent_at"], x["summary"] or x["text"][:150], _msg(x)) for x in c["zalo"]], reverse=True)[:5]
            if news:
                out.append("### Diễn biến mới nhất\n" + "\n".join(f"- {s} {src}" for _, s, src in news))
            if c["decisions"]:
                out.append("### Lần trước đã quyết\n" + "\n".join(f"- {_dm(d['decided_at'])}: [{d['title']}](journal:{d['id']})" for d in c["decisions"][:3]))
        elif p.get("issues"):
            out.append("### Vấn đề nổi lên trong tuần\n" + "\n".join(f"- {x['summary'] or x['subject']} {_mail(x)}" for x in p["issues"][:5]))
        if p.get("to_decide"):
            out.append("### Anh/chị phải quyết\n" + "\n".join(f"- {_task(t)}" for t in p["to_decide"][:5]))
        if p.get("people"):
            out.append("### Người dự đang nợ việc\n" + "\n".join(
                f"- **{x['name']}**: " + "; ".join(f"[#{t['id']} {t['title']}](task:{t['id']})" + (" (trễ)" if t["overdue"] else "") for t in x["tasks"][:3])
                for x in p["people"]))
        last = p.get("last_time")
        if last:
            out.append(f"### Biên bản lần trước ({_dm(last['start_at'])})\n{last['note'][:500]}")
        out.append("Họp xong, dán biên bản vào đây, em tách thành việc và nhắc từng người.")
        return "\n\n".join(out)

    return Intent([[("prepare_meeting", {"meeting_id": m["id"]})]], answer)


def minutes(text: str) -> Intent | None:
    """'Biên bản họp ...: Dũng làm báo giá trước thứ 5, Huy kiểm tra lô hàng trước 9h mai' -> biên bản + việc."""
    from .rules import _find_tasks

    parts = re.split(r":\s*|\n", text, maxsplit=1)
    body = (parts[1] if len(parts) > 1 else "").strip()
    if len(body) < 20:
        return Intent([], lambda r: "Anh/chị dán nội dung cuộc họp vào sau dấu hai chấm, ví dụ: \"Biên bản họp giao ban: Dũng làm báo giá trước thứ 5, "
                                    "Huy kiểm tra lô hàng trước 9h mai\". Em sẽ tách thành từng việc để anh/chị duyệt.")
    found = _find_tasks({"text": body, "sender": "", "conversation": None, "id": None}, minutes=True)
    items = [{k: t[k] for k in ("title", "assignee", "due_at") if t.get(k)} | {"type": "giao_viec"} for t in found]
    done = [m for m in meetings.listing((clock.now() - timedelta(days=30)).date().isoformat(), db.today(), "planned")
            if m["start_at"] <= clock.now().isoformat()][::-1]
    number = re.search(r"#(\d+)", parts[0])                          # mở từ trang Lịch họp thì có sẵn mã cuộc họp
    named = [m for m in done if m["id"] == int(number[1])] if number else [m for m in done if set(norm(m["title"]).split()) & (set(norm(parts[0]).split()) - {"hop", "bien", "ban", "cuoc"})]
    args: dict[str, Any] = {"text": body, "tasks": items}
    if named:
        args["meeting_id"] = named[0]["id"]
    else:
        title = re.sub(r"^\s*(tóm tắt|ghi lại|ghi|lưu)?\s*(biên bản|nội dung)?\s*(cuộc\s+)?(họp)?\s*(này|sau)?\s*", "", parts[0], flags=re.I).strip()
        args["title"] = "Họp " + title if title else f"Cuộc họp {clock.now():%d/%m}"
    n = f" và tạo {len(items)} việc, em sẽ nhắc từng người trước hạn" if items else ""
    return Intent([[("save_meeting_minutes", args)]], _done(f"Đã lưu biên bản{n}. [Mở lịch họp](page:meetings)"
                                                            + ("" if not items else " · [Bảng việc](page:tasks)")))


# --- Sổ CEO ----------------------------------------------------------------------------------------------------------------------
def write_down(text: str) -> Intent | None:
    q = norm(text)
    kind = ("decision" if re.match(r"\s*(ghi (lai )?(vao so )?)?quyet dinh\b(?! (gi|nao))", q) else
            "remember" if re.match(r"\s*(hay |luon )?(nho (rang|giup|la|cho|:)|ghi nho|luon nho|tu (gio|nay))", q) else
            "note" if re.match(r"\s*(ghi chu|ghi lai|luu y tuong|note)\b", q) else None)
    if not kind:
        return None
    body = re.sub(r"^\s*(hãy\s+|luôn\s+)?(ghi(?: lại| chú| nhớ)?(?: vào sổ)?|nhớ(?: rằng| giúp| là)?|lưu ý tưởng|note)?\s*(quyết định)?\s*:?\s*", "", text, flags=re.I)
    if kind == "remember" and re.match(r"\s*tu (gio|nay)", q):
        body = text
    body = body.strip()
    if len(body) < 4:
        return Intent([], lambda r: "Anh/chị muốn ghi điều gì ạ? Viết ngay sau dấu hai chấm giúp em.")
    why = re.search(r"[,.]?\s*\b(?:vì|lý do(?: là)?:?)\s+(.+)$", body, re.I)
    args: dict[str, Any] = {"kind": kind, "title": (body[:why.start()] if why and kind == "decision" else body).strip(" ,")}
    args["title"] = args["title"][0].upper() + args["title"][1:]
    if why and kind == "decision":
        args["detail"] = why[1][0].upper() + why[1][1:]
    end = {"decision": "Đã ghi vào sổ quyết định. Hai tuần nữa em nhắc anh/chị nhìn lại kết quả.", "note": "Đã ghi chú.",
           "remember": "Đã nhớ. Em áp dụng từ hội thoại mới trở đi."}[kind]
    return Intent([[("save_journal", args)]], _done(end + " [Mở sổ CEO](page:journal)"))


def journal_view(text: str) -> Intent:
    q, s = norm(text), span(text)
    due = bool(re.search(r"nhin lai|toi luc xem lai|xem lai quyet dinh|ket qua .*quyet dinh", q))
    kind = "note" if re.search(r"ghi chu|y tuong", q) else "remember" if re.search(r"dang nho|ghi nho", q) else "decision"
    args = ({"due_review": True} if due else {"kind": kind}) | ({"date_from": s[0], "date_to": s[1]} if s and not due else {})
    client = customers.mentioned(text)
    if client:
        args["q"] = client[0]["name"]

    def answer(r: Results) -> str:
        if (bad := _failed(r, "get_ceo_journal")):
            return bad
        rows, name = _rows(_get(r, "get_ceo_journal"), "items"), {"note": "ghi chú", "remember": "điều em đang nhớ"}.get(kind, "quyết định")
        where = (f" về {client[0]['name']}" if client else "") + (f" trong {s[2]}" if s and not due else "")
        if not rows:
            return f"Trong sổ chưa có {name} nào{where}." if not due else "Chưa có quyết định nào tới ngày nhìn lại."
        out = [f"Có **{len(rows)} {name}{' tới lúc nhìn lại' if due else ''}**{where}:"]
        for x in rows[:10]:
            line = f"- {_dm(x['decided_at'])}: **[{x['title']}](journal:{x['id']})**"
            line += f"\n  Kỳ vọng: {x['expected']}" if x.get("expected") else f". {x['detail'].splitlines()[0]}" if x.get("detail") else ""
            line += (f"\n  Kết quả: {x['rating_name']}. {x.get('outcome') or ''}" if x.get("rating_name") else
                     f"\n  Nhìn lại ngày {_dm(x['review_at'])}" + (", **đã tới hạn**" if x.get("due_review") else "") if x.get("review_at") else "")
            out.append(line)
        return "\n".join([out[0], "", *out[1:]]) + "\n\n[Mở sổ CEO](page:journal)"

    return Intent([[("get_ceo_journal", args)]], answer)


# --- Khách hàng --------------------------------------------------------------------------------------------------------------------
def customer_list(text: str) -> Intent:
    q = norm(text)
    quiet = bool(re.search(r"lau|chua (lien he|trao doi|gap|goi)|im lang", q))
    args: dict[str, Any] = {"quiet_days": customers.QUIET_DAYS} if quiet else {}
    if re.search(r"nha cung cap|\bncc\b", q):
        args["kind"] = "ncc"

    def answer(r: Results) -> str:
        if (bad := _failed(r, "get_customers")):
            return bad
        d = _get(r, "get_customers")
        rows = [c for c in d.get("customers", []) if args.get("kind") or c["kind_name"] != customers.KINDS["ncc"]]
        if not rows:
            return ("Khách nào cũng có trao đổi trong 3 tuần gần đây." if quiet else "Chưa có khách hàng nào trong danh sách.") + " [Mở trang Khách hàng](page:customers)"
        if quiet:
            return (f"Có **{len(rows)} khách im lặng quá {customers.QUIET_DAYS} ngày**:\n\n" + "\n".join(
                f"- **[{c['name']}](customer:{c['id']})**, lần cuối {_dm(c.get('last_contact')) or 'chưa thấy'}"
                + (f", doanh số {money(c['monthly_sales'])}/tháng" if c.get("monthly_sales") else "") + (f". Phụ trách: {c['owner']}" if c.get("owner") else "")
                for c in rows) + f"\n\nNên để người phụ trách gọi hỏi thăm trước. Nhắn em: \"Giao {(rows[0].get('owner') or 'Dũng').split()[-1]} gọi {rows[0]['name']} "
                "trước 17h mai\".")
        bad_ones = [c for c in rows if c["level_name"] == customers.LEVELS["red"]]
        watch = [c for c in rows if c["level_name"] == customers.LEVELS["amber"]]
        out = [f"**{len(bad_ones)} khách cần xử lý ngay**, {len(watch)} khách cần để ý, {len(rows) - len(bad_ones) - len(watch)} khách ổn."]
        for c in bad_ones:
            share = f", chiếm {_vi(c['sales_share_pct'])} doanh thu" if c.get("sales_share_pct") else ""
            out.append(f"**[{c['name']}](customer:{c['id']})**{share}: {'; '.join(c['reasons'])}." + (f" Mới nhất: {c['recent']}" if c.get("recent") else ""))
        if watch:
            out.append("### Cần để ý\n" + "\n".join(f"- [{c['name']}](customer:{c['id']}): {'; '.join(c['reasons'])}" for c in watch[:6]))
        return "\n\n".join(out)

    return Intent([[("get_customers", args)]], answer)


def customer_profile(name: str, stop: bool = False) -> Intent:
    """stop: hỏi 'nếu ngừng bán cho khách này thì sao'."""
    def answer(r: Results) -> str:
        c = _get(r, "get_customer")
        if isinstance(c, Failed):
            return str(c)
        owed, sales = c["debt_overdue"] or 0, c["monthly_sales"] or 0
        link = f"[{c['name']}](customer:{c['id']})"
        if stop:
            out = [f"Nếu ngừng bán cho **{link}**, mỗi tháng mất khoảng **{money(sales)}** doanh số"
                   + (f", bằng {_vi(c['sales_share_pct'])} doanh thu công ty." if c["sales_share_pct"] else ".") if sales else
                   f"Hồ sơ **{link}** chưa có doanh số tháng nên em chưa tính được phần mất."]
            if owed:
                out.append(f"### Phần tiền\n- Đang nợ quá hạn **{money(owed)}**" + (f", {c['debt_days']} ngày" if c["debt_days"] else "")
                           + (f"\n- Đã vượt hạn mức {money(owed - c['credit_limit'])}" if c["credit_limit"] and owed > c["credit_limit"] else "")
                           + (f"\n- Khoản nợ này bằng {_vi(round(owed / sales, 1), '')} tháng doanh số: bán tiếp mà không thu được thì phần rủi ro tăng nhanh hơn phần lãi" if sales else ""))
            coming = [i for i in c["cash"] if i["kind"] == "in"]
            if coming:
                out.append("### Tiền đang chờ về\n" + "\n".join(f"- {_dm(i['day'])}: {money(i['amount'])}" + ("" if i["certain"] else ", chưa chắc") for i in coming)
                           + "\n\nDừng hẳn có thể làm khách chậm trả khoản này.")
            out.append("### Nhận định\nPhương án ở giữa: ngừng giao hàng nợ, chỉ giao khi trả tiền trước, tới khi nợ về dưới hạn mức. Giữ được khách mà không tăng rủi ro.")
        else:
            out = [f"**{link}** ({c['kind_name']}{', ' + c['region'] if c['region'] else ''}): **{c['level_name']}**" + (f". {customers.sentence(c['reasons'])}" if c["reasons"] else ".")]
            facts = [f"- Doanh số {money(sales)}/tháng" + (f", {_vi(c['sales_share_pct'])} doanh thu công ty" if c["sales_share_pct"] else "")] if sales else []
            facts += [f"- Nợ quá hạn {money(owed)}" + (f" trên hạn mức {money(c['credit_limit'])}" if c["credit_limit"] else "")] if owed else []
            facts += [f"- Phụ trách: {c['owner']}"] if c["owner"] else []
            facts += [f"- Người liên hệ: {c['contact']}"] if c["contact"] else []
            out += ["\n".join(facts)] if facts else []
        news = sorted([(x["sent_at"], x["summary"] or x["subject"], _mail(x)) for x in c["emails"]]
                      + [(x["sent_at"], x["summary"] or x["text"][:150], _msg(x)) for x in c["zalo"]], reverse=True)[:3 if stop else 6]
        if news:
            out.append("### Mới nhất\n" + "\n".join(f"- {_dm(at)}: {s} {src}" for at, s, src in news))
        if c["tasks"]:
            out.append("### Việc đang mở\n" + "\n".join(f"- {_task(t)}" for t in c["tasks"][:5]))
        if c["decisions"] and not stop:
            out.append("### Đã quyết trước đây\n" + "\n".join(f"- {_dm(d['decided_at'])}: [{d['title']}](journal:{d['id']})" for d in c["decisions"][:4]))
        return "\n\n".join(out)

    return Intent([[("get_customer", {"name": name})]], answer)


# --- Dòng tiền ---------------------------------------------------------------------------------------------------------------------
def _amount(text: str) -> float | None:
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(ty|trieu)\b", norm(text))
    return float(m[1].replace(",", ".")) * (1e9 if m[2] == "ty" else 1e6) if m else None


def _changes(text: str) -> list[dict]:
    """Đọc giả định: 'nếu Thành Công không trả', 'nếu giãn khoản Minh Phát 2 tuần', 'nếu chi thêm 500 triệu'."""
    q, rows = norm(text), cash.items()
    clients = {c["id"] for c in customers.mentioned(text)}
    words = set(q.split())
    named = [i for i in rows if i["customer_id"] in clients] or [
        i for i in rows if len(words & (set(norm(i["label"]).split()) - set("tien tra thu chi thang cho cua va".split()))) >= 2]
    out: list[dict] = []
    skip = re.search(r"khong (tra|ve|thu|tra duoc|chuyen|chi)|chua ve|mat khoan|bo khoan", q)
    shift = re.search(r"(?:gian|doi|lui|cham|tre|hoan)\b.*?(\d+)\s*(ngay|tuan|thang)", q)
    if named and skip:
        out = [{"item_id": i["id"], "skip": True} for i in named if i["kind"] == ("out" if "khong chi" in q else "in")]
    elif named and (shift or re.search(r"\b(gian|doi|lui|cham|hoan)\b", q)):
        days = int(shift[1]) * {"ngay": 1, "tuan": 7, "thang": 30}[shift[2]] if shift else 14
        out = [{"item_id": i["id"], "day": (date.fromisoformat(i["day"]) + timedelta(days=days)).isoformat()} for i in named]
    elif (v := _amount(text)) and re.search(r"(chi|mua|dau tu|tra) (them|ngay)?", q):
        out = [{"label": "Khoản chi giả định", "kind": "out", "amount": v, "day": (parse_due(text) or clock.now().isoformat())[:10]}]
    return out


def cash_view(text: str) -> Intent:
    q = norm(text)
    changes = _changes(text) if re.search(r"\bneu\b|gia su|thi sao", q) else []
    base = _topic("dòng tiền", "dòng tiền")
    weeks = re.search(r"(\d+) tuan", q)

    def answer(r: Results) -> str:
        f = _get(r, "get_cash_forecast")
        tail = base.answer(r)
        if isinstance(f, Failed) or not f.get("ready"):
            got = next((m for m in _rows(_get(r, "get_business_metrics"), "metrics") if m["code"] == "thu_tien"), None)
            return (f"Tiền khách trả 4 tuần gần nhất: **{money(got['value'])}**, {pct(got['change_pct'])}.\n\n" if got else "") + tail
        b, c, w = f["base"], f["cautious"], f.get("what_if")
        say = lambda x: f"thấp nhất **{money(x['low']['amount'])}** ngày {_dm(x['low']['day'])}" + (  # noqa: E731
            f", **dưới mức an toàn {money(f['safe'])}** từ {_dm(x['below_from'])}" if x["below_from"] else f", vẫn trên mức an toàn {money(f['safe'])}")
        if w:
            return "\n\n".join([
                f"Giả sử {'; '.join(w['changes'])}: số dư {say(w)}.",
                "| | Theo dự kiến | Theo giả định |\n|---|---:|---:|\n"
                f"| Thấp nhất | {money(b['low']['amount'])} ({_dm(b['low']['day'])}) | {money(w['low']['amount'])} ({_dm(w['low']['day'])}) |\n"
                f"| Cuối kỳ | {money(b['end'])} | {money(w['end'])} |",
                "Đây chỉ là tính thử, chưa đổi gì trong kế hoạch. [Mở trang Rủi ro & dự báo](page:insights/cash)"])
        out = [f"Hiện có **{money(f['opening'])}** (số liệu ngày {_dm(f['as_of'])}). Theo dự kiến, số dư {say(b)}."]
        if f["uncertain_in"]:
            out.append(f"Có **{money(f['uncertain_in'])} chưa chắc về**. Nếu không về, số dư {say(c)}.")
        big = sorted(f["items"], key=lambda i: -i["amount"])[:7]
        out.append("### Khoản lớn sắp tới\n" + "\n".join(
            f"- {_dm(i['day'])}: {cash.KINDS[i['kind']].lower()} {money(i['amount'])}, {i['label']}" + ("" if i["certain"] else " **(chưa chắc)**")
            for i in sorted(big, key=lambda i: i["day"])))
        late = next((i for i in f["items"] if i["kind"] == "out" and i["day"] <= b["low"]["day"] and re.search(r"minh phat|nha cung cap|ncc", norm(i["label"]))), None)
        if late:
            out.append(f"Thử giả định, nhắn em: \"Nếu giãn khoản {late['label'].split(',')[0]} 2 tuần thì sao?\"")
        news = [x for x in tail.split("\n\n") if x.startswith("### Diễn biến")]
        return "\n\n".join(out + news)

    step: list[Call] = [("get_cash_forecast", {"days": max(7, min(int(weeks[1]) * 7, 120)) if weeks and not changes else 28} | ({"changes": changes} if changes else {}))]
    return Intent([step if changes else step + base.steps[0] + [("get_business_metrics", {})]], answer)  # type: ignore[operator]


def incoming(text: str) -> Intent:
    """Ai sắp trả tiền: các khoản thu theo kế hoạch dòng tiền, kèm khách đang nợ quá hạn."""
    days = 31 if "thang" in norm(text) else 7
    until = (clock.now().date() + timedelta(days=days)).isoformat()

    def answer(r: Results) -> str:
        f = _get(r, "get_cash_forecast")
        rows = [] if isinstance(f, Failed) or not f.get("ready") else [i for i in f["items"] if i["kind"] == "in" and i["day"] <= until]
        owed = sorted((c for c in _rows(_get(r, "get_customers"), "customers") if c.get("debt_overdue")), key=lambda c: -c["debt_overdue"])
        if not rows and not owed:
            return "Chưa có khoản thu nào trong kế hoạch. Thêm ở trang [Dòng tiền](page:insights/cash)."
        out = []
        if rows:
            sure = sum(i["amount"] for i in rows if i["certain"])
            maybe = sum(i["amount"] for i in rows) - sure
            out.append(f"Trong {days} ngày tới dự kiến thu **{money(sure + maybe)}**" + (f", trong đó **{money(maybe)} chưa chắc**." if maybe else "."))
            out.append("\n".join(f"- {_dm(i['day'])}: **{money(i['amount'])}**, {i['label']}" + ("" if i["certain"] else " **(chưa chắc)**") for i in rows))
        if owed:
            out.append("### Đang nợ quá hạn\n" + "\n".join(f"- [{c['name']}](customer:{c['id']}): {money(c['debt_overdue'])}"
                                                        + (f", {c['debt_days']} ngày" if c.get("debt_days") else "") for c in owed[:8]))
        return "\n\n".join(out)

    return Intent([[("get_cash_forecast", {"days": max(days, 14)}), ("get_customers", {})]], answer)


def weekly_report(_: str) -> Intent:
    def answer(r: Results) -> str:
        rows = [x for x in _rows(_get(r, "search_reports"), "results", "reports") if re.search(r"\btuan\b", norm(x["subject"]))]
        if not rows:
            return "Chưa có báo cáo tuần nào trong kho email."
        last = rows[0]["sent_at"][:10]
        new, old = [x for x in rows if x["sent_at"][:10] == last], [x for x in rows if x["sent_at"][:10] != last]
        return "\n\n".join(["Báo cáo tuần gần nhất:\n\n" + "\n".join(f"- {x.get('summary') or x['subject']} {_mail(x)}" for x in new)]
                           + (["### Các tuần trước\n" + "\n".join(f"- {x.get('summary') or x['subject']} {_mail(x)}" for x in old[:6])] if old else []))

    return Intent([[("search_reports", {"query": "tuần", "category": "bao_cao_tuan", "limit": 10, "sort": "newest"})]], answer)


# --- Dự báo, rủi ro, tải việc ----------------------------------------------------------------------------------------------------------
def month_view(text: str) -> Intent:
    q = norm(text)
    code = "don_hang" if "don hang" in q else "san_luong" if "san luong" in q else "thu_tien" if re.search(r"thu tien|tien thu", q) else "doanh_thu"

    def answer(r: Results) -> str:
        f = _get(r, "get_month_forecast")
        if isinstance(f, Failed) or not f.get("ready"):
            return str(f) if isinstance(f, Failed) else f["reason"]
        show = lambda v: money(v) if f["unit"] == "đồng" else f"{v:,.0f} {f['unit']}".replace(",", ".")  # noqa: E731
        out = []
        if f.get("target"):
            ok = f["projected_pct"] >= 100
            out.append((f"**Có**, nhiều khả năng đạt. " if ok else f"**{'Sát nút' if f['projected_pct'] >= 97 else 'Khó đạt'}.** ")
                       + f"Dự báo {f['name'].lower()} tháng {f['month'][:2]} khoảng **{show(f['projected'])}**, bằng **{_vi(f['projected_pct'])}** mục tiêu {show(f['target'])}"
                       + ("." if ok else f", thiếu {show(f['gap'])}."))
        else:
            out.append(f"Dự báo {f['name'].lower()} tháng {f['month'][:2]} khoảng **{show(f['projected'])}**. Chưa đặt mục tiêu nên chưa so được.")
        lines = [f"- Đã có đến {_dm(f['known_to'])}: {show(f['done'])}", f"- Khoảng dao động: {show(f['low'])} đến {show(f['high'])}"]
        if f.get("needed_per_day"):
            lines.append(f"- Còn {f['work_days_left']} ngày làm việc, cần {show(f['needed_per_day'])} mỗi ngày; bình quân 4 tuần qua là {show(f['usual_per_day'])}")
        out.append("\n".join(lines))
        if len(f["by_dim"]) > 1:
            out.append("| Vùng | Đã có | Dự báo cả tháng |\n|---|---:|---:|\n" + "\n".join(f"| {d['dim']} | {show(d['done'])} | {show(d['projected'])} |" for d in f["by_dim"]))
        out.append("Cách tính: số đã có cộng trung bình cùng thứ trong 4 tuần gần nhất cho những ngày còn lại.")
        return "\n\n".join(out)

    return Intent([[("get_month_forecast", {"code": code})], [("show_metric_chart", {"code": code, "view": "trend", "days": 56})]], answer)


_PAGES = {"home": "Bàn điều hành", "insights": "Rủi ro & dự báo", "customers": "Khách hàng", "journal": "Sổ CEO"}


def risk_view(_: str) -> Intent:
    def answer(r: Results) -> str:
        d = _get(r, "get_risks")
        if isinstance(d, Failed):
            return str(d)
        rows = d["risks"]
        if not rows:
            return "Em chưa thấy rủi ro nào vượt ngưỡng trong dữ liệu hiện có."
        top, rest = rows[:4], rows[4:9]
        out = [f"Em thấy **{d['counts'].get('high', 0)} rủi ro mức cao** trong {d['total']} mục. Lớn nhất: **{rows[0]['title']}**."]
        ref = lambda x: f" [xem]({x['ref']})" if x["ref"] else f" [xem](page:{x['page']})"  # noqa: E731
        out += [f"**{i}. {x['title']}** ({x['area_name']})\n{x['why']}{ref(x)}" for i, x in enumerate(top, 1)]
        if rest:
            out.append("### Cần theo dõi\n" + "\n".join(f"- {x['title']}: {x['why']}" for x in rest))
        out.append("Nên bắt đầu từ mục 1. Đào sâu thì hỏi em: \"" + rows[0]["ask"] + "\"")
        return "\n\n".join(out)

    return Intent([[("get_risks", {})]], answer)


def load_view(text: str) -> Intent:
    q = norm(text)
    free, late = bool(re.search(r"\branh\b|con trong", q)), bool(re.search(r"da giao|chua (ai )?(lam|xong)", q))

    def answer(r: Results) -> str:
        d = _get(r, "get_workload")
        if isinstance(d, Failed):
            return str(d)
        rows = d["people"]
        if late:
            who = [p for p in rows if p["overdue"]]
            if not who:
                return "Không có việc nào đã giao mà trễ hạn."
            return (f"**{sum(p['overdue'] for p in who)} việc đã giao đang trễ**, ở {len(who)} người:\n\n" + "\n".join(
                f"- **{p['name']}**: " + "; ".join(f"[#{t['id']} {t['title']}](task:{t['id']})" for t in p["late_titles"]) for p in who)
                + "\n\nMuốn giục, nhắn em: \"nhắn nhóm Ban Lãnh Đạo: báo tiến độ các việc trễ trước 17h\".")
        if free:
            idle = [p for p in rows if p["level"] in ("free", "ok") and p["open"] <= 1]
            return f"**{len(idle)} người** đang có từ 0 đến 1 việc mở trong bảng việc:\n\n" + "\n".join(
                f"- {p['name']} ({p['department']}): {p['open']} việc" for p in idle) + "\n\nBảng này chỉ tính việc đã ghi nhận, không gồm việc thường ngày của họ."
        heavy = [p for p in rows if p["level"] == "high"]
        busy = [p for p in rows if p["open"] or p["done"]][:12]
        head = (f"**{', '.join(p['name'] for p in heavy)}** đang quá tải." if heavy else
                f"Chưa ai vượt ngưỡng quá tải. Cần để ý nhất: **{rows[0]['name']}**, {rows[0]['open']} việc mở, {rows[0]['overdue']} việc trễ.")
        return "\n\n".join([
            head, "| Nhân viên | Đang mở | Trễ | 7 ngày tới | Xong 4 tuần | Đúng hạn | Nộp báo cáo |\n|---|---:|---:|---:|---:|---:|---:|\n" + "\n".join(
                f"| {p['name']} | {p['open']} | {p['overdue']} | {p['soon']} | {p['done']} | "
                f"{p['on_time']}/{p['timed']} | {_vi(p['report_pct']) if p['report_pct'] is not None else '–'} |" for p in busy),
            f"{d['rule']} Chỉ tính việc có ghi nhận trong bảng việc, nên dùng để đặt câu hỏi chứ chưa đủ để xếp loại. [Mở trang Rủi ro & dự báo](page:insights/load)"])

    return Intent([[("get_workload", {})]], answer)


# --- Văn bản ------------------------------------------------------------------------------------------------------------------------------
def document(text: str) -> Intent:
    m = re.match(r"\s*(?:soạn|viết|làm)\s+(?:giúp (?:anh|em|tôi)\s+)?(?:cho (?:anh|tôi)\s+)?(?:một |1 )?(?:bản |bài )?"
                 r"(thông báo|công văn|quyết định|phát biểu|thư ngỏ|kịch bản đàm phán|kịch bản)\s*(.*)$", text, re.I | re.S)
    kind, topic = (m[1].capitalize(), m[2].strip(" .:")) if m else ("Văn bản", text)
    topic = re.sub(r"^(về|về việc|cho)\s+", "", topic, flags=re.I) or "[chủ đề]"
    holiday = "tet" in norm(topic) or "nghi le" in norm(topic)
    lines = [f"{kind.upper()}", f"Về việc: {topic}", "", "Kính gửi: Toàn thể cán bộ nhân viên" if kind == "Thông báo" else "Kính gửi: [nơi nhận]", ""]
    lines += (["Công ty thông báo lịch nghỉ như sau:", "- Thời gian nghỉ: từ [ngày] đến hết [ngày]", "- Ngày làm việc trở lại: [ngày]",
               "- Các bộ phận kinh doanh, kho, Hotline phân công trực và gửi danh sách trước [ngày]",
               "- Trước khi nghỉ: chốt đơn hàng, công nợ và tắt thiết bị điện tại nơi làm việc"] if holiday else
              [f"Ban Giám đốc xin trao đổi về {topic} như sau:", "- Lý do: [nêu ngắn gọn]", "- Nội dung chính: [điền]", "- Thời gian áp dụng: [ngày]",
               "- Đầu mối phụ trách: [tên, bộ phận]"])
    lines += ["", "Đề nghị các bộ phận thực hiện. Vướng mắc xin báo về [đầu mối].", "", f"Ngày {clock.now():%d/%m/%Y}", "Tổng Giám đốc"]
    return Intent([[("draft_document", {"kind": kind, "title": f"{kind}: {topic}", "body": "\n".join(lines)})]],
                  lambda r: "Em đã soạn khung văn bản ở trên, anh/chị điền phần trong ngoặc vuông. Muốn gửi vào nhóm, nhắn em: \"nhắn nhóm Ban Lãnh Đạo: ...\"."
                            "\n\nKhi nối Claude, em sẽ viết trọn nội dung theo dữ liệu công ty.")


# --- Nhận dạng ------------------------------------------------------------------------------------------------------------------------------
def action(text: str) -> Intent | None:
    q = norm(text)
    has = lambda p: re.search(p, q) is not None  # noqa: E731
    auto = r"moi (sang|chieu|ngay|tuan|toi)|hang (ngay|tuan)|bao cao|tu dong|diem tin|tong hop"
    if has(r"^\s*(tom tat |ghi lai |ghi |luu )?(bien ban|noi dung (cuoc )?hop)"):
        return minutes(text)
    if has(r"^\s*(em |tro ly oi,? )?(dat|len|xep|tao|them) (giup (anh|em|toi) )?(lich|cuoc) ?(hop|hen|gap|di|kham|an|lam viec)|^\s*(dat|xep) (hop|hen)|^\s*hen (gap|hop)") \
            and not has(auto):
        return book(text)
    if has(r"^\s*(doi|chuyen|lui) (lich|cuoc|buoi|gio)? ?(hop|hen|gap)"):
        return change(text, False)
    if has(r"^\s*huy (lich|cuoc|buoi)? ?(hop|hen|gap)"):
        return change(text, True)
    if has(r"^\s*(soan|viet|lam)\b.{0,24}\b(thong bao|cong van|quyet dinh|phat bieu|thu ngo|kich ban)"):
        return document(text)
    return write_down(text)


def question(text: str) -> Intent | None:
    if (found := offline_sources.question(text)):
        return found
    q = norm(text)
    has = lambda p: re.search(p, q) is not None  # noqa: E731
    clients = customers.mentioned(text)
    what_if = has(r"\bneu\b|gia su")
    if has(r"da quyet\b|so (quyet dinh|ceo)|nhin lai|quyet dinh .*(tuan|thang) (truoc|qua|nay)|cac (ghi chu|quyet dinh)|ghi chu (cua toi|nao|gan day)|dang nho gi|y tuong nao"):
        return journal_view(text)
    if has(r"qua tai|tai viec|khoi luong (cong )?viec|hieu suat|nang suat (nhan|tung)|danh gia (nhan vien|tung nguoi|nhan su)|\bai\b.*\b(ranh|con trong)\b|"
           r"da giao .*(chua|tre)|chua ai lam"):
        return load_view(text)
    if has(r"rui ro|dang lo|lo nhat|nguy co|tap trung vao (dau|viec gi)|nen uu tien"):
        return risk_view(text)
    if clients and what_if and has(r"ngung|dung (ban|giao|hop tac)|cat (hang|khach)|mat khach|bo khach"):
        return customer_profile(clients[0]["name"], stop=True)
    if not what_if and has(r"\bai\b.{0,20}\b(tra (tien|no)|chuyen (tien|khoan))|(sap|lich|khoan|du kien) thu\b|khach nao.{0,16}\b(tra (tien|no)|chuyen tien)|tien sap ve|thu (duoc )?(tien|no) (cua ai|tuan|thang)"):
        return incoming(text)
    if has(r"bao cao (kinh doanh|tuan|doanh (so|thu))|tong ket tuan") and not has(r"\bai\b|chua (nop|gui)|\bnop\b"):
        return weekly_report(text)
    if has(r"dong tien|tien mat|so du|thu chi|bao nhieu tien|du tien|can tien") or what_if and has(r"\b(tra|gian|lui|chi|dau tu|mua)\b"):
        return cash_view(text)
    if has(r"du bao|(co )?dat (duoc )?(muc tieu|chi tieu|ke hoach|kpi)|cuoi thang|het thang"):
        return month_view(text)
    if has(r"chuan bi .*(hop|gap)|truoc khi (hop|gap)|ho so (cuoc )?(hop|gap)") and not has(r"giao ban") and (p := prepare(text)):
        return p
    if has(r"gio (nao )?(trong|ranh)|lich trong|khi nao (toi )?ranh|(toi|anh) .*\branh\b"):
        return free_time(text)
    if has(r"\blich\b(?! (tu dong|bao cao|gui|su))|co (cuoc )?(hop|hen)\b(?! (dong|ly|tac))|(?<!tong )\bhop (gi|may gio|luc|voi ai|nao)\b|cuoc (hop|hen)|gap ai") and not has(r"giao ban|chuan bi"):
        return calendar_view(text)
    if has(r"khach (hang )?(nao|quan trong|lon|co van de|dang)|danh sach khach|cac khach|tinh hinh khach|nha cung cap nao|khach.*(lau|chua (lien he|trao doi))"):
        return customer_list(text)
    if clients and not has(r"hop dong|\bno\b|cong no"):
        return customer_profile(clients[0]["name"])
    return None

