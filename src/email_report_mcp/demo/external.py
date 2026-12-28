"""CRM và phần mềm kế toán MÔ PHỎNG cho bản demo. Đóng vai hệ thống bên ngoài: giữ bản ghi riêng trong bảng sim_records, phần đồng bộ
(sources/) chỉ đọc được qua fetch() như đọc một phần mềm thật. Số dựng từ chính công ty mẫu nên khớp với email, Zalo."""

from __future__ import annotations

import json
import random
import sqlite3
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from .. import clock, db, ingest
from ..ceo import cash, customers
from ..sources import Batch
from . import company as co, daily
from .timeline import Timeline, is_work_day

_SCHEMA = """CREATE TABLE IF NOT EXISTS sim_records (
    rev INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, type TEXT NOT NULL, ref TEXT NOT NULL, data TEXT NOT NULL, UNIQUE(source, ref))"""
TR = 1e6
_REGION_CODE = {"Miền Bắc": "MB", "Miền Trung": "MT", "Miền Nam": "MN"}
_SELLER = {region: key for key, region in co.REGIONS.items()}
_SMALL = {"Miền Bắc": ["Điện nước Hoàng Mai", "Cửa hàng Thành Đạt", "Điện máy Phủ Lý", "Đại lý Sông Cầu"],
          "Miền Trung": ["Điện nước Sơn Trà", "Cửa hàng Minh Tâm", "Đại lý Tam Kỳ", "Điện máy Quy Nhơn", "Khách sạn Biển Ngọc"],
          "Miền Nam": ["Điện nước Thủ Đức", "Cửa hàng Tân Phú", "Đại lý Long Xuyên", "Điện máy Biên Hoà", "Khu dân cư Phú Hoà"]}
_ITEMS = ["Downlight 9W", "Panel 600x600", "Tuýp LED 18W", "Đèn pha 100W", "Bulb 12W", "Đèn đường 100W", "Đèn trang trí", "SunEye 22W"]
_DEALS = [   # (tên, khách, giai đoạn, triệu, ngày chốt, người lo, ghi chú)
    ("Chiếu sáng KĐT Đại Phúc Riverside", "Đại Phúc Riverside", "negotiate", 4860, 3, "dung", "Khách xin giảm 3%, chờ CEO duyệt mức giảm."),
    ("Hợp đồng khung cả năm chuỗi Sao Mai", "Chuỗi điện máy Sao Mai", "negotiate", 8400, 12, "mai", "Đang bàn sản lượng, giá và lịch thanh toán."),
    ("Thử 5 cửa hàng đầu chuỗi Nhà Xanh", "Chuỗi Nhà Xanh", "quote", 350, 8, "mai", "Đang làm báo giá."),
    ("80 đèn đường Phú Hoà giai đoạn 2", "Khu dân cư Phú Hoà", "quote", 296, 15, "mai", "Khách hỏi thêm sau giai đoạn 1."),
    ("Thay đèn 14 trường học", "NPP Kinh Bắc", "contract", 1120, 5, "ha", "NPP đã trúng gói, chờ ký phụ lục giao hàng."),
    ("Khu công nghiệp Yên Phong", None, "quote", 980, -2, "ha", "Đã gửi báo giá, chưa có phản hồi."),
    ("Đèn đường năng lượng mặt trời Ban Mê", "NPP Ban Mê", "new", 540, 25, "long", "Chờ R&D báo cấu hình."),
    ("Đơn Tết NPP Gia Định", "NPP Gia Định", "contract", 1350, 2, "mai", "Giao hai đợt, chờ ký xác nhận lịch giao."),
    ("Mở rộng trưng bày SunRoad Cần Thơ", "NPP Cửu Long", "quote", 260, 18, "mai", "Đi kèm 12 kệ trưng bày vừa lắp."),
    ("Đơn đầu năm NPP An Khánh", "NPP An Khánh", "negotiate", 890, 9, "ha", "Khách muốn nâng hạn mức lên 2 tỷ trước khi đặt."),
    ("Thay đèn toà nhà văn phòng Cầu Giấy", None, "new", 420, 30, "ha", "Khách tự liên hệ qua trang công ty."),
    ("Đổi bảng hiệu và hàng trưng bày Hương Giang", "NPP Hương Giang", "new", 180, 22, "long", "Chờ catalogue SunRoad."),
    ("Chiếu sáng bến du thuyền Đà Nẵng", None, "lost", 760, -12, "long", "Khách chọn Hoàng Quang vì chiết khấu cao hơn."),
    ("Gói đèn nhà xưởng Bình Dương", "NPP Bình An", "won", 310, -9, "mai", "Đã giao xong."),
    ("Khách sạn Biển Ngọc", "Khách sạn Biển Ngọc", "won", 960, -20, "dung", "Đã nghiệm thu sảnh và hành lang."),
]


def _put(conn: sqlite3.Connection, source: str, kind: str, ref: str, data: dict) -> None:
    """Thêm hoặc sửa một bản ghi; rev mới để lần đồng bộ sau thấy là đã đổi."""
    conn.execute("INSERT OR REPLACE INTO sim_records(source, type, ref, data) VALUES (?,?,?,?)", (source, kind, ref, json.dumps(data, ensure_ascii=False)))


def _data(conn: sqlite3.Connection, source: str, kind: str, where: str = "", args: tuple = ()) -> list[tuple[str, dict]]:
    return [(r["ref"], json.loads(r["data"])) for r in conn.execute(
        f"SELECT ref, data FROM sim_records WHERE source=? AND type=? {where} ORDER BY rev", (source, kind, *args))]


class Simulated:
    simulated = True

    def __init__(self, id_: str, name: str):
        self.id, self.name = id_, name

    def fetch(self, cursor: str) -> Batch:
        with db.connect() as conn:
            conn.execute(_SCHEMA)
            rows = conn.execute("SELECT * FROM sim_records WHERE source=? AND rev > ? ORDER BY rev", (self.id, int(cursor or 0))).fetchall()
        return Batch([json.loads(r["data"]) | {"type": r["type"], "ref": r["ref"]} for r in rows], str(rows[-1]["rev"]) if rows else cursor)


def connectors() -> list[Any]:
    return [Simulated("crm", "CRM mô phỏng"), Simulated("accounting", "Kế toán mô phỏng")]


# --- Dựng dữ liệu ban đầu ---------------------------------------------------------------------------------------------------------------
def _split(total: int, n: int, rnd: random.Random) -> list[int]:
    """Chia total triệu thành n phần dương, chẵn 0,1 triệu, cộng lại đúng bằng total. Trả về đơn vị 0,1 triệu."""
    weights = [rnd.uniform(0.4, 1.8) for _ in range(n)]
    parts = [max(1, int(total * 10 * w / sum(weights))) for w in weights]
    parts[0] += total * 10 - sum(parts)
    return parts


def _orders(conn: sqlite3.Connection, biz: daily.Business, rows: list[dict]) -> None:
    rnd = random.Random(77)
    sales_of = {r: [c for c in rows if c["region"] == r and c["monthly_sales"]] for r in _REGION_CODE}
    short: dict[str, float] = defaultdict(float)     # khách còn thiếu bao nhiêu so với doanh số tháng của họ
    for (d, region), (value, count) in sorted(biz.sales.items()):
        clients = sales_of[region]
        month = sum(v for (x, r), (v, _) in biz.sales.items() if r == region and abs((x - d).days) <= 15) or value
        for c in clients:
            short[c["name"]] += value * min(c["monthly_sales"] / TR / month, 0.4)
        for i, part in enumerate(sorted(_split(value, count, rnd), reverse=True)):
            top = max(clients, key=lambda c: short[c["name"]])["name"]
            who = top if short[top] >= part / 20 else rnd.choice(_SMALL[region])
            if who == top:
                short[top] -= part / 10
            _put(conn, "crm", "order", f"DH-{d:%y%m%d}-{_REGION_CODE[region]}{i + 1:02d}", {
                "day": d.isoformat(), "region": region, "customer": who, "amount": part * 1e5, "status": "won", "owner": co.name(_SELLER[region]),
                "items": ", ".join(rnd.sample(_ITEMS, rnd.randint(1, 3)))})


def _receipts(conn: sqlite3.Connection, biz: daily.Business) -> None:
    rnd = random.Random(78)
    small = [n for names in _SMALL.values() for n in names]
    for d, value in sorted(biz.cash.items()):
        parts = [(name, paid) for name, paid in [biz.top_payer.get(d, ("", 0))] if name and paid < value]
        left = value - sum(p for _, p in parts)
        cap = min([p for _, p in parts] or [left])
        n = max(6, int(left / max(cap, 1) * 2) + 1)
        amounts = [x / 10 for x in _split(left, n, rnd)]
        parts += [(rnd.choice(small), a) for a in amounts]
        for i, (who, a) in enumerate(parts):
            _put(conn, "accounting", "receipt", f"PT-{d:%y%m%d}-{i + 1:02d}", {"day": d.isoformat(), "customer": who, "amount": round(a * TR)})


def build(t: Timeline, biz: daily.Business) -> None:
    """Gọi sau khi công ty mẫu đã có khách hàng và kế hoạch tiền: chép sang "phần mềm ngoài", thêm đơn, phiếu thu, cơ hội."""
    rows = customers.listing()["customers"]
    with db.connect() as conn:
        conn.execute(_SCHEMA)
        for c in rows:
            _put(conn, "crm", "customer", f"KH-{c['id']:03d}", {k: c[k] for k in ("name", "kind", "region", "owner", "contact", "monthly_sales", "credit_limit")}
                 | {"day": c["finance_day"]})
            if c["debt_overdue"] is not None:
                _put(conn, "accounting", "debt", f"CN-{c['id']:03d}", {"customer": c["name"], "overdue": c["debt_overdue"], "days": c["debt_days"],
                                                                       "day": c["finance_day"]})
        _orders(conn, biz, rows)
        for d, amount, who, items in biz.cancelled:
            _put(conn, "crm", "order", f"DH-{d:%y%m%d}-MT99", {"day": d.isoformat(), "region": "Miền Trung", "customer": who, "amount": amount * TR,
                 "status": "cancelled", "owner": co.name("long"), "items": items})
        for i, (name, who, stage, amount, day, seller, note) in enumerate(_DEALS):
            close = t.work_day(day) if day > 0 else t.today + timedelta(days=day)
            _put(conn, "crm", "deal", f"CH-{i + 1:03d}", {"name": name, "customer": who, "stage": stage, "amount": amount * TR,
                 "close_day": close.isoformat(), "owner": co.name(seller), "note": note})
        _receipts(conn, biz)
        for who, amount in biz.late_receipts:        # khách chuyển cuối giờ, kế toán vào sổ sáng nay
            _put(conn, "accounting", "receipt", f"PT-{t.today:%y%m%d}-01", {"day": t.today.isoformat(), "customer": who, "amount": amount * TR})
        p = cash.position()
        _put(conn, "accounting", "balance", "SD", {"day": p["day"], "amount": p["amount"]})
        for r in cash.items():
            ref = f"KT-{r['id']:03d}"
            _put(conn, "accounting", "plan", ref, {k: r[k] for k in ("day", "kind", "label", "amount", "certain")})
            conn.execute("UPDATE ceo_cash_items SET source_ref=? WHERE id=?", (ref, r["id"]))


def history(t: Timeline) -> None:
    """Các lần đồng bộ sáng nay và hôm trước, có một lần kế toán mất kết nối rồi tự nối lại."""
    rows = [(-1, "16:45", "accounting", "failed", {}, "Phần mềm kế toán không trả lời sau 30 giây"), (-1, "17:00", "accounting", "ok", {"receipt": 5, "debt": 2}, None),
            (-1, "17:00", "crm", "ok", {"order": 6, "deal": 1}, None), (0, "08:00", "accounting", "ok", {"receipt": 1, "balance": 1}, None),
            (0, "08:00", "crm", "ok", {"deal": 2}, None)]
    with db.connect() as conn:
        for day, hm, source, status, counts, error in rows:
            at = t.at(day, hm)
            if at < clock.now():
                conn.execute("INSERT INTO source_runs(source, started_at, finished_at, status, counts, error, actor) VALUES (?,?,?,?,?,?,?)",
                             (source, at.isoformat(timespec="seconds"), at.isoformat(timespec="seconds"), status, json.dumps(counts), error, "tự động"))


# --- Phát sinh mới khi đang trình bày -----------------------------------------------------------------------------------------------------
def _workshop_report(today: date) -> str | None:
    """Báo cáo ngày của xưởng gửi tới hộp thư như thường lệ; đã gửi hôm nay rồi thì thôi."""
    rnd = random.Random(today.toordinal())
    a, b = rnd.randint(2850, 3050), rnd.randint(1750, 1900)
    body = (f"Sản lượng trong ngày:\nXưởng 1 - Đèn dân dụng: {a // 1000}.{a % 1000:03d} bộ, tỷ lệ lỗi 2,{rnd.randint(60, 95)}%\n"
            f"Xưởng 2 - Đèn công nghiệp: {b // 1000}.{b % 1000:03d} bộ, tỷ lệ lỗi 0,{rnd.randint(80, 98)}%\nVướng mắc: Không có.")
    subject = f"Báo cáo ngày {today:%d/%m}"
    res = ingest.save_batch([{"message_id": f"<demo-xuong-{today}@{co.DOMAIN}>", "sender_email": co.email("thang"), "sender_name": co.name("thang"),
                              "subject": subject, "body": body, "sent_at": clock.now().isoformat(), "report_date": today.isoformat(),
                              "category": "bao_cao_ngay", "summary": "Sản lượng và tỷ lệ lỗi hai xưởng.", "tags": ["san-luong"]}], "gmail", "kept")
    return subject if res["inserted"] else None


def activity() -> dict:
    """Vài đơn mới, một khoản khách trả, một cơ hội tiến lên và báo cáo xưởng. Chỉ đổi ở phần mềm ngoài: phải đồng bộ thì hệ thống mới thấy."""
    now = clock.now()
    today, rnd, told = now.date(), random.Random(), []
    with db.connect() as conn:
        conn.execute(_SCHEMA)
        names = _data(conn, "crm", "customer")
        n = conn.execute("SELECT COUNT(*) FROM sim_records WHERE source='crm' AND type='order' AND ref LIKE ?", (f"DH-{today:%y%m%d}-%",)).fetchone()[0]
        total = 0.0
        for i, region in enumerate(_REGION_CODE):
            who = rnd.choice([c["name"] for _, c in names if c["region"] == region and c["monthly_sales"]])
            amount = rnd.randint(35, 160) * TR
            total += amount
            _put(conn, "crm", "order", f"DH-{today:%y%m%d}-{_REGION_CODE[region]}{n + i + 1:02d}", {
                "day": today.isoformat(), "region": region, "customer": who, "amount": amount, "status": "won", "owner": co.name(_SELLER[region]),
                "items": ", ".join(rnd.sample(_ITEMS[:-1], 2))})
        told.append(f"3 đơn hàng mới, {customers.vnd(total)}")
        debts = [(ref, d) for ref, d in _data(conn, "accounting", "debt") if d["overdue"]]
        if debts:
            ref, d = next(((r, x) for r, x in debts if x["customer"] == "NPP Tây Đô" and x["overdue"] > 220 * TR), min(debts, key=lambda x: x[1]["overdue"]))
            paid = min(220 * TR, d["overdue"])
            left = d["overdue"] - paid
            late = (d["days"] or 0) + (today - date.fromisoformat(d["day"])).days
            _put(conn, "accounting", "debt", ref, d | {"overdue": left, "days": late if left else None, "day": today.isoformat()})
            k = conn.execute("SELECT COUNT(*) FROM sim_records WHERE type='receipt' AND ref LIKE ?", (f"PT-{today:%y%m%d}-%",)).fetchone()[0]
            _put(conn, "accounting", "receipt", f"PT-{today:%y%m%d}-{k + 1:02d}", {"day": today.isoformat(), "customer": d["customer"], "amount": paid})
            _, sheet = _data(conn, "accounting", "balance")[0]
            _put(conn, "accounting", "balance", "SD", {"day": today.isoformat(), "amount": sheet["amount"] + paid})
            told.append(f"{d['customer']} trả {customers.vnd(paid)} nợ quá hạn")
        step = {"quote": "negotiate", "new": "quote", "contract": "won"}
        ref, deal = next(((r, x) for r, x in _data(conn, "crm", "deal") if x["stage"] in step), (None, None))
        if deal:
            _put(conn, "crm", "deal", ref, deal | {"stage": step[deal["stage"]]})
            told.append(f"cơ hội “{deal['name']}” sang bước tiếp theo")
    if is_work_day(today) and _workshop_report(today):
        told.append("xưởng gửi báo cáo ngày")
    return {"added": told}
