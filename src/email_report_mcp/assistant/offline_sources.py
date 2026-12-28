"""Bộ não mô phỏng, phần CRM, kế toán và đối chiếu số liệu."""

from __future__ import annotations

import re

from .. import clock
from ..ceo import customers
from ..db import norm
from .offline import _dm, _get, Failed, Intent, money, Results


def _raw(r: Results, name: str) -> str | None:
    """Lỗi hoặc câu "chưa nối": trả nguyên văn."""
    x = _get(r, name)
    return str(x) if isinstance(x, (Failed, str)) else None


def _place(x: dict) -> str:
    return f"{x['name']} {x['dim']}".strip() + f" ngày {_dm(x['day'])}"


def checks_view(_: str) -> Intent:
    def answer(r: Results) -> str:
        if (no := _raw(r, "get_data_checks")):
            return no
        d = _get(r, "get_data_checks")
        bad, wait = d["mismatches"], d["pending"]
        out = [f"Trong {d['days']} ngày qua em so **{d['checked']} con số** trong báo cáo với CRM và kế toán: **{d['matched']} số khớp**, "
               + (f"**{len(bad)} số lệch**." if bad else "không có số lệch nào chưa xem.")]
        for x in bad[:6]:
            out.append(f"**{_place(x)}**: báo cáo ghi {x['value_text']}, {x['source']} có {x['stored_text']}, {x['gap_text']}.\n"
                       + (x["reason"] or "Em chưa tìm thấy chứng từ nào giải thích phần lệch") + f". [{x['sender']}](email:{x['report_id']})")
        if wait:
            out.append("### Số xưởng chờ duyệt\n" + "\n".join(
                f"- {_place(x)}: {x['value_text']}" + (f", đang ghi {x['stored_text']}" if x["stored_text"] else "") + (f". **{x['doubt']}**" if x["doubt"] else "")
                + f" [{x['sender']}](email:{x['report_id']})" for x in wait[:6]))
        if bad or wait:
            out.append("Số trên Bàn điều hành đang theo CRM và kế toán, không theo số trong báo cáo. Xử lý ở trang [Kết nối dữ liệu](page:sources).")
        return "\n\n".join(out)

    return Intent([[("get_data_checks", {})]], answer)


def origin_view(_: str) -> Intent:
    def answer(r: Results) -> str:
        if (no := _raw(r, "get_data_checks")):
            return no
        rows = []
        for s in _get(r, "get_data_checks")["sources"]:
            last = s["last"]
            state = "chưa nối" if not s["connected"] else "lỗi: " + last["error"] if last and last["error"] else f"đồng bộ lúc {last['started_at'][11:16]} {_dm(last['started_at'])}" if last else "chưa đồng bộ"
            rows.append(f"- **{s['name'] or s['label']}**: {s['gives'][0].lower() + s['gives'][1:]} ({state})")
        return "Số liệu lấy từ các nguồn sau:\n\n" + "\n".join(rows) + ("\n- **Email báo cáo**: sản lượng, tỷ lệ lỗi của xưởng; các số khác trong thư chỉ dùng để đối chiếu"
                "\n\nCRM và kế toán đang là bản mô phỏng. Xem ở trang [Kết nối dữ liệu](page:sources).")

    return Intent([[("get_data_checks", {})]], answer)


def pipeline_view(_: str) -> Intent:
    def answer(r: Results) -> str:
        if (no := _raw(r, "get_sales_pipeline")):
            return no
        d = _get(r, "get_sales_pipeline")
        if not d["deals"]:
            return "CRM hiện không có cơ hội bán hàng nào đang mở."
        late = [x for x in d["deals"] if x["late"]]
        out = [f"Đang có **{len(d['deals'])} cơ hội**, tổng **{money(d['total'])}**. Nhân với khả năng thành công ước lượng theo giai đoạn thì còn khoảng {money(d['expected'])}."]
        out.append("| Cơ hội | Giá trị | Giai đoạn | Dự kiến chốt | Người lo |\n|---|---:|---|---|---|\n" + "\n".join(
            f"| {x['name']} | {money(x['amount'])} | {x['stage_name']} | {_dm(x['close_day']) if x['close_day'] else ''} | {x['owner'] or ''} |" for x in d["deals"]))
        for x in late:
            out.append(f"**{x['name']}** đã quá ngày dự kiến chốt {_dm(x['close_day'])}. {x['note'] or ''} Nên hỏi {x['owner']}.")
        return "\n\n".join(out)

    return Intent([[("get_sales_pipeline", {})]], answer)


def orders_view(text: str) -> Intent:
    who = customers.mentioned(text)
    today = clock.now().date().isoformat()
    args = {"customer": who[0]["name"], "limit": 8} if who else {"date_from": today, "limit": 30}

    def answer(r: Results) -> str:
        if (no := _raw(r, "get_sales_orders")):
            return no
        d = _get(r, "get_sales_orders")
        if not d["orders"]:
            return (f"CRM chưa có đơn nào của {who[0]['name']}." if who else "Hôm nay CRM chưa có đơn nào.") + " Bấm **Đồng bộ ngay** ở trang [Kết nối dữ liệu](page:sources) để lấy số mới nhất."
        head = (f"{who[0]['name']} có **{d['count']} đơn** trong CRM, tổng **{money(d['total'])}**. Gần nhất:" if who
                else f"Hôm nay có **{d['count']} đơn**, tổng **{money(d['total'])}**" + (f", {d['cancelled']} đơn huỷ" if d["cancelled"] else "") + ".")
        return head + "\n\n| Mã | Ngày | Khách | Giá trị | Hàng |\n|---|---|---|---:|---|\n" + "\n".join(
            f"| {x['ref']} | {_dm(x['day'])} | {x['customer']} | {money(x['amount'])}{' (đã huỷ)' if x['status'] == 'cancelled' else ''} | {x['items'] or ''} |" for x in d["orders"][:12])

    return Intent([[("get_sales_orders", args)]], answer)


def question(text: str) -> Intent | None:
    q = norm(text)
    has = lambda p: re.search(p, q) is not None  # noqa: E731
    if has(r"\blech\b|doi chieu|so lieu .*(dung|sai|khop|tin duoc)|khop (voi|voi nhau)?.*(crm|ke toan|bao cao)|bao cao .*(khop|sai so)") and not has(r"cong no nha cung cap"):
        return checks_view(text)
    if has(r"(so lieu|con so|doanh thu|so nay) .*(lay|den) tu dau|nguon (du|so) lieu|\bcrm\b.*(dong bo|ket noi)|dong bo (luc|gan|lan)"):
        return origin_view(text)
    if has(r"co hoi (ban hang|nao|dang|lon)|cac co hoi|pipeline|(hop dong|don|du an) .*sap (chot|ky)|sap (chot|ky) (duoc )?(hop dong|don|du an)"):
        return pipeline_view(text)
    if has(r"don (hang )?(moi|hom nay)|hom nay .*(bao nhieu|may) don|hom nay ban duoc|don hang (cua|gan day)|(mua|dat) gi gan day"):
        return orders_view(text)
    return None
