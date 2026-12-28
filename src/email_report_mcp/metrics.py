"""Số liệu kinh doanh theo ngày, trích từ báo cáo (doanh thu, đơn hàng, thu tiền, sản lượng...).

Mỗi dòng = một chỉ số (code) của một ngày, có thể chia theo một chiều (dim: vùng, kênh, xưởng). Ghi lại cùng
(ngày, code, dim) là sửa số cũ, nên báo cáo gửi lại / đính chính không bị cộng trùng.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from . import db
from .db import connect, nfc

SCHEMA = """
CREATE TABLE IF NOT EXISTS business_metrics (
    id                INTEGER PRIMARY KEY,
    day               TEXT NOT NULL,              -- YYYY-MM-DD
    code              TEXT NOT NULL,              -- xem METRICS
    dim               TEXT NOT NULL DEFAULT '',   -- vùng / kênh / xưởng ('' = toàn công ty)
    value             REAL NOT NULL,
    source_report_id  INTEGER REFERENCES reports(id) ON DELETE SET NULL,
    updated_at        TEXT NOT NULL,
    UNIQUE(day, code, dim)
);
CREATE INDEX IF NOT EXISTS idx_metrics_code ON business_metrics(code, day);
"""

# better: chiều nào là tốt (up / down) để tô màu tăng giảm
METRICS: dict[str, dict[str, str]] = {
    "doanh_thu": {"name": "Doanh thu", "unit": "đồng", "better": "up"},
    "don_hang": {"name": "Đơn hàng", "unit": "đơn", "better": "up"},
    "thu_tien": {"name": "Tiền thu về", "unit": "đồng", "better": "up"},
    "san_luong": {"name": "Sản lượng", "unit": "bộ đèn", "better": "up"},
    "ty_le_loi": {"name": "Tỷ lệ lỗi", "unit": "%", "better": "down"},
}
SYSTEMS = {"crm": "CRM", "accounting": "phần mềm kế toán"}
_AVERAGE = {"ty_le_loi"}   # chỉ số lấy trung bình thay vì cộng dồn
TARGETS_KEY = "metric_targets"   # {code: mục tiêu cho PERIOD ngày}
PERIOD = 28   # mặc định so 4 tuần với 4 tuần trước: hai kỳ có cùng số thứ Bảy, Chủ nhật nên không lệch


def save(items: list[dict]) -> dict:
    """items: [{day, code, value, dim?, source?, source_report_id?}]. Số phần mềm khác đang giữ thì không sửa tay được."""
    saved, errors = 0, []
    niso = db._now()
    with connect() as conn:
        for i, it in enumerate(items):
            try:
                code = str(it.get("code") or "").strip()
                if code not in METRICS:
                    raise ValueError(f"code phải là một trong {list(METRICS)}")
                day = db._check_date(it.get("day"), "day")
                if not day:
                    raise ValueError("thiếu day")
                value = float(it["value"])
                if value != value or abs(value) > 1e15:
                    raise ValueError("value không hợp lệ")
                rid = it.get("source_report_id")
                if rid and not conn.execute("SELECT 1 FROM reports WHERE id=?", (rid,)).fetchone():
                    rid = None
                dim, source = nfc(it.get("dim")).strip(), it.get("source")
                old = conn.execute("SELECT source FROM business_metrics WHERE day=? AND code=? AND dim=?", (day, code, dim)).fetchone()
                if old and old["source"] in SYSTEMS and source not in SYSTEMS:
                    raise ValueError(f"{METRICS[code]['name']} ngày {day} lấy từ {SYSTEMS[old['source']]}, cần sửa ở phần mềm đó")
                conn.execute("INSERT INTO business_metrics(day, code, dim, value, source, source_report_id, updated_at) "
                             "VALUES (?,?,?,?,?,?,?) ON CONFLICT(day, code, dim) DO UPDATE SET value=excluded.value, source=excluded.source, "
                             "source_report_id=COALESCE(excluded.source_report_id, source_report_id), "
                             "updated_at=excluded.updated_at",
                             (day, code, dim, value, source, rid, niso))
                saved += 1
            except (KeyError, TypeError, ValueError) as e:
                errors.append({"index": i, "error": str(e)})
    return {"saved": saved, "errors": errors}


def targets() -> dict[str, float]:
    return db.get_setting(TARGETS_KEY) or {}


def _agg(code: str) -> str:
    return "AVG(value)" if code in _AVERAGE else "SUM(value)"


def _total(conn: Any, code: str, df: str, dt: str) -> float | None:
    return conn.execute(f"SELECT {_agg(code)} FROM business_metrics WHERE code=? AND day BETWEEN ? AND ?",
                        (code, df, dt)).fetchone()[0]


def _end(date_to: str | None) -> date:
    """Ngày cuối kỳ; mặc định = ngày gần nhất đã trọn số liệu (số CRM của hôm nay còn đang chạy, xem today_so_far)."""
    day = db._check_date(date_to, "date_to")
    if not day:
        with connect() as conn:
            day = conn.execute("SELECT MAX(day) FROM business_metrics WHERE day < ? OR (day = ? AND "
                               "COALESCE(source, '') NOT IN ('crm', 'accounting'))", (db.today(), db.today())).fetchone()[0]
    return date.fromisoformat(day or db.today())


def summary(days: int = PERIOD, date_to: str | None = None) -> dict:
    """Mỗi chỉ số: tổng kỳ này, kỳ trước cùng số ngày, % thay đổi, mục tiêu, và chia theo chiều (vùng)."""
    days = max(1, min(int(days), 366))
    end = _end(date_to)
    df, dt = (end - timedelta(days=days - 1)).isoformat(), end.isoformat()
    pf, pt = (end - timedelta(days=2 * days - 1)).isoformat(), (end - timedelta(days=days)).isoformat()
    goal = targets()
    out = []
    with connect() as conn:
        for code, info in METRICS.items():
            cur = _total(conn, code, df, dt)
            if cur is None:
                continue
            prev = _total(conn, code, pf, pt)
            dims = {r[0]: [r[1], None] for r in conn.execute(
                f"SELECT dim, {_agg(code)} FROM business_metrics WHERE code=? AND day BETWEEN ? AND ? AND dim<>'' "
                "GROUP BY dim", (code, df, dt))}
            for r in conn.execute(f"SELECT dim, {_agg(code)} FROM business_metrics WHERE code=? AND day BETWEEN ? AND ? "
                                  "AND dim<>'' GROUP BY dim", (code, pf, pt)):
                dims.setdefault(r[0], [0, None])[1] = r[1]
            target = goal.get(code)
            if target and code not in _AVERAGE:
                target = target * days / PERIOD
            out.append({"code": code, **info, "value": round(cur, 2), "previous": prev and round(prev, 2),
                        "change_pct": _pct(cur, prev), "target": target,
                        "target_pct": round(cur / target * 100, 1) if target else None,
                        "by_dim": [{"dim": k, "value": round(v[0], 2), "previous": v[1] and round(v[1], 2),
                                    "change_pct": _pct(v[0], v[1])}
                                   for k, v in sorted(dims.items(), key=lambda kv: -kv[1][0])]})
    return {"date_from": df, "date_to": dt, "days": days, "compare_from": pf, "compare_to": pt, "metrics": out}


def _pct(cur: float | None, prev: float | None) -> float | None:
    return round((cur - prev) / prev * 100, 1) if cur is not None and prev else None


def series(code: str, days: int = PERIOD, date_to: str | None = None) -> dict:
    """Chuỗi theo ngày, mỗi chiều một dòng: {"days": [...], "series": [{"dim", "values": [...]}]} (ngày trống = None)."""
    if code not in METRICS:
        raise ValueError(f"code phải là một trong {list(METRICS)}")
    days = max(1, min(int(days), 366))
    end = _end(date_to)
    axis = [(end - timedelta(days=days - 1 - i)).isoformat() for i in range(days)]
    with connect() as conn:
        rows = conn.execute("SELECT day, dim, value FROM business_metrics WHERE code=? AND day BETWEEN ? AND ?",
                            (code, axis[0], axis[-1])).fetchall()
    data: dict[str, dict[str, float]] = {}
    for r in rows:
        data.setdefault(r["dim"], {})[r["day"]] = r["value"]
    order = sorted(data, key=lambda k: -sum(data[k].values()))
    return {"code": code, **METRICS[code], "days": axis,
            "series": [{"dim": k or "Toàn công ty", "values": [data[k].get(d) for d in axis]} for k in order]}


def today_so_far() -> dict | None:
    """Số hôm nay tới giờ từ CRM, kế toán. None khi chưa có gì."""
    with connect() as conn:
        rows = dict(conn.execute("SELECT code, SUM(value) FROM business_metrics WHERE day=? AND source IN ('crm', 'accounting') GROUP BY code",
                                 (db.today(),)).fetchall())
    return {k: rows.get(k, 0) for k in ("doanh_thu", "don_hang", "thu_tien")} if any(rows.values()) else None
