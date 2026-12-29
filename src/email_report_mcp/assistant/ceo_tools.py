"""Công cụ của trợ lý cho phần việc riêng của CEO (gói ceo/): lịch họp, sổ CEO, khách hàng, dòng tiền, dự báo, rủi ro.

private=True: chỉ trả lời CEO trên trang web hoặc trong chat riêng, không đưa vào nhóm Zalo (toolbox.run kiểm tra).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .. import clock, metrics
from ..ceo import cash, customers, files, insights, journal, meetings
from ..db import connect
from ..zalo import parse_dt
from .toolbox import _obj, _OPT, _STR, _TASK_ITEM, _create_tasks, _when, Context, Result, Tool

_INT = {"type": ["integer", "null"]}
_NUM = {"type": ["number", "null"]}
_BOOL = {"type": ["boolean", "null"]}
_DAY = _OPT | {"description": "YYYY-MM-DD"}


def _sent(a: dict, *skip: str) -> dict:
    """Bỏ trường không gửi và các trường điều khiển: null nghĩa là giữ nguyên."""
    return {k: v for k, v in a.items() if v is not None and k not in skip}


# --- Lịch họp ----------------------------------------------------------------------------------------------------------------
_MEETING_KEYS = ("id", "title", "when", "time", "start_at", "end_at", "place", "attendees", "customer", "goal", "status", "status_name", "past", "clash")


def _get_meetings(a: dict, _: Context) -> Result:
    start = a.get("date_from") or clock.now().date().isoformat()
    rows = meetings.listing(start, a.get("date_to") or (None if a.get("q") else start), a.get("status"), a.get("q"))
    rows = [m for m in rows if m["status"] != "cancelled" or a.get("status")]
    slim = [{k: m.get(k) for k in _MEETING_KEYS} | ({"note": m["note"]} if m["note"] else {}) for m in rows[:60]]
    return Result({"total": len(rows), "meetings": slim})


def _free(a: dict, _: Context) -> Result:
    return Result({"slots": meetings.free_slots(a.get("days") or 5, a.get("minutes") or meetings.DEFAULT_MINUTES, a.get("date_from"))})


def _prep(a: dict, _: Context) -> Result:
    p = meetings.prep(a["meeting_id"])
    p["meeting"].pop("files")
    return Result(p | {"files": files.with_text(a["meeting_id"])})


def _save_meeting(a: dict, ctx: Context) -> Result:
    return Result(meetings.save(_sent(a, "meeting_id"), ctx.actor, a.get("meeting_id")))


def _meeting_preview(a: dict) -> dict:
    old = meetings.get(a["meeting_id"]) if a.get("meeting_id") else None
    if a.get("meeting_id") and not old:
        raise ValueError(f"Không có cuộc họp #{a['meeting_id']}")
    title = a.get("title") or (old or {}).get("title")
    if not title or not (a.get("start_at") or old):
        raise ValueError("Cuộc họp mới cần title và start_at")
    if a.get("status") == "cancelled":
        return {"title": f"Huỷ cuộc họp: {title}", "rows": [["Lúc", old["when"] if old else ""]]}
    who, rows = meetings.people(a.get("attendees")), []
    if a.get("start_at"):
        start = parse_dt(a["start_at"], "giờ bắt đầu")
        length = timedelta(minutes=a.get("minutes") or meetings.DEFAULT_MINUTES)
        if old and not a.get("minutes"):
            length = datetime.fromisoformat(old["end_at"]) - datetime.fromisoformat(old["start_at"])
        end = (datetime.fromisoformat(start) + length).isoformat(timespec="seconds")
        rows.append(["Lúc", meetings.when(start, end)])
        with connect() as conn:
            clash = meetings.conflicts(conn, start, end, a.get("meeting_id"))
        if clash:
            rows.append(["Trùng giờ", "; ".join(f"{c['title']} ({c['when']})" for c in clash)])
    rows += [[k, v] for k, v in (("Địa điểm", a.get("place")), ("Người dự", ", ".join(who)), ("Khách", a.get("customer")),
                                 ("Cần chốt", a.get("goal"))) if v]
    return {"title": f"{'Sửa lịch' if old else 'Đặt lịch họp'}: {title}", "rows": rows}


def _save_minutes(a: dict, ctx: Context) -> Result:
    if a.get("meeting_id"):
        m = meetings.finish(a["meeting_id"], a["text"])
    else:
        m = meetings.save({"title": a.get("title") or "Cuộc họp", "start_at": clock.now().isoformat(timespec="minutes"),
                           "note": a["text"], "status": "done"}, ctx.actor)
    out: dict[str, Any] = {"meeting": {"id": m["id"], "title": m["title"]}}
    if a.get("tasks"):
        r = _create_tasks({"items": [t | {"detail": t.get("detail") or f"Từ cuộc họp: {m['title']}"} for t in a["tasks"]]}, ctx)
        out["tasks"] = r.data
    return Result(out)


def _minutes_preview(a: dict) -> dict:
    m = meetings.get(a["meeting_id"]) if a.get("meeting_id") else None
    if a.get("meeting_id") and not m:
        raise ValueError(f"Không có cuộc họp #{a['meeting_id']}")
    n = len(a.get("tasks") or [])
    return {"title": f"Ghi biên bản: {m['title'] if m else a.get('title') or 'Cuộc họp'}" + (f" và tạo {n} việc" if n else ""),
            "rows": [[t["title"], " · ".join(x for x in (t.get("assignee"), _when(t.get("due_at"))) if x) or "chưa có hạn"]
                     for t in a.get("tasks") or []], "text": a["text"]}


# --- Sổ CEO --------------------------------------------------------------------------------------------------------------------
def _get_journal(a: dict, _: Context) -> Result:
    r = journal.listing(a.get("kind"), a.get("q"), a.get("date_from"), a.get("date_to"), bool(a.get("due_review")), 60)
    keep = ("id", "kind", "title", "detail", "expected", "decided_at", "review_at", "rating_name", "outcome", "customer", "due_review",
            "source_task_id", "source_report_id")
    return Result(r | {"items": [{k: x[k] for k in keep if x[k] not in (None, False)} for x in r["items"]]})


def _save_journal(a: dict, ctx: Context) -> Result:
    x = journal.save(_sent(a, "entry_id"), ctx.actor, a.get("entry_id"))
    return Result({k: x[k] for k in ("id", "kind_name", "title", "review_at", "rating_name", "customer")})


def _journal_preview(a: dict) -> dict:
    old = journal.get(a["entry_id"]) if a.get("entry_id") else None
    if a.get("entry_id") and not old:
        raise ValueError(f"Không có mục #{a['entry_id']} trong sổ")
    if not old and not a.get("title"):
        raise ValueError("Thiếu title")
    kind = old["kind"] if old else a.get("kind") or "note"
    head = {"decision": "Ghi quyết định", "note": "Ghi chú", "remember": "Trợ lý sẽ luôn nhớ"}[kind]
    rows = [[k, v] for k, v in (("Lý do", a.get("detail")), ("Kỳ vọng", a.get("expected")), ("Nhìn lại ngày", a.get("review_at")
            and _when(a["review_at"])), ("Đánh giá", journal.RATINGS.get(a.get("rating") or "")), ("Kết quả", a.get("outcome"))) if v]
    return {"title": f"{'Cập nhật sổ' if old else head}: {a.get('title') or old['title']}", "rows": rows}  # type: ignore[index]


# --- Khách hàng ------------------------------------------------------------------------------------------------------------------
def _get_customers(a: dict, _: Context) -> Result:
    r = customers.listing(a.get("kind"), a.get("level"), a.get("q"), a.get("quiet_days"))
    keep = ("id", "name", "kind_name", "region", "owner", "level_name", "reasons", "last_contact", "monthly_sales", "sales_share_pct",
            "debt_overdue", "debt_days", "credit_limit", "finance_day", "open_tasks", "open_cases", "recent")
    return Result({"total": r["total"], "counts": r["counts"], "customers": [
        {k: c[k] for k in keep if c[k] not in (None, 0, [])} for c in r["customers"]]})


def _save_customer(a: dict, _: Context) -> Result:
    c = customers.save(_sent(a, "customer_id"), a.get("customer_id"))
    return Result({k: c[k] for k in ("id", "name", "kind_name", "owner")})


def _customer_preview(a: dict) -> dict:
    old = customers.find(a.get("customer_id") or a["name"])
    names = {"kind": "Loại", "region": "Vùng", "owner": "Phụ trách", "contact": "Liên hệ", "aliases": "Tên gọi khác", "monthly_sales":
             "Doanh số tháng", "debt_overdue": "Nợ quá hạn", "debt_days": "Số ngày quá hạn", "credit_limit": "Hạn mức nợ", "note": "Ghi chú"}
    show = lambda k, v: (customers.KINDS.get(v, v) if k == "kind" else ", ".join(v) if isinstance(v, list) else customers.vnd(v)  # noqa: E731
                         if k in ("monthly_sales", "debt_overdue", "credit_limit") else str(v))
    return {"title": f"{'Cập nhật' if old else 'Thêm'} khách hàng: {a['name']}",
            "rows": [[n, show(k, a[k])] for k, n in names.items() if a.get(k) not in (None, "", [])]}


# --- Dòng tiền ---------------------------------------------------------------------------------------------------------------------
def _cash(a: dict, _: Context) -> Result:
    f = cash.forecast(a.get("days") or 28, a.get("changes"))
    if not f["ready"]:
        return Result(f)
    lines = [{"name": "Theo dự kiến", "values": f["base"]["balance"]}]
    if f["uncertain_in"]:
        lines.append({"name": "Thu chưa chắc không về", "values": f["cautious"]["balance"]})
    if "what_if" in f:
        lines.append({"name": "Theo giả định", "values": f["what_if"]["balance"]})
    card = {"type": "chart", "kind": "line", "title": f"Số dư tiền {len(f['days'])} ngày tới", "unit": "đồng", "labels": f["days"],
            "series": lines, "limit": {"name": "Mức an toàn", "value": f["safe"]} if f["safe"] else None}
    slim = {k: ({x: y for x, y in v.items() if x != "balance"} if k in ("base", "cautious", "what_if") else v)
            for k, v in f.items() if k != "days"}
    slim["items"] = [{k: i[k] for k in ("id", "day", "kind", "label", "amount", "certain", "late")} for i in f["items"]]
    return Result(slim, card)


def _save_cash(a: dict, _: Context) -> Result:
    if a.get("balance") is None and a.get("safe_level") is None and not a.get("items"):
        raise ValueError("Chưa có gì để lưu")
    pos = cash.set_position(a.get("balance"), a.get("balance_day"), a.get("safe_level"))
    rows = [cash.save(_sent(i, "item_id"), i.get("item_id")) for i in a.get("items") or []]
    return Result({"position": pos, "saved": len(rows), "ids": [r["id"] for r in rows]})


def _cash_preview(a: dict) -> dict:
    rows = [[k, customers.vnd(v)] for k, v in (("Số dư hiện có", a.get("balance")), ("Mức an toàn", a.get("safe_level"))) if v is not None]
    known = {i["id"]: i for i in cash.items(None)}
    for i in a.get("items") or []:
        x = known.get(i.get("item_id"), {}) | _sent(i)
        if not x.get("label"):
            raise ValueError(f"Không có khoản thu chi #{i.get('item_id')}" if i.get("item_id") else "Thiếu tên khoản")
        rows.append([f"{cash.KINDS.get(x.get('kind') or '', '?')}: {x['label']}", " · ".join(v for v in (
            customers.vnd(x.get("amount") or 0), _when(x.get("day")), "" if x.get("certain", True) else "chưa chắc",
            "đã xong" if x.get("status") == "done" else "") if v)])
    return {"title": "Lưu kế hoạch dòng tiền", "rows": rows}


# --- Phân tích -----------------------------------------------------------------------------------------------------------------------
def _month(a: dict, _: Context) -> Result:
    return Result(insights.forecast(a.get("code") or "doanh_thu"))


def _document(a: dict, _: Context) -> Result:
    return Result({"shown": "Văn bản nháp đã hiện trên màn hình để người dùng sửa và sao chép. Hệ thống không tự gửi đi đâu."},
                  {"type": "document", "kind": a.get("kind") or "Văn bản", "subject": a["title"], "body": a["body"]})


_SUMMABLE = [c for c in metrics.METRICS if c not in metrics._AVERAGE]

TOOLS = [
    Tool("get_meetings", "Lịch họp, lịch hẹn của CEO. Mặc định hôm nay. Có q (tên cuộc họp, khách, người dự) thì tìm mọi ngày kể từ "
         "date_from. Họp đã xong có kèm biên bản. Gọi khi hỏi về lịch, giờ rảnh, hôm nay / tuần này họp gì.",
         _obj([], date_from=_DAY, date_to=_DAY, status={"type": ["string", "null"], "enum": [*meetings.STATUSES, None]}, q=_OPT),
         lambda a: "Xem lịch họp" + (f": {a['q']}" if a.get("q") else f" từ {_when(a['date_from'])}" if a.get("date_from") else " hôm nay"),
         _get_meetings, private=True),
    Tool("find_free_time", "Các khoảng trống trong giờ làm việc của CEO, để đề xuất giờ họp.",
         _obj([], days={"type": ["integer", "null"], "minimum": 1, "maximum": 20, "description": "số ngày làm việc cần xem"},
              minutes={"type": ["integer", "null"], "minimum": 15, "maximum": 480}, date_from=_DAY),
         lambda a: "Tìm giờ trống", _free, private=True),
    Tool("prepare_meeting", "Hồ sơ trước một cuộc họp: points = dữ liệu tìm theo từng điều cần chốt (chỉ khớp từ khoá, mục trống thì tự tìm thêm bằng "
         "search_reports, search_zalo với từ khác), files = tài liệu đính kèm, khách và tiền nong, việc người dự đang nợ, biên bản lần trước. Từ kết quả "
         "này viết bản chuẩn bị đọc trong một phút: với từng điều cần chốt nêu khuyến nghị, con số, nguồn, điều còn thiếu; rồi câu nên hỏi. Chỗ tài liệu "
         "khác email hoặc số phần mềm thì nêu rõ.",
         _obj(["meeting_id"], meeting_id={"type": "integer"}), lambda a: f"Chuẩn bị cuộc họp #{a.get('meeting_id')}", _prep, private=True),
    Tool("read_meeting_file", "Đọc tiếp một tài liệu đính kèm cuộc họp khi prepare_meeting trả next_offset.",
         _obj(["file_id"], file_id={"type": "integer"}, offset={"type": ["integer", "null"], "minimum": 0}),
         lambda a: "Đọc tài liệu cuộc họp", lambda a, _: Result(files.read(a["file_id"], a.get("offset") or 0)), private=True),
    Tool("get_ceo_journal", "Sổ CEO: quyết định đã đưa ra (lý do, kỳ vọng, ngày nhìn lại, kết quả thật), ghi chú, điều trợ lý phải nhớ. "
         "Gọi khi hỏi 'tôi đã quyết gì', trước khi khuyên một việc từng quyết, hoặc due_review=true để xem quyết định tới lúc nhìn lại.",
         _obj([], kind={"type": ["string", "null"], "enum": [*journal.KINDS, None]}, q=_OPT, date_from=_DAY, date_to=_DAY, due_review=_BOOL),
         lambda a: "Xem sổ CEO" + (f": {a['q']}" if a.get("q") else ""), _get_journal, private=True),
    Tool("get_customers", "Danh sách khách hàng, đối tác kèm mức cần quan tâm (Cần xử lý / Cần để ý / Ổn), lý do, doanh số, nợ, lần trao đổi "
         "gần nhất. quiet_days: chỉ khách im lặng quá số ngày này.",
         _obj([], level={"type": ["string", "null"], "enum": [*customers.LEVELS, None]}, kind={"type": ["string", "null"], "enum":
              [*customers.KINDS, None]}, q=_OPT, quiet_days={"type": ["integer", "null"], "minimum": 1}),
         lambda a: "Xem danh sách khách hàng", _get_customers, private=True),
    Tool("get_customer", "Hồ sơ một khách hàng / đối tác: tiền, tỷ trọng doanh thu, nợ, email và tin Zalo mới nhất, việc đang mở, ca Hotline, "
         "quyết định cũ, cuộc họp, khoản thu chi sắp tới. Dùng cả khi hỏi 'nếu ngừng bán cho khách X thì sao'.",
         _obj(["name"], name=_STR | {"description": "Tên hoặc mã khách"}), lambda a: f"Xem hồ sơ khách {a.get('name', '')}",
         lambda a, _: Result(customers.profile(a["name"])), private=True),
    Tool("get_cash_forecast", "Dự báo số dư tiền từng ngày từ số dư hiện có và các khoản thu chi dự kiến; vẽ luôn biểu đồ. Trả ngày thấp nhất, có "
         "xuống dưới mức an toàn không, và trường hợp các khoản thu chưa chắc không về. changes để thử giả định: đổi khoản có sẵn theo "
         "item_id (day = dời ngày, amount = đổi số tiền, skip = bỏ) hoặc thêm khoản mới (label, kind, amount, day). Không lưu gì.",
         _obj([], days={"type": ["integer", "null"], "minimum": 7, "maximum": 120}, changes={"type": ["array", "null"], "maxItems": 20, "items":
              _obj([], item_id=_INT, skip=_BOOL, day=_DAY, amount=_NUM, label=_OPT, kind={"type": ["string", "null"], "enum": ["in", "out", None]})}),
         lambda a: "Thử giả định dòng tiền" if a.get("changes") else "Dự báo dòng tiền", _cash, private=True),
    Tool("get_month_forecast", "Dự báo cả tháng này của một chỉ số so với mục tiêu: đã có, ước tới cuối tháng, thiếu bao nhiêu, mỗi ngày làm việc còn "
         "lại cần bao nhiêu, chia theo vùng.", _obj([], code={"type": ["string", "null"], "enum": [*_SUMMABLE, None]}),
         lambda a: "Dự báo cuối tháng", _month, private=True),
    Tool("get_risks", "Các rủi ro đang có, đã chấm mức và kèm số liệu: việc chờ quyết sát hạn, tiền xuống dưới mức an toàn, doanh số hụt, khách có vấn "
         "đề, lỗi sản phẩm, người quá tải. Gọi khi hỏi rủi ro, điều đáng lo, nên tập trung vào đâu.", _obj([]),
         lambda a: "Rà các rủi ro", lambda a, _: Result(insights.risks()), private=True),
    Tool("get_workload", "Tải việc và mức hoàn thành của từng nhân viên: việc mở, việc trễ, sắp đến hạn, tỷ lệ xong đúng hạn 4 tuần, tỷ lệ nộp báo "
         "cáo. Gọi khi hỏi ai quá tải, ai còn trống, đánh giá nhân viên, việc đã giao mà chưa làm. Số nhỏ thì đừng kết luận về năng lực.",
         _obj([]), lambda a: "Xem tải việc từng người", lambda a, _: Result(insights.workload()), private=True),
    Tool("draft_document", "Hiện văn bản nháp (thông báo, công văn, quyết định, bài phát biểu, kịch bản đàm phán) để người dùng sửa và sao chép. "
         "Viết trọn nội dung, chỗ chưa biết để trong [ngoặc vuông]. Không gửi đi đâu.",
         _obj(["title", "body"], kind=_OPT | {"description": "Thông báo, Công văn..."}, title=_STR, body=_STR),
         lambda a: f"Soạn văn bản: {a.get('title', '')}", _document),
    Tool("save_meeting", "Đặt, dời hoặc huỷ (status=cancelled) lịch họp của CEO. Nhắc CEO trước giờ họp. Khác với save_report_schedule (báo cáo tự "
         "động lặp lại). Người dùng phải bấm duyệt. Không báo cho người dự; cần báo thì gọi thêm send_zalo.",
         _obj([], meeting_id=_INT, title=_OPT, start_at=_OPT | {"description": "ISO 8601 kèm múi giờ"},
              minutes={"type": ["integer", "null"], "minimum": 5, "maximum": 1440, "description": "thời lượng, mặc định 60"}, place=_OPT,
              attendees={"type": ["array", "null"], "items": _STR}, customer=_OPT | {"description": "Tên khách có trong danh sách khách hàng"},
              goal=_OPT | {"description": "Cần chốt được gì"}, status={"type": ["string", "null"], "enum": ["planned", "cancelled", None]},
              remind_minutes={"type": ["integer", "null"], "minimum": 0, "maximum": 1440}),
         lambda a: f"Lịch họp: {a.get('title') or '#' + str(a.get('meeting_id'))}", _save_meeting, True, _meeting_preview, private=True),
    Tool("save_meeting_minutes", "Ghi biên bản và tách việc từ biên bản / bản ghi cuộc họp CEO dán vào: text là biên bản gọn (quyết định, việc, điểm còn "
         "mở), tasks là từng việc kèm người làm và hạn. Có cuộc họp trong lịch thì điền meeting_id. Người dùng phải bấm duyệt.",
         _obj(["text"], meeting_id=_INT, title=_OPT, text=_STR, tasks={"type": ["array", "null"], "items": _TASK_ITEM, "maxItems": 20}),
         lambda a: "Ghi biên bản họp", _save_minutes, True, _minutes_preview, ("text",), private=True),
    Tool("save_journal", "Ghi vào sổ CEO. kind: decision = quyết định (nên có detail lý do, expected kỳ vọng, review_at ngày nhìn lại); note = ghi chú, ý "
         "tưởng; remember = điều CEO dặn trợ lý luôn nhớ (cách xưng hô, ưu tiên, nguyên tắc). entry_id để sửa, hoặc ghi rating + outcome khi "
         "nhìn lại một quyết định. Người dùng phải bấm duyệt.",
         _obj([], entry_id=_INT, kind={"type": ["string", "null"], "enum": [*journal.KINDS, None]}, title=_OPT, detail=_OPT, expected=_OPT, review_at=_DAY,
              rating={"type": ["string", "null"], "enum": [*journal.RATINGS, None], "description": "; ".join(
                  f"{k} = {v}" for k, v in journal.RATINGS.items())}, outcome=_OPT, customer=_OPT, source_report_id=_INT, source_task_id=_INT),
         lambda a: "Ghi vào sổ CEO", _save_journal, True, _journal_preview, private=True),
    Tool("save_customer", "Thêm hoặc cập nhật một khách hàng / đối tác. aliases: các cách viết tên trong email và Zalo, để hệ thống tự gom thông tin. Chỉ "
         "điền số có nguồn. Người dùng phải bấm duyệt.",
         _obj(["name"], customer_id=_INT, name=_STR, kind={"type": ["string", "null"], "enum": [*customers.KINDS, None], "description": "; ".join(
             f"{k} = {v}" for k, v in customers.KINDS.items())}, region=_OPT, owner=_OPT, contact=_OPT, aliases={"type": ["array", "null"], "items": _STR},
              monthly_sales=_NUM, debt_overdue=_NUM, debt_days=_INT, credit_limit=_NUM, finance_day=_DAY, note=_OPT),
         lambda a: f"Lưu khách hàng {a.get('name', '')}", _save_customer, True, _customer_preview, private=True),
    Tool("save_cash_plan", "Lưu số dư tiền, mức an toàn và các khoản thu chi dự kiến đọc được trong báo cáo kế toán (đơn vị đồng). certain=false khi "
         "khoản thu chưa chắc. item_id để sửa khoản có sẵn. Người dùng phải bấm duyệt.",
         _obj([], balance=_NUM, balance_day=_DAY, safe_level=_NUM, items={"type": ["array", "null"], "maxItems": 60, "items": _obj(
             [], item_id=_INT, day=_DAY, kind={"type": ["string", "null"], "enum": ["in", "out", None]}, label=_OPT, amount=_NUM, certain=_BOOL,
             status={"type": ["string", "null"], "enum": ["planned", "done", None]}, source_report_id=_INT)}),
         lambda a: "Lưu kế hoạch dòng tiền", _save_cash, True, _cash_preview, private=True),
]


def on_decided(task: dict, note: str | None, ctx: Context) -> dict | None:
    """Việc chờ CEO quyết vừa được đóng qua trợ lý -> ghi vào sổ quyết định."""
    if task.get("type") != "sep_can_lam":
        return None
    x = journal.from_task(task, note, ctx.actor)
    return {"id": x["id"], "review_at": x["review_at"]} if x else None
