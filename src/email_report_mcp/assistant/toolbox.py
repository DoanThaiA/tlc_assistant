"""Bộ công cụ của Trợ lý AI trên trang web.

- Tra cứu: dùng lại nguyên các tool MCP chỉ đọc (một nơi định nghĩa, hai nơi dùng).
- Hiển thị: biểu đồ, danh sách việc, thư nháp -> thẻ trên màn hình.
- Hành động (confirm=True): gửi tin, tạo / sửa việc, lọc email, đặt lịch... KHÔNG chạy ngay mà hiện thẻ để người dùng
  bấm duyệt. Máy chủ giữ quy tắc này, không dựa vào lời hứa của LLM.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

import anyio
from fastmcp.exceptions import ToolError
from jsonschema import Draft202012Validator

from .. import db, metrics, schedules, tasks, zalo

log = logging.getLogger("email_report_mcp.assistant")

MAX_RESULT_CHARS = 60_000
PRIVATE = "Phần này là dữ liệu riêng của CEO: chỉ xem được bằng tài khoản quản trị trên trang web hoặc trong chat riêng với CEO."


@dataclass
class Context:
    actor: str                        # tên người ra lệnh
    reply_id: int | None = None       # lệnh nhắn qua Zalo: quyền xét theo người gửi câu hỏi này (None = trang web)
    private: bool = True              # câu trả lời chỉ CEO đọc (tài khoản quản trị, chat riêng); False = nhóm Zalo, tài khoản thường


@dataclass
class Result:
    data: Any
    card: dict | None = None          # thẻ hiện trên màn hình
    is_error: bool = False

    def text(self) -> str:
        s = self.data if isinstance(self.data, str) else json.dumps(self.data, ensure_ascii=False, default=str)
        if len(s) > MAX_RESULT_CHARS:
            s = s[:MAX_RESULT_CHARS] + "\n...(đã cắt bớt, hãy lọc hẹp hơn)"
        return s


@dataclass
class Tool:
    name: str
    description: str
    schema: dict
    label: Callable[[dict], str]                              # "Tìm email: đại phúc"
    run: Callable[[dict, Context], Result] | None = None      # None = tool MCP cùng tên
    confirm: bool = False
    preview: Callable[[dict], dict] | None = None             # nội dung thẻ chờ duyệt
    editable: tuple[str, ...] = ()                            # trường người dùng được sửa trước khi duyệt
    private: bool = False                                     # chỉ dùng khi câu trả lời chỉ CEO đọc
    _validator: Any = field(default=None, repr=False)

    def api(self) -> dict:
        return {"name": self.name, "description": self.description, "input_schema": self.schema}

    def check(self, args: Any) -> str | None:
        self._validator = self._validator or Draft202012Validator(self.schema)
        e = next(iter(self._validator.iter_errors(args)), None)
        return f"Tham số sai ở {'.'.join(map(str, e.absolute_path)) or 'gốc'}: {e.message}" if e else None


def _when(value: str | None) -> str:
    if not value:
        return ""
    try:
        d = datetime.fromisoformat(value)
    except ValueError:
        return value
    return f"{d:%H:%M} {tasks.WEEKDAYS[d.isoweekday() - 1]} {d:%d/%m}" if "T" in value or " " in value else f"{d:%d/%m/%Y}"


def _day(a: dict) -> str:
    df, dt = a.get("date_from") or a.get("since"), a.get("date_to") or a.get("until")
    if df and dt and df != dt:
        return f" {_when(df)} - {_when(dt)}"
    return f" từ {_when(df)}" if df else ""


# --- Tra cứu: tool MCP chỉ đọc ------------------------------------------------------------------------------------------
READ_TOOLS: dict[str, Callable[[dict], str]] = {
    "get_overview": lambda a: "Xem tổng quan kho dữ liệu",
    "get_briefing": lambda a: "Điểm tin email và Zalo" + _day(a),
    "get_digest": lambda a: "Điểm tin email" + _day(a),
    "search_reports": lambda a: f"Tìm trong email: {a.get('query', '')}",
    "get_reports_content": lambda a: "Đọc nội dung email" + _day(a),
    "get_report": lambda a: f"Đọc email #{a.get('report_id')}",
    "get_thread": lambda a: "Đọc cả luồng email",
    "count_emails": lambda a: "Đếm email theo " + str(a.get("group_by", "")),
    "find_attention_items": lambda a: "Tìm việc cần chú ý trong email" + _day(a),
    "get_sender_profile": lambda a: f"Xem hồ sơ trao đổi với {a.get('sender', '')}",
    "check_submissions": lambda a: "Kiểm tra ai đã nộp báo cáo ngày" + (f" {_when(a['date'])}" if a.get("date") else ""),
    "report_stats": lambda a: "Thống kê nộp báo cáo" + _day(a),
    "list_employees": lambda a: "Xem danh sách nhân viên",
    "search_zalo": lambda a: f"Tìm trong Zalo: {a.get('query', '')}",
    "get_zalo_messages": lambda a: "Đọc tin Zalo" + (f" nhóm {a['conversation']}" if a.get("conversation") else ""),
    "get_zalo_digest": lambda a: "Điểm tin Zalo" + _day(a),
    "list_tasks": lambda a: "Tìm việc" + (f" của {a['assignee']}" if a.get("assignee") else "")
                            + (f": {a['q']}" if a.get("q") else ""),
    "get_task": lambda a: f"Xem việc #{a.get('task_id')}",
    "get_task_agenda": lambda a: "Xem bảng việc" + (f" ngày {_when(a['date'])}" if a.get("date") else " hôm nay"),
    "list_hotline_cases": lambda a: "Xem sổ ca Hotline",
    "list_schedules": lambda a: "Xem lịch tự động",
    "get_pending_emails": lambda a: "Đọc email chờ lọc",
}

_STR = {"type": "string"}
_OPT = {"type": ["string", "null"]}


def _obj(required: list[str], **props: Any) -> dict:
    return {"type": "object", "additionalProperties": False, "required": required, "properties": props}


# --- Số liệu và hiển thị --------------------------------------------------------------------------------------------------
_CODES = {"type": "string", "enum": list(metrics.METRICS), "description": "; ".join(
    f"{k} = {v['name']} ({v['unit']})" for k, v in metrics.METRICS.items())}


def _metrics(a: dict, _: Context) -> Result:
    return Result(metrics.summary(a.get("days") or metrics.PERIOD, a.get("date_to")))


def _by_week(days: list[str], lines: list[dict], average: bool) -> tuple[list[str], list[dict]]:
    starts = range(len(days) % 7, len(days), 7)

    def total(values: list) -> float | None:
        have = [v for v in values if v is not None]
        return None if not have else round(sum(have) / len(have), 2) if average else sum(have)

    return [days[i] for i in starts], [{"name": x["name"], "values": [total(x["values"][i:i + 7]) for i in starts]} for x in lines]


def _metric_chart(a: dict, _: Context) -> Result:
    days = a.get("days") or metrics.PERIOD
    info = metrics.METRICS[a["code"]]
    if a.get("view") == "compare":
        m = next((x for x in metrics.summary(days, a.get("date_to"))["metrics"] if x["code"] == a["code"]), None)
        if not m or not m["by_dim"]:
            return Result("Chỉ số này không chia theo vùng / xưởng", is_error=True)
        card = {"type": "chart", "kind": "bar", "title": a.get("title") or f"{info['name']}: {days} ngày so với kỳ trước",
                "unit": info["unit"], "labels": [d["dim"] for d in m["by_dim"]],
                "series": [{"name": "Kỳ này", "values": [d["value"] for d in m["by_dim"]]},
                           {"name": "Kỳ trước", "values": [d["previous"] for d in m["by_dim"]]}]}
        return Result({"shown": card["title"], "data": m["by_dim"]}, card)
    s = metrics.series(a["code"], days, a.get("date_to"))
    if not s["series"]:
        return Result("Chưa có số liệu cho chỉ số này", is_error=True)
    labels, lines = s["days"], [{"name": x["dim"], "values": x["values"]} for x in s["series"]]
    weekly = days > 35       # dài hơn 5 tuần thì gộp theo tuần, không thì đường răng cưa vì ngày nghỉ
    if weekly:
        labels, lines = _by_week(labels, lines, average=info["unit"] == "%")
    span = f"theo tuần, {len(labels)} tuần" if weekly else f"theo ngày, {days} ngày"
    card = {"type": "chart", "kind": "line", "title": a.get("title") or f"{info['name']} {span} gần nhất",
            "unit": info["unit"], "labels": labels, "series": lines}
    return Result({"shown": card["title"], "series": [x["dim"] for x in s["series"]]}, card)


def _chart(a: dict, _: Context) -> Result:
    n = len(a["labels"])
    for s in a["series"]:
        if len(s["values"]) != n:
            return Result(f"Chuỗi {s['name']!r} có {len(s['values'])} giá trị nhưng có {n} nhãn", is_error=True)
    card = {"type": "chart", "kind": a["kind"], "title": a["title"], "unit": a.get("unit") or "", "labels": a["labels"],
            "series": a["series"]}
    return Result({"shown": a["title"]}, card)


def _show_tasks(a: dict, _: Context) -> Result:
    found = [t for t in (tasks.get_task(i) for i in a["ids"]) if t]
    if not found:
        return Result("Không có việc nào với các mã này", is_error=True)
    keep = ("id", "type", "title", "assignee", "due_at", "status", "priority", "needs_confirm", "overdue", "due_label")
    return Result({"shown": len(found)}, {"type": "tasks", "title": a.get("title") or "Danh sách việc",
                                          "items": [{k: t.get(k) for k in keep} for t in found]})


def _draft_email(a: dict, _: Context) -> Result:
    return Result({"shown": "Thư nháp đã hiện trên màn hình. Hệ thống không tự gửi email; người dùng sao chép hoặc mở "
                            "bằng ứng dụng thư."},
                  {"type": "email", "to": a.get("to") or "", "subject": a["subject"], "body": a["body"]})


# --- Hành động cần duyệt ---------------------------------------------------------------------------------------------------
_TASK_ITEM = _obj(["title"], title=_STR | {"description": "Việc gì, ngắn gọn"},
                  type={"type": "string", "enum": list(tasks.TYPES), "description": "; ".join(
                      f"{k} = {v}" for k, v in tasks.TYPES.items())},
                  detail=_OPT, assignee=_OPT | {"description": "Tên người làm"},
                  due_at=_OPT | {"description": "Hạn ISO 8601 kèm múi giờ, vd 2026-01-15T17:00:00+07:00"},
                  priority={"type": "string", "enum": list(tasks.PRIORITIES)},
                  conversation=_OPT | {"description": "Nhóm Zalo liên quan, cũng là nơi nhắc"},
                  source_report_id={"type": ["integer", "null"], "description": "Email nguồn"})


def _create_tasks(a: dict, ctx: Context) -> Result:
    origin = {"source": "ceo", "reply_id": ctx.reply_id} if ctx.reply_id else {"source": "admin"}
    res = tasks.save_tasks([it | origin | {"assigner": ctx.actor} for it in a["items"]], ctx.actor)
    failed = res["errors"] and not res["created"]
    return Result({k: v for k, v in res.items() if v}, is_error=bool(failed))


def _create_tasks_preview(a: dict) -> dict:
    return {"title": "Tạo việc" if len(a["items"]) == 1 else f"Tạo {len(a['items'])} việc",
            "rows": [[it["title"], " · ".join(x for x in (it.get("assignee"), _when(it.get("due_at")) or "chưa có hạn", _reminds(it)) if x)]
                     for it in a["items"]]}


def _reminds(it: dict) -> str:
    """Nói rõ lời nhắc sẽ hiện ở đâu, để người duyệt biết ai nhìn thấy."""
    if not it.get("due_at"):
        return ""
    conv = next((c for c in zalo.list_conversations() if c["name"] == it.get("conversation")), None)
    return f"nhắc trong {conv['name']}" if conv and conv["watch"] and conv["notify"] else "nhắc riêng anh/chị"


def _update_task(a: dict, ctx: Context) -> Result:
    data = {k: v for k, v in a.items() if k != "task_id" and v is not None}
    before = tasks.get_task(a["task_id"])
    t = tasks.update_task(a["task_id"], data | {"reply_id": ctx.reply_id}, ctx.actor, authorized=not ctx.reply_id)
    out = {k: t.get(k) for k in ("id", "title", "status", "due_at", "assignee", "priority", "needs_confirm")}
    if before and t["status"] == "done" and before["status"] != "done":
        from .ceo_tools import on_decided

        out |= {"journal": saved} if (saved := on_decided(before, a.get("note"), ctx)) else {}
    return Result(out)


_STATUS_VI = {"open": "Chưa làm", "in_progress": "Đang làm", "done": "Đã xong", "cancelled": "Huỷ"}


def _update_task_preview(a: dict) -> dict:
    t = tasks.get_task(a["task_id"])
    if not t:
        raise ValueError(f"Không có việc #{a['task_id']}")
    names = {"status": "Trạng thái", "note": "Ghi chú", "due_at": "Hạn mới", "assignee": "Người làm",
             "priority": "Mức ưu tiên", "needs_confirm": "Chờ xác nhận"}
    rows = [[names[k], _STATUS_VI.get(str(v), "") or (_when(v) if k == "due_at" else
                                                      ("Cao" if v == "high" else "Thường") if k == "priority" else
                                                      ("Có" if v else "Không") if k == "needs_confirm" else str(v))]
            for k, v in a.items() if k in names and v is not None]
    return {"title": f"Cập nhật việc #{t['id']}: {t['title']}", "rows": rows}


def _send_zalo(a: dict, ctx: Context) -> Result:
    r = tasks.request_send(a["conversation"], a["text"], reply_id=ctx.reply_id, send_after=a.get("send_after")) \
        if ctx.reply_id else tasks.send_from_web(a["conversation"], a["text"], ctx.actor, a.get("send_after"))
    return Result(r | {"note": "Đã xếp vào hàng đợi, thường gửi trong khoảng một phút"})


def _send_zalo_preview(a: dict) -> dict:
    with db.connect() as conn:
        c = zalo._find_conv(conn, a["conversation"])
    if c is None:
        raise ValueError(f"Không có hội thoại {a['conversation']!r}. Các hội thoại: "
                         + ", ".join(x["name"] for x in zalo.list_conversations(True)))
    rows = [["Gửi vào", c["name"]]] + ([["Lúc", _when(a["send_after"])]] if a.get("send_after") else [])
    return {"title": "Gửi tin Zalo", "rows": rows, "text": a["text"]}


def _review_emails(a: dict, _: Context) -> Result:
    return Result(db.review(a["decisions"]))


def _review_preview(a: dict) -> dict:
    rows = []
    for d in a["decisions"]:
        r = db.get_report(d["id"])
        if not r:
            raise ValueError(f"Không có email #{d['id']}")
        what = "Giữ" + (", quan trọng" if d.get("important") else "") if d["action"] == "keep" else "Loại, xoá nội dung"
        rows.append([r["subject"] or "(không tiêu đề)", what + (f" · {d['note']}" if d.get("note") else "")])
    return {"title": f"Lọc {len(rows)} email", "rows": rows}


def _save_schedule(a: dict, ctx: Context) -> Result:
    data = {k: v for k, v in a.items() if v is not None and k != "schedule_id"}
    return Result(schedules.save_schedule(data, ctx.actor, a.get("schedule_id"), ctx.reply_id, not ctx.reply_id))


def _schedule_preview(a: dict) -> dict:
    days = a.get("weekdays")
    rows = [["Tên", a.get("name") or schedules.PRESETS.get(a.get("preset") or "", {}).get("name", "")],
            ["Giờ chạy", ", ".join(a.get("times") or []) or "giữ nguyên"],
            ["Ngày", ", ".join(tasks.WEEKDAYS[d - 1] for d in days) if days else "ngày làm việc"],
            ["Gửi vào", a.get("conversation") or "Nhắn riêng với CEO"]]
    if a.get("enabled") is False:
        rows.append(["Trạng thái", "Tắt"])
    return {"title": "Sửa lịch tự động" if a.get("schedule_id") else "Tạo lịch tự động", "rows": rows,
            "text": a.get("instructions")}


def _save_metrics(a: dict, _: Context) -> Result:
    r = metrics.save(a["items"])
    return Result(r, is_error=not r["saved"])


def _metrics_preview(a: dict) -> dict:
    return {"title": f"Lưu {len(a['items'])} số liệu", "rows": [
        [f"{metrics.METRICS[i['code']]['name']} {i.get('dim') or ''} {_when(i['day'])}".replace("  ", " "),
         f"{i['value']:,.0f} {metrics.METRICS[i['code']]['unit']}".replace(",", ".")] for i in a["items"][:12]]}


def _count(word: str, key: str) -> Callable[[dict], str]:
    return lambda a: f"{word} ({len(a.get(key) or [])})"


OWN_TOOLS = [
    Tool("get_business_metrics", "Số liệu kinh doanh đã trích từ báo cáo: doanh thu, đơn hàng, tiền thu, sản lượng, tỷ lệ "
         "lỗi. Trả tổng kỳ này, kỳ trước cùng số ngày, % thay đổi, mục tiêu và chia theo vùng / xưởng. Dùng cho mọi câu "
         "hỏi về doanh số, xu hướng, đạt bao nhiêu mục tiêu. days nên là bội số của 7 để hai kỳ có cùng số ngày nghỉ.",
         _obj([], days={"type": ["integer", "null"], "minimum": 1, "maximum": 180}, date_to=_OPT),
         lambda a: f"Tính số liệu kinh doanh {a.get('days') or metrics.PERIOD} ngày", _metrics),
    Tool("show_metric_chart", "Vẽ biểu đồ một chỉ số kinh doanh lên màn hình. view=trend: đường theo ngày của từng vùng / "
         "xưởng; view=compare: cột kỳ này so kỳ trước theo vùng / xưởng. Máy chủ tự lấy số, không cần chép số.",
         _obj(["code"], code=_CODES, view={"type": "string", "enum": ["trend", "compare"]},
              days={"type": ["integer", "null"], "minimum": 7, "maximum": 90}, title=_OPT, date_to=_OPT),
         lambda a: f"Vẽ biểu đồ {metrics.METRICS.get(a.get('code'), {}).get('name', '').lower()}"
                   + (", so với kỳ trước" if a.get("view") == "compare" else " theo thời gian"), _metric_chart),
    Tool("show_chart", "Vẽ biểu đồ từ số liệu bạn đã đọc được trong email / Zalo (vd công nợ theo khách). Chỉ dùng số có "
         "thật trong kết quả tra cứu. Tối đa 4 chuỗi. kind=bar để so sánh, line cho diễn biến theo thời gian.",
         _obj(["kind", "title", "labels", "series"], kind={"type": "string", "enum": ["bar", "line"]}, title=_STR, unit=_OPT,
              labels={"type": "array", "items": _STR, "minItems": 1, "maxItems": 60},
              series={"type": "array", "minItems": 1, "maxItems": 4, "items": _obj(
                  ["name", "values"], name=_STR, values={"type": "array", "items": {"type": ["number", "null"]}})}),
         lambda a: f"Vẽ biểu đồ {a.get('title', '')}", _chart),
    Tool("show_tasks", "Hiện danh sách việc dạng thẻ bấm được, theo mã việc.",
         _obj(["ids"], ids={"type": "array", "items": {"type": "integer"}, "minItems": 1, "maxItems": 20}, title=_OPT),
         lambda a: "Hiện danh sách việc", _show_tasks),
    Tool("draft_email", "Hiện thư nháp để người dùng sao chép hoặc mở bằng ứng dụng thư. Hệ thống KHÔNG gửi email.",
         _obj(["subject", "body"], to=_OPT, subject=_STR, body=_STR), lambda a: f"Soạn thư: {a.get('subject', '')}",
         _draft_email),
    Tool("create_tasks", "Tạo việc để theo dõi và tự nhắc đúng hạn. Người dùng phải bấm duyệt trên thẻ.",
         _obj(["items"], items={"type": "array", "items": _TASK_ITEM, "minItems": 1, "maxItems": 10}),
         _count("Tạo việc", "items"), _create_tasks, True, _create_tasks_preview),
    Tool("update_task", "Sửa một việc: đổi trạng thái, hạn, người làm, ưu tiên, xác nhận. Người dùng phải bấm duyệt.",
         _obj(["task_id"], task_id={"type": "integer"}, status={"type": "string", "enum": list(tasks.STATUSES)}, note=_OPT,
              due_at=_OPT, assignee=_OPT, priority={"type": "string", "enum": list(tasks.PRIORITIES)},
              needs_confirm={"type": ["boolean", "null"]}),
         lambda a: f"Cập nhật việc #{a.get('task_id')}", _update_task, True, _update_task_preview),
    Tool("send_zalo", "Nhắn vào một nhóm / người trên Zalo thay mặt CEO. text viết như tin nhắn thường: không markdown, "
         "không dùng @, mỗi ý một dòng, nói rõ trợ lý nhắn thay ai. Người dùng xem, sửa và bấm duyệt trước khi gửi.",
         _obj(["conversation", "text"], conversation=_STR | {"description": "Tên hội thoại đã cấu hình"}, text=_STR,
              send_after=_OPT | {"description": "Hẹn giờ gửi, ISO 8601"}),
         lambda a: f"Nhắn Zalo: {a.get('conversation', '')}", _send_zalo, True, _send_zalo_preview, ("text",)),
    Tool("filter_emails", "Lọc email đang chờ: keep (giữ, kèm category, summary 1 câu, tags, important) hoặc discard (loại, "
         "xoá nội dung). Đọc bằng get_pending_emails trước. Người dùng phải bấm duyệt.",
         _obj(["decisions"], decisions={"type": "array", "minItems": 1, "maxItems": 50, "items": _obj(
             ["id", "action"], id={"type": "integer"}, action={"type": "string", "enum": ["keep", "discard"]}, category=_OPT,
             summary=_OPT, tags={"type": ["array", "null"], "items": _STR}, important={"type": ["boolean", "null"]},
             note=_OPT)}),
         _count("Lọc email", "decisions"), _review_emails, True, _review_preview),
    Tool("save_report_schedule", "Tạo / sửa / tắt lịch báo cáo tự động gửi qua Zalo. Lịch riêng thì preset=custom và ghi rõ "
         "instructions. Người dùng phải bấm duyệt.",
         _obj([], schedule_id={"type": ["integer", "null"]}, preset={"type": "string", "enum": list(schedules.PRESETS)},
              name=_OPT, times={"type": ["array", "null"], "items": _STR, "description": "Giờ HH:MM"},
              weekdays={"type": ["array", "null"], "items": {"type": "integer", "minimum": 1, "maximum": 7},
                        "description": "1 = Thứ Hai ... 7 = Chủ nhật"},
              conversation=_OPT, instructions=_OPT, enabled={"type": ["boolean", "null"]}),
         lambda a: "Đặt lịch tự động", _save_schedule, True, _schedule_preview),
    Tool("save_business_metrics", "Lưu số liệu kinh doanh đọc được từ báo cáo để vẽ xu hướng. Chỉ lưu số có ghi rõ trong "
         "nguồn. Người dùng phải bấm duyệt.",
         _obj(["items"], items={"type": "array", "minItems": 1, "maxItems": 200, "items": _obj(
             ["day", "code", "value"], day=_STR, code=_CODES, value={"type": "number"}, dim=_OPT,
             source_report_id={"type": ["integer", "null"]})}),
         _count("Lưu số liệu", "items"), _save_metrics, True, _metrics_preview),
]

_cache: dict[str, Tool] | None = None


async def tools() -> dict[str, Tool]:
    """Toàn bộ công cụ, thứ tự cố định (đổi thứ tự là mất bộ nhớ đệm prompt)."""
    global _cache
    if _cache is None:
        from ..mcp_tools import mcp

        found = {t.name: t for t in await mcp.list_tools()}
        out = {n: Tool(n, found[n].description or n, found[n].parameters, label) for n, label in READ_TOOLS.items()}
        from .ceo_tools import TOOLS as CEO_TOOLS
        from .source_tools import TOOLS as SOURCE_TOOLS

        out.update({t.name: t for t in [*OWN_TOOLS, *CEO_TOOLS, *SOURCE_TOOLS]})
        _cache = out
    return _cache


async def run(tool: Tool, args: dict, ctx: Context) -> Result:
    """Chạy một công cụ; lỗi nghiệp vụ trả về cho LLM đọc và sửa, không làm hỏng lượt."""
    if tool.private and not ctx.private:
        return Result(PRIVATE, is_error=True)
    try:
        if tool.run:
            return await anyio.to_thread.run_sync(tool.run, args, ctx)
        from ..mcp_tools import mcp

        res = await mcp.call_tool(tool.name, args)
        data = res.structured_content
        return Result(data if data is not None else "\n".join(getattr(c, "text", "") for c in res.content))
    except (ValueError, TypeError, KeyError, ToolError) as e:
        return Result(str(e), is_error=True)
    except Exception:  # noqa: BLE001
        log.exception("Công cụ %s lỗi", tool.name)
        return Result("Công cụ gặp lỗi nội bộ, không lấy được kết quả", is_error=True)
