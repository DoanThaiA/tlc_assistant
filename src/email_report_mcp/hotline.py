"""Sổ ghi nhận CA HOTLINE (lỗi / phản hồi sản phẩm báo trong nhóm Zalo "Hotline - Xử lý phản hồi tức thời").

Luồng:  tin Zalo nhóm Hotline đã lưu --(Claude quét tin: save_hotline_cases / update_hotline_case)--> bảng hotline_cases
        Apps Script (apps-script/Hotline.gs, chạy bằng tài khoản có quyền sửa file) --GET /hotline/sync--> lấy các ca
        mới / đã đổi -> thêm / cập nhật dòng trong Google Sheet "Tổng hợp xử lý vấn đề phát sinh-hotline"
        --POST /hotline/sync--> báo đã ghi (kèm STT dòng trong Sheet).

Mỗi lần sửa một ca, rev tăng 1; ca có rev > synced_rev là ca cần ghi lại vào Sheet. Ngày phản hồi lấy từ giờ gửi của
tin phản hồi đầu tiên (response_zalo_id), máy chủ tự tính số ngày phản hồi.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from . import db
from .config import settings
from .db import connect, nfc, norm

SCHEMA = """
CREATE TABLE IF NOT EXISTS hotline_cases (
    id                 INTEGER PRIMARY KEY,
    conversation_id    INTEGER REFERENCES zalo_conversations(id) ON DELETE SET NULL,
    source_zalo_id     INTEGER UNIQUE REFERENCES zalo_messages(id) ON DELETE SET NULL,  -- tin báo lỗi
    received_at        TEXT NOT NULL,       -- ISO, giờ nhận phản ánh
    reporter           TEXT,                -- người báo (tên trên Zalo)
    product            TEXT NOT NULL,       -- mã / tên sản phẩm
    issue              TEXT NOT NULL,       -- nội dung vấn đề
    department         TEXT,                -- bộ phận phụ trách
    cause              TEXT,                -- nguyên nhân
    note               TEXT,                -- ghi chú: hướng xử lý, đổi trả, thu hồi...
    response_zalo_id   INTEGER REFERENCES zalo_messages(id) ON DELETE SET NULL,  -- tin phản hồi đầu tiên
    responder          TEXT,
    first_response_at  TEXT,
    status             TEXT NOT NULL DEFAULT 'open',   -- open | closed
    rev                INTEGER NOT NULL DEFAULT 1,
    synced_rev         INTEGER NOT NULL DEFAULT 0,
    sheet_stt          INTEGER,             -- STT của dòng trong Sheet (Apps Script báo về)
    synced_at          TEXT,
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_hotline_sync ON hotline_cases(synced_rev, rev);
CREATE INDEX IF NOT EXISTS idx_hotline_received ON hotline_cases(received_at);
"""

DEFAULT_CONFIG: dict[str, Any] = {
    # Hội thoại Zalo là nhóm Hotline: tên chứa một trong các cụm này (so không dấu)
    "conversations": ["hotline"],
}

# Cột của Sheet theo đúng thứ tự file hiện tại (Apps Script khớp theo TÊN cột nên đổi thứ tự cột vẫn đúng)
SHEET_COLUMNS = ["STT", "Ngày nhận", "Người báo", "Mã SP", "Nội dung vấn đề", "Bộ phận phụ trách", "Nguyên nhân",
                 "Tình trạng phản hồi", "Ghi chú", "Ngày phản hồi", "Số ngày phản hồi"]

RULES = (
    "CA HOTLINE: trong nhóm Hotline (hotline.conversations), mỗi PHẢN ÁNH LỖI / SỰ CỐ SẢN PHẨM mới (thiếu phụ kiện, "
    "đóng nhầm hàng, hỏng, cháy nổ, lỗi in / tem, vỡ, khách khiếu nại chất lượng...) là MỘT ca -> save_hotline_cases "
    "(source_zalo_id = id tin báo lỗi đầu tiên, reporter = người báo, product = mã / tên sản phẩm ngắn gọn như trong "
    "tin, issue = nội dung vấn đề 1 câu, nêu NPP / đại lý nếu có). Nhiều tin liên tiếp cùng một ca (ảnh, bổ sung) -> "
    "chỉ một ca. Đối chiếu hotline.open_cases trước: cùng người báo + cùng sản phẩm/vấn đề trong vài ngày = ca cũ, "
    "không tạo mới.\n"
    "Diễn biến ca đang mở -> update_hotline_case: nhà máy / QA / kỹ thuật trả lời lần đầu (nhận thông tin, xin ảnh / "
    "QR, chỉ đạo xử lý) -> response_zalo_id = id tin đó (máy chủ tự lấy ngày phản hồi); nêu được nguyên nhân -> cause; "
    "hướng xử lý (thu hồi về QAC, gửi bù, đổi trả, kiểm tra hiện trường, đã xử lý xong) -> note (viết gọn, ghi nối "
    "tiếp ý cũ, có ngày); bộ phận phụ trách rõ ràng (Kỹ thuật, Chất lượng, Đóng gói, Kho vận, NCC, Sản xuất, Bảo hành) "
    "-> department; báo đã xử lý xong cho khách -> closed=true. Không chắc thì để trống, không đoán. Tin trò chuyện, "
    "hỏi thông tin chung không phải ca."
)


def config() -> dict:
    cfg = db.get_setting("hotline_config") or {}
    return DEFAULT_CONFIG | (cfg if isinstance(cfg, dict) else {})


def _now() -> str:
    return datetime.now(settings.timezone).isoformat(timespec="seconds")


def _is_hotline(name: str | None) -> bool:
    n = norm(name)
    return bool(n) and any(norm(p) in n for p in config()["conversations"])


def _clean(v: Any) -> str | None:
    s = nfc(v).strip() if v is not None else ""
    return s or None


def _local_date(iso: str | None) -> date | None:
    if not iso:
        return None
    dt = datetime.fromisoformat(iso)
    if dt.tzinfo is not None:
        dt = dt.astimezone(settings.timezone)
    return dt.date()


def _msg(conn: Any, mid: int | None) -> Any:
    if not mid:
        return None
    return conn.execute(
        "SELECT m.id, m.sender, m.sent_at, m.conversation_id, c.name AS conversation FROM zalo_messages m "
        "LEFT JOIN zalo_conversations c ON c.id = m.conversation_id WHERE m.id=?", (int(mid),)).fetchone()


def _out(r: Any) -> dict:
    d = dict(r)
    rd, fd = _local_date(d["received_at"]), _local_date(d["first_response_at"])
    d["code"] = f"HL-{d['id']}"
    d["responded"] = bool(d["first_response_at"])
    d["response_days"] = (fd - rd).days if rd and fd else None
    d["pending_sync"] = d["rev"] > d["synced_rev"]
    return d


_SELECT = ("SELECT h.*, c.name AS conversation FROM hotline_cases h "
           "LEFT JOIN zalo_conversations c ON c.id = h.conversation_id")


def get_case(case_id: int) -> dict | None:
    with connect() as conn:
        r = conn.execute(_SELECT + " WHERE h.id=?", (int(case_id),)).fetchone()
    return _out(r) if r else None


def save_cases(items: list[dict]) -> dict:
    now = _now()
    created, duplicates, possible, errors = [], [], [], []
    with connect() as conn:
        for i, it in enumerate(items):
            try:
                product, issue = _clean(it.get("product")), _clean(it.get("issue"))
                if not product or not issue:
                    raise ValueError("cần product và issue")
                src = _msg(conn, it.get("source_zalo_id"))
                if it.get("source_zalo_id") and src is None:
                    raise ValueError(f"không có tin Zalo id={it.get('source_zalo_id')}")
                if src is not None:
                    old = conn.execute("SELECT id FROM hotline_cases WHERE source_zalo_id=?", (src["id"],)).fetchone()
                    if old:
                        duplicates.append({"index": i, "case_id": old["id"], "code": f"HL-{old['id']}"})
                        continue
                received = db.parse_moment(it.get("received_at"), "received_at") if it.get("received_at") else None
                received = received or (src["sent_at"] if src is not None else None)
                if not received:
                    raise ValueError("cần source_zalo_id hoặc received_at")
                reporter = _clean(it.get("reporter")) or (src["sender"] if src is not None else None)
                conv_id = src["conversation_id"] if src is not None else None
                # Cùng người báo + cùng sản phẩm trong 3 ngày: có thể là ca cũ
                rd = _local_date(received)
                for o in conn.execute(_SELECT + " WHERE h.status='open'").fetchall():
                    od = _local_date(o["received_at"])
                    if (od and rd and abs((rd - od).days) <= 3 and norm(o["reporter"]) == norm(reporter)
                            and norm(o["product"]) == norm(product)):
                        possible.append({"index": i, "case_id": o["id"], "code": f"HL-{o['id']}",
                                         "product": o["product"], "issue": o["issue"]})
                cur = conn.execute(
                    """INSERT INTO hotline_cases(conversation_id, source_zalo_id, received_at, reporter, product, issue,
                       department, cause, note, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (conv_id, src["id"] if src is not None else None, received, reporter, product, issue,
                     _clean(it.get("department")), _clean(it.get("cause")), _clean(it.get("note")), now, now))
                cid = cur.lastrowid
                item = {"index": i, "case_id": cid, "code": f"HL-{cid}", "product": product}
                if it.get("response_zalo_id"):
                    try:
                        _set_response(conn, cid, it["response_zalo_id"])
                    except ValueError as e:
                        item["warning"] = f"chưa ghi phản hồi: {e}"
                created.append(item)
            except ValueError as e:
                errors.append({"index": i, "error": str(e)})
    return {"created": created, "duplicates": duplicates, "possible_duplicates": possible, "errors": errors}


def _set_response(conn: Any, case_id: int, mid: int) -> None:
    m = _msg(conn, mid)
    if m is None:
        raise ValueError(f"không có tin Zalo id={mid}")
    row = conn.execute("SELECT first_response_at, received_at FROM hotline_cases WHERE id=?", (case_id,)).fetchone()
    if m["sent_at"] < row["received_at"]:
        raise ValueError("tin phản hồi gửi trước khi nhận phản ánh")
    if row["first_response_at"] and row["first_response_at"] <= m["sent_at"]:
        return  # đã có phản hồi sớm hơn
    conn.execute("UPDATE hotline_cases SET response_zalo_id=?, responder=?, first_response_at=? WHERE id=?",
                 (m["id"], m["sender"], m["sent_at"], case_id))


_FIELDS = ("reporter", "product", "issue", "department", "cause", "note")


def update_case(case_id: int, data: dict) -> dict:
    with connect() as conn:
        row = conn.execute("SELECT * FROM hotline_cases WHERE id=?", (int(case_id),)).fetchone()
        if row is None:
            raise ValueError(f"Không có ca HL-{case_id}")
        before = dict(row)
        sets: dict[str, Any] = {}
        for f in _FIELDS:
            if f in data and data[f] is not None:
                v = _clean(data[f])
                if f in ("product", "issue") and not v:
                    raise ValueError(f"{f} không được để trống")
                sets[f] = v
        if data.get("received_at"):
            sets["received_at"] = db.parse_moment(data["received_at"], "received_at")
        if data.get("closed") is not None:
            sets["status"] = "closed" if data["closed"] else "open"
        if sets:
            conn.execute(f"UPDATE hotline_cases SET {', '.join(f'{k}=?' for k in sets)} WHERE id=?",
                         (*sets.values(), case_id))
        if data.get("response_zalo_id"):
            _set_response(conn, case_id, data["response_zalo_id"])
        after = dict(conn.execute("SELECT * FROM hotline_cases WHERE id=?", (case_id,)).fetchone())
        keys = (*_FIELDS, "received_at", "status", "first_response_at")
        changed = [k for k in keys if before[k] != after[k]]
        if changed:
            conn.execute("UPDATE hotline_cases SET rev = rev + 1, updated_at=? WHERE id=?", (_now(), case_id))
    return get_case(case_id) | {"changed": changed}  # type: ignore[operator]


def list_cases(status: str = "all", q: str | None = None, since: str | None = None, until: str | None = None,
               reporter: str | None = None, limit: int = 50) -> dict:
    where, args = [], []
    if status in ("open", "closed"):
        where.append("h.status=?")
        args.append(status)
    elif status == "unresponded":
        where.append("h.first_response_at IS NULL")
    elif status == "unsynced":
        where.append("h.rev > h.synced_rev")
    if since:
        where.append("h.received_at >= ?")
        args.append(db.parse_moment(since))
    if until:
        where.append("h.received_at < ?")
        args.append(db.parse_moment(until, "until"))
    with connect() as conn:
        rows = conn.execute(_SELECT + (" WHERE " + " AND ".join(where) if where else "")
                            + " ORDER BY h.received_at DESC", args).fetchall()
    items = [_out(r) for r in rows]
    if q:
        toks = norm(q).split()
        items = [x for x in items
                 if all(t in norm(" ".join(str(x[k] or "") for k in (*_FIELDS, "conversation"))) for t in toks)]
    if reporter:
        items = [x for x in items if norm(reporter) in norm(x["reporter"])]
    return {"total": len(items), "items": items[:max(1, min(int(limit), 500))]}


def scan_context(messages: list[dict] | None = None) -> dict:
    """Phần đưa kèm khi quét tin: nhóm nào là Hotline, quy tắc ghi ca, các ca đang mở gần đây."""
    with connect() as conn:
        convs = [r["name"] for r in conn.execute("SELECT name FROM zalo_conversations") if _is_hotline(r["name"])]
        rows = conn.execute(_SELECT + " WHERE h.status='open' ORDER BY h.received_at DESC LIMIT 40").fetchall()
    ctx = {"conversations": convs, "rules": RULES,
           "open_cases": [{"case_id": r["id"], "code": f"HL-{r['id']}", "received_at": r["received_at"],
                           "reporter": r["reporter"], "product": r["product"], "issue": r["issue"],
                           "responded": bool(r["first_response_at"]), "cause": r["cause"], "note": r["note"]}
                          for r in rows]}
    if messages is not None:
        ctx["messages_in_batch"] = sum(1 for m in messages if _is_hotline(m.get("conversation")))
    return ctx


# ---------------------------------------------------------------------------
# Đồng bộ với Google Sheet (Apps Script)
# ---------------------------------------------------------------------------
def sheet_values(c: dict) -> dict:
    """Giá trị từng cột Sheet (trừ STT do Apps Script cấp). Ngày dạng YYYY-MM-DD, Apps Script đổi thành ngày."""
    rd, fd = _local_date(c["received_at"]), _local_date(c["first_response_at"])
    return {
        "Ngày nhận": rd.isoformat() if rd else "",
        "Người báo": c["reporter"] or "",
        "Mã SP": c["product"] or "",
        "Nội dung vấn đề": c["issue"] or "",
        "Bộ phận phụ trách": c["department"] or "",
        "Nguyên nhân": c["cause"] or "",
        "Tình trạng phản hồi": "Đã phản hồi" if fd else "Chưa phản hồi",
        "Ghi chú": c["note"] or "",
        "Ngày phản hồi": fd.isoformat() if fd else "",
        "Số ngày phản hồi": (fd - rd).days if rd and fd else "",
    }


def pending_sync(limit: int = 50) -> dict:
    limit = max(1, min(int(limit or 50), 200))
    with connect() as conn:
        rows = conn.execute(_SELECT + " WHERE h.rev > h.synced_rev ORDER BY h.received_at, h.id LIMIT ?",
                            (limit,)).fetchall()
        remaining = conn.execute("SELECT COUNT(*) FROM hotline_cases WHERE rev > synced_rev").fetchone()[0]
    items = [{"id": r["id"], "code": f"HL-{r['id']}", "rev": r["rev"], "stt": r["sheet_stt"],
              "values": sheet_values(dict(r))} for r in rows]
    return {"columns": SHEET_COLUMNS, "items": items, "remaining": remaining}


def ack_sync(done: list[dict]) -> dict:
    now, acked, stale = _now(), [], []
    with connect() as conn:
        for d in done:
            cid, rev = int(d["id"]), int(d["rev"])
            stt = d.get("stt")
            cur = conn.execute(
                "UPDATE hotline_cases SET synced_rev=MAX(synced_rev, ?), sheet_stt=COALESCE(?, sheet_stt), "
                "synced_at=? WHERE id=? AND rev >= ?",
                (rev, int(stt) if stt not in (None, "") else None, now, cid, rev))
            (acked if cur.rowcount else stale).append(cid)
        remaining = conn.execute("SELECT COUNT(*) FROM hotline_cases WHERE rev > synced_rev").fetchone()[0]
    return {"acked": acked, "unknown": stale, "remaining": remaining}
