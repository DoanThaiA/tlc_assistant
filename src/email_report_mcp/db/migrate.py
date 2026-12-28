"""Khởi tạo và nâng cấp CSDL cũ (thêm cột, bỏ bảng cũ)."""

from __future__ import annotations

import sqlite3

from .core import connect
from .rows import _index_fts
from .schema import _DROPPED_TABLES, _NEW_REPORT_COLUMNS, SCHEMA


def _add_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
    for col, ddl in columns.items():
        if col not in have:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def init_db() -> None:
    with connect() as conn:
        for t in _DROPPED_TABLES:
            conn.execute(f"DROP TABLE IF EXISTS {t}")
        conv_cols = {r["name"] for r in conn.execute("PRAGMA table_info(zalo_conversations)")}
        if "auto_reply" in conv_cols:
            conn.execute("ALTER TABLE zalo_conversations DROP COLUMN auto_reply")
        conn.executescript(SCHEMA)
        conv_cols = {r["name"] for r in conn.execute("PRAGMA table_info(zalo_conversations)")}
        # notify = trợ lý được CHỦ ĐỘNG gửi tin vào hội thoại (nhắc việc, nhắn hộ theo lệnh CEO). Mặc định bật cho
        # mọi hội thoại đang theo dõi; tắt riêng từng hội thoại trên trang quản trị.
        for col, ddl in (("reply", "INTEGER NOT NULL DEFAULT 0"), ("allowed_askers", "TEXT"),
                         ("notify", "INTEGER NOT NULL DEFAULT 1")):
            if col not in conv_cols:
                conn.execute(f"ALTER TABLE zalo_conversations ADD COLUMN {col} {ddl}")
        _add_columns(conn, "zalo_outbox", {"ignore_quiet": "INTEGER NOT NULL DEFAULT 0"})  # 1 = gửi cả giờ yên lặng
        _add_columns(conn, "work_tasks", {"remind_explicit": "TEXT"})  # JSON [ISO] mốc nhắc CEO chỉ định
        emp_cols = {r["name"] for r in conn.execute("PRAGMA table_info(employees)")}
        if "zalo_name" not in emp_cols:  # tên hiển thị trên Zalo, để hiểu "anh Dũng" là ai và @ đúng người
            conn.execute("ALTER TABLE employees ADD COLUMN zalo_name TEXT")
        _add_columns(conn, "reports", _NEW_REPORT_COLUMNS)
        conn.executescript(
            """CREATE INDEX IF NOT EXISTS idx_reports_status ON reports(status, report_date);
               CREATE INDEX IF NOT EXISTS idx_reports_category ON reports(category);
               CREATE INDEX IF NOT EXISTS idx_reports_thread ON reports(thread_id);"""
        )
        _fix_quoted_senders(conn)
        from ..hotline import SCHEMA as HOTLINE_SCHEMA  # sổ ca Hotline (hotline.py)

        conn.executescript(HOTLINE_SCHEMA)
        from ..metrics import SCHEMA as METRICS_SCHEMA  # số liệu kinh doanh (metrics.py)

        conn.executescript(METRICS_SCHEMA)
        from ..assistant.store import SCHEMA as CHAT_SCHEMA  # hội thoại với Trợ lý AI (assistant/store.py)

        conn.executescript(CHAT_SCHEMA)
        from ..ceo.common import SCHEMA as CEO_SCHEMA  # lịch họp, sổ CEO, khách hàng, dòng tiền (ceo/)

        conn.executescript(CEO_SCHEMA)
        _add_columns(conn, "ceo_cash_items", {"source_ref": "TEXT"})     # mã bản ghi bên phần mềm kế toán
        _add_columns(conn, "business_metrics", {"source": "TEXT"})       # crm | accounting | email; trống = nhập qua trợ lý
        from ..sources.sync import SCHEMA as SOURCES_SCHEMA  # CRM, kế toán, số đọc từ báo cáo (sources/)

        conn.executescript(SOURCES_SCHEMA)


def _fix_quoted_senders(conn: sqlite3.Connection) -> None:
    """Sửa dữ liệu cũ: sender_email lưu kèm dấu nháy ('"a@b.vn"') -> 'a@b.vn'; tên người gửi = chính địa chỉ
    email (kèm nháy) -> bỏ trống để dùng tên nhân viên."""
    rows = conn.execute(
        """SELECT id, sender_email, sender_name FROM reports
           WHERE sender_email LIKE '%"%' OR sender_email LIKE '%''%' OR sender_email LIKE '%<%'
              OR sender_email LIKE '%>%'"""
    ).fetchall()
    for r in rows:
        email = (r["sender_email"] or "").strip("\"'<> ").lower()
        if not email or "@" not in email:
            continue
        name = r["sender_name"]
        if name and name.strip("\"' ").lower() == email:
            name = None
        conn.execute("UPDATE reports SET sender_email=?, sender_name=? WHERE id=?", (email, name, r["id"]))
        _index_fts(conn, r["id"])
