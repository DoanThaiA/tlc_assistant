"""Đọc số trong báo cáo ngày bằng luật cố định (không dùng AI): chỉ thư của nhân viên đang làm, chỉ những câu viết đúng khuôn.
Câu lạ thì bỏ qua, không đoán."""

from __future__ import annotations

import re
import sqlite3
from datetime import date, timedelta

from .. import clock, db, metrics
from ..db import connect, nfc, norm

_NUM = r"(\d+(?:[.,]\d+)*)"
_MONEY = rf"{_NUM}\s*(tỷ|tỉ|triệu|tr)\b"
_UNITS = {"tỷ": 1e9, "tỉ": 1e9, "triệu": 1e6, "tr": 1e6}
_SALES = re.compile(rf"^\W*(?:doanh thu|doanh số)\s*([^:\d]*):\s*{_MONEY}(?:\s*,\s*{_NUM}\s*đơn)?", re.I)
_PAID = re.compile(rf"^\W*thu tiền(?: khách hàng)?(?: trong ngày)?\s*:\s*{_MONEY}", re.I)
_OUTPUT = re.compile(rf"^\W*(xưởng[^:]*):\s*{_NUM}\s*bộ(?:.*?tỷ lệ lỗi\s*{_NUM}\s*%)?", re.I)
_SUBJECT_DAY = re.compile(r"ngày\s+(\d{1,2})/(\d{1,2})(?:/(\d{4}))?", re.I)
WINDOW = 90     # chỉ đọc báo cáo trong chừng này ngày
ODD = 3.0       # lệch hơn 3 lần mức thường thấy thì nghi gõ nhầm


def number(s: str) -> tuple[float, float]:
    """'2.940' -> 2940; '1,29' -> 1.29. Kèm độ mịn: đơn vị của chữ số cuối."""
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", s) or "," in s:
        s = s.replace(".", "").replace(",", ".")
    head, _, tail = s.partition(".")
    return float(f"{head}.{tail or 0}"), 10.0 ** -len(tail)


def _money(num: str, unit: str) -> tuple[float, float]:
    value, step = number(num)
    k = _UNITS[unit.lower()]
    return round(value * k), step * k


def _day(subject: str, default: str) -> str:
    """Thư "Đính chính báo cáo ngày 26/12" nói về ngày 26/12, không phải ngày gửi."""
    m = _SUBJECT_DAY.search(subject or "")
    if not m:
        return default
    sent = date.fromisoformat(default)
    try:
        d = date(int(m[3] or sent.year), int(m[2]), int(m[1]))
        if d > sent and not m[3]:
            d = d.replace(year=d.year - 1)
    except ValueError:
        return default
    return d.isoformat() if timedelta(0) <= sent - d <= timedelta(days=31) else default


def parse(body: str, dims: dict[str, list[str]]) -> list[dict]:
    """[{code, dim, value, step, quote}]. dims: vùng, xưởng đã biết theo từng chỉ số, để tên viết hơi khác vẫn về đúng chỗ."""
    out: list[dict] = []

    def dim_of(code: str, raw: str) -> str | None:
        raw, known = nfc(raw).strip(" -."), dims.get(code) or []
        if not any(known):
            return raw
        key = norm(raw)
        hit = [d for d in known if norm(d) == key] or [d for d in known if key and norm(d).startswith(key + " ")]
        return hit[0] if len(hit) == 1 else None      # không rõ vùng nào thì bỏ, tránh cộng trùng

    def add(code: str, dim: str | None, value: float, step: float, quote: str) -> None:
        if dim is not None and not any((x["code"], x["dim"]) == (code, dim) for x in out):
            out.append({"code": code, "dim": dim, "value": value, "step": step, "quote": quote[:300]})

    for line in nfc(body).splitlines():
        line = line.strip()
        if m := _SALES.match(line):
            add("doanh_thu", dim_of("doanh_thu", m[1]), *_money(m[2], m[3]), line)
            if m[4]:
                add("don_hang", dim_of("don_hang", m[1]), number(m[4])[0], 1, line)
        elif m := _PAID.match(line):
            add("thu_tien", "", *_money(m[1], m[2]), line)
        elif m := _OUTPUT.match(line):
            add("san_luong", dim_of("san_luong", m[1]), number(m[2])[0], 1, line)
            if m[3]:
                add("ty_le_loi", dim_of("ty_le_loi", m[1]), *number(m[3]), line)
    return out


def _doubt(conn: sqlite3.Connection, code: str, dim: str, day: str, value: float) -> str | None:
    since = (date.fromisoformat(day) - timedelta(days=28)).isoformat()
    usual = sorted(r[0] for r in conn.execute("SELECT value FROM business_metrics WHERE code=? AND dim=? AND day BETWEEN ? AND ?",
                                              (code, dim, since, day)))
    if len(usual) < 5:
        return None
    mid = usual[len(usual) // 2]
    if not mid or mid / ODD <= value <= mid * ODD:
        return None
    text = f"{mid:,.0f}".replace(",", ".") if mid >= 100 else f"{mid:.2f}".replace(".", ",")
    return f"Khác xa mức thường ngày ({text} {metrics.METRICS[code]['unit']}), có thể gõ nhầm"


def scan() -> int:
    """Đọc các báo cáo ngày chưa đọc (hoặc nội dung đã đổi). Trả về số thư vừa đọc."""
    since, now = (clock.now().date() - timedelta(days=WINDOW)).isoformat(), db._now()
    with connect() as conn:
        todo = conn.execute(
            "SELECT r.id, r.subject, r.report_date, r.body_text FROM reports r JOIN employees e ON lower(e.email)=lower(r.sender_email) AND e.active=1 "
            "LEFT JOIN report_scans s ON s.report_id=r.id WHERE r.status='kept' AND r.category='bao_cao_ngay' AND r.report_date >= ? "
            "AND (s.report_id IS NULL OR s.size <> length(COALESCE(r.body_text, ''))) ORDER BY r.id LIMIT 3000", (since,)).fetchall()
        if not todo:
            return 0
        dims: dict[str, list[str]] = {}
        for r in conn.execute("SELECT DISTINCT code, dim FROM business_metrics"):
            dims.setdefault(r["code"], []).append(r["dim"])
        for r in todo:
            day = _day(r["subject"], r["report_date"])
            conn.execute("DELETE FROM report_figures WHERE report_id=? AND status='new'", (r["id"],))
            for f in parse(r["body_text"] or "", dims):
                conn.execute("INSERT OR IGNORE INTO report_figures(report_id, code, dim, day, value, step, quote, doubt, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                             (r["id"], f["code"], f["dim"], day, f["value"], f["step"], f["quote"], _doubt(conn, f["code"], f["dim"], day, f["value"]), now))
            conn.execute("INSERT OR REPLACE INTO report_scans(report_id, size) VALUES (?,?)", (r["id"], len(r["body_text"] or "")))
    return len(todo)
