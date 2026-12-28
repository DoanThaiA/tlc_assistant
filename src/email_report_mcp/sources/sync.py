"""Đồng bộ một chiều từ phần mềm ngoài. Chạy lại bao nhiêu lần cũng ra cùng kết quả (khoá theo mã bản ghi của nguồn)."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from .. import clock, db, metrics
from ..ceo import cash, customers
from ..ceo.common import money
from ..db import connect
from . import connectors, reports

log = logging.getLogger("email_report_mcp")

SCHEMA = """
CREATE TABLE IF NOT EXISTS source_runs (          -- mỗi lần đồng bộ một dòng
    id           INTEGER PRIMARY KEY,
    source       TEXT NOT NULL,                   -- crm | accounting
    started_at   TEXT NOT NULL,
    finished_at  TEXT,
    status       TEXT NOT NULL,                   -- ok | failed
    counts       TEXT NOT NULL DEFAULT '{}',      -- JSON {loại bản ghi: số dòng}
    cursor       TEXT NOT NULL DEFAULT '',        -- mốc lấy tiếp lần sau
    error        TEXT,
    actor        TEXT
);
CREATE INDEX IF NOT EXISTS idx_source_runs ON source_runs(source, id);

CREATE TABLE IF NOT EXISTS crm_orders (
    ref          TEXT PRIMARY KEY,                -- mã đơn trong CRM
    day          TEXT NOT NULL,
    region       TEXT NOT NULL,
    customer     TEXT NOT NULL,
    customer_id  INTEGER REFERENCES ceo_customers(id) ON DELETE SET NULL,
    amount       REAL NOT NULL,
    status       TEXT NOT NULL,                   -- won | cancelled
    owner        TEXT,
    items        TEXT,
    synced_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_crm_orders_day ON crm_orders(day, region);
CREATE INDEX IF NOT EXISTS idx_crm_orders_customer ON crm_orders(customer_id, day);

CREATE TABLE IF NOT EXISTS crm_deals (            -- cơ hội bán hàng
    ref          TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    customer     TEXT,
    customer_id  INTEGER REFERENCES ceo_customers(id) ON DELETE SET NULL,
    stage        TEXT NOT NULL,                   -- xem STAGES
    amount       REAL NOT NULL,
    close_day    TEXT,
    owner        TEXT,
    note         TEXT,
    synced_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS acc_receipts (         -- tiền khách trả đã vào sổ
    ref          TEXT PRIMARY KEY,
    day          TEXT NOT NULL,
    customer     TEXT NOT NULL,
    customer_id  INTEGER REFERENCES ceo_customers(id) ON DELETE SET NULL,
    amount       REAL NOT NULL,
    synced_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_acc_receipts_day ON acc_receipts(day);

CREATE TABLE IF NOT EXISTS acc_balances (         -- số dư cuối ngày
    day          TEXT PRIMARY KEY,
    amount       REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS report_figures (       -- số đọc được trong email báo cáo (reports.py, checks.py)
    id           INTEGER PRIMARY KEY,
    report_id    INTEGER NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
    code         TEXT NOT NULL,                   -- metrics.METRICS
    dim          TEXT NOT NULL DEFAULT '',        -- vùng / xưởng
    day          TEXT NOT NULL,
    value        REAL NOT NULL,
    step         REAL NOT NULL,                   -- độ mịn của số viết trong thư ("1,29 tỷ" -> 10 triệu)
    quote        TEXT NOT NULL,                   -- câu gốc
    doubt        TEXT,
    status       TEXT NOT NULL DEFAULT 'new',     -- new | approved | dismissed
    saved_value  REAL,
    note         TEXT,
    decided_by   TEXT,
    decided_at   TEXT,
    created_at   TEXT NOT NULL,
    UNIQUE(report_id, code, dim, day)
);
CREATE INDEX IF NOT EXISTS idx_report_figures_slot ON report_figures(code, dim, day);

CREATE TABLE IF NOT EXISTS report_scans (         -- email đã đọc số; nội dung đổi thì đọc lại
    report_id    INTEGER PRIMARY KEY REFERENCES reports(id) ON DELETE CASCADE,
    size         INTEGER NOT NULL
);
"""

STAGES = {"new": ("Mới tiếp cận", .1), "quote": ("Đã báo giá", .3), "negotiate": ("Đang chốt giá", .6), "contract": ("Chờ ký hợp đồng", .85),
          "won": ("Đã ký", 1.0), "lost": ("Không thành", 0.0)}
EVERY_MINUTES = 15
TYPES = {"customer": "khách hàng", "order": "đơn hàng", "deal": "cơ hội", "receipt": "phiếu thu", "debt": "công nợ", "balance": "số dư",
         "plan": "khoản sắp thu chi"}
_ALLOWED = {"crm": ("customer", "order", "deal"), "accounting": ("receipt", "debt", "balance", "plan")}
_lock = threading.Lock()


def _day(r: dict, key: str = "day") -> str:
    d = db._check_date(r.get(key), "ngày")
    if not d:
        raise ValueError(f"bản ghi {r.get('ref')} thiếu ngày")
    return d


def _amount(r: dict, key: str = "amount") -> float:
    v = money(r.get(key), f"số tiền của {r.get('ref')}")
    if v is None:
        raise ValueError(f"bản ghi {r.get('ref')} thiếu số tiền")
    return v


def _upsert(conn: sqlite3.Connection, table: str, key: str, row: dict[str, Any]) -> None:
    cols = list(row)
    conn.execute(f"INSERT INTO {table}({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) ON CONFLICT({key}) DO UPDATE SET "
                 + ", ".join(f"{c}=excluded.{c}" for c in cols if c != key), list(row.values()))


def _days_of(conn: sqlite3.Connection, table: str, ref: str, cols: str) -> tuple | None:
    r = conn.execute(f"SELECT {cols} FROM {table} WHERE ref=?", (ref,)).fetchone()
    return tuple(r) if r else None


def _apply(conn: sqlite3.Connection, source: str, records: list[dict]) -> Counter:
    now, counts = db._now(), Counter()
    order = _ALLOWED[source]
    for r in records:
        if r.get("type") not in order:
            raise ValueError(f"nguồn {source} trả loại bản ghi lạ: {r.get('type')!r}")
    sales: set[tuple[str, str]] = set()      # (ngày, vùng) cần tính lại
    paid: set[str] = set()
    ids: dict[str, int] | None = None
    for r in sorted(records, key=lambda r: order.index(r["type"])):      # khách hàng trước, để đơn gắn được vào khách
        kind = r["type"]
        counts[kind] += 1
        if kind == "customer":
            customers.save({k: r[k] for k in ("name", "kind", "region", "owner", "contact", "monthly_sales", "credit_limit") if r.get(k) is not None}
                           | ({"finance_day": r["day"]} if r.get("day") else {}))
            continue
        if ids is None:
            ids = {x["name"]: x["id"] for x in conn.execute("SELECT id, name FROM ceo_customers")}
        who = ids.get(r.get("customer") or "")
        if kind == "order":
            day, region = _day(r), str(r.get("region") or "")
            if (old := _days_of(conn, "crm_orders", r["ref"], "day, region")):
                sales.add(old)  # type: ignore[arg-type]
            sales.add((day, region))
            _upsert(conn, "crm_orders", "ref", {"ref": r["ref"], "day": day, "region": region, "customer": r["customer"], "customer_id": who,
                    "amount": _amount(r), "status": "cancelled" if r.get("status") == "cancelled" else "won", "owner": r.get("owner"),
                    "items": r.get("items"), "synced_at": now})
        elif kind == "deal":
            if r.get("stage") not in STAGES:
                raise ValueError(f"cơ hội {r['ref']} có giai đoạn lạ: {r.get('stage')!r}")
            _upsert(conn, "crm_deals", "ref", {"ref": r["ref"], "name": r["name"], "customer": r.get("customer"), "customer_id": who, "stage": r["stage"],
                    "amount": _amount(r), "close_day": db._check_date(r.get("close_day"), "ngày chốt"), "owner": r.get("owner"), "note": r.get("note"),
                    "synced_at": now})
        elif kind == "receipt":
            day = _day(r)
            if (old := _days_of(conn, "acc_receipts", r["ref"], "day")):
                paid.add(old[0])
            paid.add(day)
            _upsert(conn, "acc_receipts", "ref", {"ref": r["ref"], "day": day, "customer": r["customer"], "customer_id": who, "amount": _amount(r),
                                                  "synced_at": now})
        elif kind == "debt":
            if who is None:
                raise ValueError(f"công nợ của khách chưa có trong danh sách: {r.get('customer')!r}")
            customers.save({"debt_overdue": _amount(r, "overdue"), "debt_days": r.get("days"), "finance_day": _day(r)}, who)
        elif kind == "balance":
            day, amount = _day(r), _amount(r)
            _upsert(conn, "acc_balances", "day", {"day": day, "amount": amount})
            if day >= (cash.position()["day"] or ""):
                cash.set_position(amount, day)
        elif kind == "plan":
            have = conn.execute("SELECT id FROM ceo_cash_items WHERE source_ref=?", (r["ref"],)).fetchone()
            try:
                item = cash.save({k: r[k] for k in ("day", "kind", "label", "amount", "certain", "status") if r.get(k) is not None}, have["id"] if have else None)
            except db.Conflict:            # đã có khoản nhập tay cùng tên, cùng ngày: giữ khoản đó
                continue
            conn.execute("UPDATE ceo_cash_items SET source_ref=? WHERE id=?", (r["ref"], item["id"]))
    items: list[dict] = []
    for day, region in sorted(sales):
        total, n = conn.execute("SELECT COALESCE(SUM(amount), 0), COUNT(*) FROM crm_orders WHERE day=? AND region=? AND status='won'",
                                (day, region)).fetchone()
        items += [{"day": day, "dim": region, "code": c, "value": v, "source": "crm"} for c, v in (("doanh_thu", total), ("don_hang", n))]
    for day in sorted(paid):
        total = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM acc_receipts WHERE day=?", (day,)).fetchone()[0]
        items.append({"day": day, "code": "thu_tien", "value": total, "source": "accounting"})
    if items and (errors := metrics.save(items)["errors"]):
        raise ValueError(errors[0]["error"])
    return counts


def _last(conn: sqlite3.Connection, source: str, only_ok: bool = False) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM source_runs WHERE source=?" + (" AND status='ok'" if only_ok else "") + " ORDER BY id DESC LIMIT 1",
                        (source,)).fetchone()


def run(source: str, actor: str | None = None) -> dict:
    """Đồng bộ một nguồn. Lỗi thì không ghi nửa chừng: dữ liệu giữ như lần trước, lần sau lấy lại từ mốc cũ."""
    c = connectors.connected().get(source)
    if c is None:
        raise ValueError("Nguồn này chưa được nối")
    with _lock:
        started = db._now()
        with connect() as conn:
            old = _last(conn, source, only_ok=True)
        cursor = old["cursor"] if old else ""
        try:
            batch = c.fetch(cursor)
            with db.single_transaction(), connect() as conn:
                counts = _apply(conn, source, batch.records)
            row = {"status": "ok", "counts": dict(counts), "cursor": batch.cursor or cursor, "error": None}
        except Exception as e:  # noqa: BLE001 - lỗi của phần mềm ngoài phải hiện ra trang, không làm sập máy chủ
            log.warning("Đồng bộ %s lỗi: %s", source, e)
            row = {"status": "failed", "counts": {}, "cursor": cursor, "error": str(e)[:300] or type(e).__name__}
        with connect() as conn:
            conn.execute("INSERT INTO source_runs(source, started_at, finished_at, status, counts, cursor, error, actor) VALUES (?,?,?,?,?,?,?,?)",
                         (source, started, db._now(), row["status"], json.dumps(row["counts"]), row["cursor"], row["error"], actor))
            conn.execute("DELETE FROM source_runs WHERE source=? AND id NOT IN (SELECT id FROM source_runs WHERE source=? ORDER BY id DESC LIMIT 200)",
                         (source, source))
    return {"source": source, "name": c.name, "status": row["status"], "error": row["error"], "total": sum(row["counts"].values()),
            "summary": describe(row["counts"])}


def describe(counts: dict[str, int]) -> str:
    return ", ".join(f"{n:,} {TYPES[k]}".replace(",", ".") for k, n in counts.items()) or "không có gì mới"


def tick() -> None:
    """Bộ hẹn giờ gọi mỗi nhịp: nguồn nào quá 15 phút chưa đồng bộ thì đồng bộ, rồi đọc báo cáo mới. Chưa nối nguồn nào thì không làm gì."""
    if not connectors.connected():
        return
    limit = (clock.now() - timedelta(minutes=EVERY_MINUTES)).isoformat(timespec="seconds")
    for source in connectors.connected():
        with connect() as conn:
            last = _last(conn, source)
        if last is None or last["started_at"] <= limit:
            run(source, "tự động")
    reports.scan()


def run_all(actor: str | None = None) -> list[dict]:
    """Nút Đồng bộ ngay: mọi nguồn đang nối, rồi đọc báo cáo mới để đối chiếu."""
    out = [run(source, actor) for source in connectors.connected()]
    if out:
        reports.scan()
    return out


def status() -> list[dict]:
    """Từng nguồn: đã nối chưa, lần đồng bộ cuối, đang giữ bao nhiêu dòng."""
    active, out = connectors.connected(), []
    with connect() as conn:
        held = {"crm": [("khách hàng", "SELECT COUNT(*) FROM ceo_customers"), ("đơn hàng", "SELECT COUNT(*) FROM crm_orders"),
                        ("cơ hội", "SELECT COUNT(*) FROM crm_deals")],
                "accounting": [("phiếu thu", "SELECT COUNT(*) FROM acc_receipts"),
                               ("khách còn nợ quá hạn", "SELECT COUNT(*) FROM ceo_customers WHERE debt_overdue > 0"),
                               ("khoản sắp thu chi", "SELECT COUNT(*) FROM ceo_cash_items WHERE source_ref IS NOT NULL AND status='planned'")]}
        for k, label in connectors.KINDS.items():
            c, last = active.get(k), _last(conn, k)
            runs = [dict(r) | {"summary": describe(json.loads(r["counts"]))} for r in conn.execute(
                "SELECT started_at, status, counts, error, actor FROM source_runs WHERE source=? ORDER BY id DESC LIMIT 5", (k,))]
            nxt = (datetime.fromisoformat(last["started_at"]) + timedelta(minutes=EVERY_MINUTES)).isoformat() if c and last else None
            out.append({"id": k, "label": label, "name": c.name if c else None, "connected": c is not None, "simulated": bool(c and c.simulated),
                        "gives": connectors.GIVES[k], "last": runs[0] if runs else None, "next_at": nxt, "runs": runs,
                        "held": [{"label": name, "count": conn.execute(q).fetchone()[0]} for name, q in held[k]] if c else []})
    return out


# --- Đọc lại ---------------------------------------------------------------------------------------------------------------------
def orders(customer: str | None = None, region: str | None = None, date_from: str | None = None, date_to: str | None = None, limit: int = 30) -> dict:
    where, args = ["1=1"], []
    if customer:
        c = customers.find(customer)
        where.append("customer_id=?" if c else "norm(customer) LIKE '%' || norm(?) || '%'")
        args.append(c["id"] if c else customer)
    if region:
        where.append("norm(region)=norm(?)")
        args.append(region)
    for value, op in ((date_from, ">="), (date_to, "<=")):
        if (d := db._check_date(value, "ngày")):
            where.append(f"day {op} ?")
            args.append(d)
    w = " AND ".join(where)
    with connect() as conn:
        n, total, cancelled = conn.execute("SELECT COALESCE(SUM(status='won'), 0), COALESCE(SUM(CASE WHEN status='won' THEN amount END), 0), "
                                           f"COALESCE(SUM(status='cancelled'), 0) FROM crm_orders WHERE {w}", args).fetchone()
        rows = [dict(r) for r in conn.execute("SELECT ref, day, region, customer, customer_id, amount, status, owner, items FROM crm_orders "
                                              f"WHERE {w} ORDER BY day DESC, ref DESC LIMIT ?", [*args, max(1, min(int(limit), 200))])]
    return {"count": n, "total": total, "cancelled": cancelled, "orders": rows}


def pipeline() -> dict:
    """Cơ hội đang mở, sát ngày chốt nhất trước. expected = giá trị nhân khả năng thành công theo giai đoạn (ước lượng chung, không phải của CRM)."""
    today = db.today()
    with connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM crm_deals ORDER BY close_day IS NULL, close_day, amount DESC")]
    for r in rows:
        r["stage_name"], r["chance"] = STAGES[r["stage"]]
        r["late"] = bool(r["close_day"] and r["close_day"] < today and r["stage"] not in ("won", "lost"))
    live = [r for r in rows if r["stage"] not in ("won", "lost")]
    stages = [{"id": k, "name": name, "chance": p, "count": sum(1 for r in live if r["stage"] == k), "amount": sum(r["amount"] for r in live if r["stage"] == k)}
              for k, (name, p) in STAGES.items() if k not in ("won", "lost")]
    return {"deals": live, "won": [r for r in rows if r["stage"] == "won"], "stages": stages, "total": sum(r["amount"] for r in live),
            "expected": round(sum(r["amount"] * r["chance"] for r in live))}
