"""Công cụ của trợ lý cho CRM, kế toán và phần đối chiếu với báo cáo (gói sources/). Chỉ đọc, trừ việc duyệt số xưởng."""

from __future__ import annotations

from ..db import connect
from ..sources import checks, connected, sync
from .toolbox import _obj, _OPT, _STR, Context, Result, Tool

_DAY = _OPT | {"description": "YYYY-MM-DD"}
_NOT_YET = "Chưa nối CRM hay phần mềm kế toán nào, nên chưa có dữ liệu này. Số liệu hiện có lấy từ email báo cáo."


def _need(source: str | None = None) -> Result | None:
    have = connected()
    return None if (source in have if source else have) else Result(_NOT_YET)


def _orders(a: dict, _: Context) -> Result:
    return _need("crm") or Result(sync.orders(a.get("customer"), a.get("region"), a.get("date_from"), a.get("date_to"), a.get("limit") or 20))


def _pipeline(_: dict, __: Context) -> Result:
    return _need("crm") or Result(sync.pipeline())


def _checks(_: dict, __: Context) -> Result:
    if (no := _need()):
        return no
    keep = ("name", "connected", "simulated", "gives", "last", "next_at", "label")
    return Result(checks.listing() | {"sources": [{k: s[k] for k in keep} for s in sync.status()]})


def _figure(figure_id: int) -> dict:
    with connect() as conn:
        f = conn.execute("SELECT f.*, r.sender_name FROM report_figures f JOIN reports r ON r.id=f.report_id WHERE f.id=?", (figure_id,)).fetchone()
    if f is None:
        raise ValueError(f"Không có số #{figure_id}")
    return dict(f)


def _preview(a: dict) -> dict:
    f = _figure(a["figure_id"])
    name = checks.metrics.METRICS[f["code"]]["name"]
    rows = [["Ngày", f"{f['day'][8:]}/{f['day'][5:7]}"], ["Người báo cáo", f["sender_name"] or ""], ["Câu gốc", f["quote"]]]
    if a["action"] == "dismiss":
        return {"title": f"Bỏ qua: {name} {f['dim']}".strip(), "rows": rows}
    return {"title": f"Ghi {name.lower()} {f['dim']}".strip(), "rows": [["Số sẽ ghi", checks.show(f["code"], a.get("value") if a.get("value") is not None else f["value"])], *rows]
            + ([["Lưu ý", f["doubt"]]] if f["doubt"] else [])}


def _decide(a: dict, ctx: Context) -> Result:
    return Result(checks.decide(a["figure_id"], a["action"], ctx.actor, a.get("value")))


TOOLS = [
    Tool("get_sales_orders", "Đơn hàng trong CRM, mới nhất trước: tổng số đơn, tổng tiền, đơn đã huỷ, từng đơn. Lọc theo khách, vùng, ngày.",
         _obj([], customer=_OPT, region=_OPT, date_from=_DAY, date_to=_DAY, limit={"type": ["integer", "null"], "minimum": 1, "maximum": 100}),
         lambda a: "Xem đơn hàng trong CRM" + (f": {a['customer']}" if a.get("customer") else ""), _orders, private=True),
    Tool("get_sales_pipeline", "Cơ hội bán hàng đang mở trong CRM theo giai đoạn, ngày dự kiến chốt, cơ hội đã trễ. expected là giá trị nhân khả năng thành "
         "công ước lượng theo giai đoạn, không phải số cam kết.", _obj([]), lambda a: "Xem cơ hội bán hàng trong CRM", _pipeline, private=True),
    Tool("get_data_checks", "Đối chiếu số nhân viên ghi trong báo cáo với CRM và kế toán: chỗ lệch kèm chứng từ giải thích được (reason), số xưởng chờ "
         "duyệt (pending, doubt = nghi gõ nhầm), và lần đồng bộ cuối của từng nguồn. Dùng khi hỏi số liệu có đúng không, có lệch không, lấy từ đâu.",
         _obj([]), lambda a: "Đối chiếu báo cáo với CRM, kế toán", _checks, private=True),
    Tool("decide_report_figure", "Duyệt số xưởng trong báo cáo để ghi vào số liệu (approve, value nếu cần sửa), hoặc bỏ qua / đánh dấu đã xem một chỗ lệch "
         "(dismiss). figure_id lấy từ get_data_checks. Người dùng phải bấm duyệt.",
         _obj(["figure_id", "action"], figure_id={"type": "integer"}, action=_STR | {"enum": ["approve", "dismiss"]}, value={"type": ["number", "null"]}),
         lambda a: "Duyệt số trong báo cáo", _decide, True, _preview, private=True),
]
