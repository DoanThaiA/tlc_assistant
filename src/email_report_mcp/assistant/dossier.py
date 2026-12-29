"""Viết hồ sơ một cuộc họp thành văn bản từ meetings.prep: dùng cho câu trả lời mô phỏng và cho file Word, PDF."""

from __future__ import annotations

from .. import clock
from ..ceo import meetings
from .offline import _dm, _mail, _msg, _task, money, pct


def _vi(v: float | None, unit: str = "%") -> str:
    return str(v).replace(".", ",") + unit


def _amount(v: float, unit: str) -> str:
    if unit == "đồng":
        return money(v)
    return _vi(round(v, 2), " " + unit) if abs(v) < 100 and v != int(v) else f"{v:,.0f} {unit}".replace(",", ".")


def _points(points: list[dict], asked: bool) -> list[str]:
    """Từng điều cần chốt: số liệu, bằng chứng tìm được, hoặc nói thẳng là chưa thấy."""
    def source(x: dict) -> str:
        return f"[{x['who']}" + (f", {_dm(x['at'])}" if x["at"] else "") + f"]({x['kind']}:{x['id']})" if x["kind"] != "file" else f"({x['who']})"

    out = []
    for p in points:
        lines = [f"- {n['name']}: **{_amount(n['value'], n['unit'])}**"
                 + (f", {pct(n['change_pct'])} so với kỳ trước" if n["change_pct"] is not None else "") for n in p["numbers"]]
        lines += [f"- {x['text']} {source(x)}" for x in p["items"]]
        if lines or asked:
            out.append(f"### {p['text'][:1].upper() + p['text'][1:] if asked else 'Liên quan tới cuộc họp'}\n" + ("\n".join(lines) or "- Chưa thấy email, tin Zalo hay tài liệu nào nói về ý này."))
    return out


def sections(p: dict, paper: bool = False) -> list[str]:
    """Các mục của hồ sơ, Markdown. p: kết quả meetings.prep, thêm "files". paper: bản để in, chỉ ghi tên tài liệu."""
    m, c, out = p["meeting"], p.get("customer"), []
    out += _points(p["points"], bool(m["goal"]))
    if p["files"]:
        out.append("### Tài liệu đính kèm\n" + "\n".join(f"- {f['name']}" if paper else f"- {f['name']}: " + (f"{f['chars']:,} ký tự đã đọc".replace(",", ".") if f["chars"] else
                                                                              f["note"] or f["status_name"]) for f in p["files"]))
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
    return out


def export(meeting_id: int) -> tuple[str, str]:
    """(tên, nội dung) để xuất file. Họp xong rồi thì xuất biên bản, chưa họp thì xuất hồ sơ chuẩn bị."""
    m = meetings.get(meeting_id)
    if not m:
        raise ValueError(f"Không có cuộc họp #{meeting_id}")
    facts = [("Thời gian", f"{m['when']}/{m['start_at'][:4]}"), ("Địa điểm", m["place"]), ("Người dự", ", ".join(m["attendees"])), ("Khách hàng", m["customer"])]
    out = ["\n".join(f"**{k}:** {v}" for k, v in facts if v)]
    if m["goal"]:
        out.append(f"**Cần chốt:** {m['goal']}")
    if m["note"]:
        return f"Biên bản họp: {m['title']}", "\n\n".join([*out, "### Nội dung\n" + m["note"]])
    out.append(f"**Lập lúc:** {clock.now():%H:%M %d/%m/%Y}")
    return f"Hồ sơ họp: {m['title']}", "\n\n".join(out + sections(meetings.prep(meeting_id) | {"files": m["files"]}, paper=True))
