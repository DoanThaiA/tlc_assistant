"""Bảng dữ liệu và tiện ích chung của gói ceo."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from .. import clock, db
from ..db import nfc

SCHEMA = """
CREATE TABLE IF NOT EXISTS ceo_customers (
    id             INTEGER PRIMARY KEY,
    name           TEXT NOT NULL,
    name_norm      TEXT NOT NULL UNIQUE,
    kind           TEXT NOT NULL DEFAULT 'npp',   -- xem customers.KINDS
    region         TEXT,
    owner          TEXT,                          -- người phụ trách
    contact        TEXT,                          -- người liên hệ bên khách
    aliases        TEXT NOT NULL DEFAULT '[]',    -- JSON [tên viết trong email / Zalo], phân biệt hoa thường
    monthly_sales  REAL,                          -- doanh số (hoặc giá trị mua) bình quân tháng, đồng
    debt_overdue   REAL,                          -- nợ quá hạn, đồng
    debt_days      INTEGER,                       -- số ngày quá hạn lâu nhất
    credit_limit   REAL,                          -- hạn mức công nợ, đồng
    finance_day    TEXT,                          -- số liệu tiền ở trên lấy ngày nào
    note           TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ceo_meetings (
    id             INTEGER PRIMARY KEY,
    title          TEXT NOT NULL,
    start_at       TEXT NOT NULL,                 -- ISO 8601
    end_at         TEXT NOT NULL,
    place          TEXT,
    attendees      TEXT NOT NULL DEFAULT '[]',    -- JSON [tên]
    customer_id    INTEGER REFERENCES ceo_customers(id) ON DELETE SET NULL,
    goal           TEXT,                          -- cần chốt được gì
    note           TEXT,                          -- biên bản
    status         TEXT NOT NULL DEFAULT 'planned',  -- planned | done | cancelled
    remind_minutes INTEGER NOT NULL DEFAULT 30,   -- nhắc CEO trước giờ họp (0 = không nhắc)
    reminded_at    TEXT,
    created_by     TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ceo_meetings_start ON ceo_meetings(status, start_at);

-- Tài liệu đính kèm cuộc họp: giữ file gốc để mở lại, chữ đọc được để tìm và để trợ lý đọc (files.py)
CREATE TABLE IF NOT EXISTS ceo_meeting_files (
    id             INTEGER PRIMARY KEY,
    meeting_id     INTEGER NOT NULL REFERENCES ceo_meetings(id) ON DELETE CASCADE,
    name           TEXT NOT NULL,
    mime_type      TEXT,
    size           INTEGER NOT NULL,
    data           BLOB NOT NULL,
    status         TEXT NOT NULL,                 -- xem attachments.STATUS_LABEL
    text           TEXT,
    note           TEXT,                          -- vì sao chưa đọc được
    tries          INTEGER NOT NULL DEFAULT 0,    -- OCR
    next_try_at    TEXT,
    created_by     TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    UNIQUE(meeting_id, name)
);

CREATE TABLE IF NOT EXISTS ceo_journal (
    id               INTEGER PRIMARY KEY,
    kind             TEXT NOT NULL,               -- decision | note | remember
    title            TEXT NOT NULL,
    detail           TEXT,                        -- lý do, bối cảnh
    expected         TEXT,                        -- quyết định: kỳ vọng kết quả gì
    decided_at       TEXT NOT NULL,               -- ngày YYYY-MM-DD
    review_at        TEXT,                        -- ngày nhìn lại
    rating           TEXT,                        -- good | mixed | bad (NULL = chưa nhìn lại)
    outcome          TEXT,                        -- kết quả thật
    customer_id      INTEGER REFERENCES ceo_customers(id) ON DELETE SET NULL,
    source_task_id   INTEGER REFERENCES work_tasks(id) ON DELETE SET NULL,
    source_report_id INTEGER REFERENCES reports(id) ON DELETE SET NULL,
    actor            TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ceo_journal_kind ON ceo_journal(kind, decided_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_ceo_journal_task ON ceo_journal(source_task_id) WHERE source_task_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS ceo_cash_items (
    id               INTEGER PRIMARY KEY,
    day              TEXT NOT NULL,               -- ngày dự kiến YYYY-MM-DD
    kind             TEXT NOT NULL,               -- in | out
    label            TEXT NOT NULL,
    amount           REAL NOT NULL,               -- đồng, luôn dương
    certain          INTEGER NOT NULL DEFAULT 1,  -- 0 = chưa chắc (khách mới hứa miệng...)
    status           TEXT NOT NULL DEFAULT 'planned',  -- planned | done
    customer_id      INTEGER REFERENCES ceo_customers(id) ON DELETE SET NULL,
    source_report_id INTEGER REFERENCES reports(id) ON DELETE SET NULL,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    UNIQUE(day, kind, label)
);
"""


def text(value: Any, name: str, limit: int, required: bool = False) -> str | None:
    s = nfc(str(value)).strip() if value is not None else ""
    if not s:
        if required:
            raise ValueError(f"Thiếu {name}")
        return None
    if len(s) > limit:
        raise ValueError(f"{name} dài quá {limit} ký tự")
    return s


def money(value: Any, name: str) -> float | None:
    if value is None or value == "":
        return None
    v = float(value)
    if v != v or not 0 <= v <= 1e14:
        raise ValueError(f"{name} phải là số tiền từ 0 trở lên")
    return v


def choice(value: Any, name: str, allowed: Any) -> str:
    if value not in allowed:
        raise ValueError(f"{name} phải là một trong: {', '.join(allowed)}")
    return value


def in_days(n: int) -> str:
    return (clock.now().date() + timedelta(days=n)).isoformat()


def days_from_today(day: str | None) -> int | None:
    """Số ngày từ hôm nay tới ngày đó (âm = đã qua)."""
    return (date.fromisoformat(day[:10]) - clock.now().date()).days if day else None


def fetch(conn: sqlite3.Connection, table: str, row_id: int, what: str) -> sqlite3.Row:
    r = conn.execute(f"SELECT * FROM {table} WHERE id=?", (row_id,)).fetchone()
    if r is None:
        raise ValueError(f"Không có {what} #{row_id}")
    return r


def write(conn: sqlite3.Connection, table: str, values: dict[str, Any], row_id: int | None) -> int:
    """Thêm (row_id=None) hoặc sửa một dòng; tự ghi created_at / updated_at. Tên cột do mã nguồn đặt, không từ người dùng."""
    now = db._now()
    values = values | {"updated_at": now}
    if row_id is None:
        values["created_at"] = now
        cols = ", ".join(values)
        return conn.execute(f"INSERT INTO {table}({cols}) VALUES ({', '.join('?' * len(values))})",
                            list(values.values())).lastrowid  # type: ignore[return-value]
    conn.execute(f"UPDATE {table} SET {', '.join(c + '=?' for c in values)} WHERE id=?", [*values.values(), row_id])
    return row_id


def delete(table: str, row_id: int) -> bool:
    with db.connect() as conn:
        return conn.execute(f"DELETE FROM {table} WHERE id=?", (row_id,)).rowcount > 0
