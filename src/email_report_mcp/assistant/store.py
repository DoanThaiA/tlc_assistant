"""Lưu hội thoại với Trợ lý AI.

Hai lớp tách nhau:
- chat_messages: lịch sử gửi cho LLM, nguyên khối (kể cả khối suy nghĩ) và CHỈ GHI NỐI — API từ chối lịch sử bị sửa.
- chat_items: những gì hiện trên màn hình (chữ, bước tra cứu, thẻ kết quả, thẻ chờ duyệt), được phép cập nhật.
"""

from __future__ import annotations

import json
from typing import Any

from .. import db
from ..db import connect, nfc

SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_threads (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER,                         -- NULL = quản trị dùng API key / máy cá nhân
    title       TEXT NOT NULL,
    provider    TEXT NOT NULL,                   -- anthropic | offline: cố định theo hội thoại
    model       TEXT NOT NULL,
    system      TEXT NOT NULL,                   -- chỉ dẫn hệ thống cố định từ lúc tạo (lịch sử không được đổi)
    pinned      INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_threads_user ON chat_threads(user_id, updated_at);

CREATE TABLE IF NOT EXISTS chat_messages (
    id          INTEGER PRIMARY KEY,
    thread_id   INTEGER NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
    role        TEXT NOT NULL,                   -- user | assistant
    content     TEXT NOT NULL,                   -- JSON khối nội dung nguyên bản
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_messages_thread ON chat_messages(thread_id, id);

CREATE TABLE IF NOT EXISTS chat_items (
    id          INTEGER PRIMARY KEY,
    thread_id   INTEGER NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,                   -- user | text | step | card | action | error
    data        TEXT NOT NULL,                   -- JSON
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_items_thread ON chat_items(thread_id, id);

CREATE TABLE IF NOT EXISTS chat_pending (
    thread_id   INTEGER PRIMARY KEY REFERENCES chat_threads(id) ON DELETE CASCADE,
    results     TEXT NOT NULL                    -- JSON {tool_use_id: tool_result | {"item": id chat_items}}
);
"""


def create_thread(user_id: int | None, title: str, provider: str, model: str, system: str) -> dict:
    now = db._now()
    with connect() as conn:
        tid = conn.execute("INSERT INTO chat_threads(user_id, title, provider, model, system, created_at, updated_at) "
                           "VALUES (?,?,?,?,?,?,?)", (user_id, title, provider, model, system, now, now)).lastrowid
    return thread(tid, user_id)  # type: ignore[arg-type, return-value]


def _public(row: Any) -> dict:
    d = dict(row)
    d.pop("system", None)
    d["pinned"] = bool(d["pinned"])
    return d


def thread(thread_id: int, user_id: int | None) -> dict | None:
    """Hội thoại của đúng người đó (người khác không mở được)."""
    with connect() as conn:
        r = conn.execute("SELECT * FROM chat_threads WHERE id=? AND user_id IS ?", (thread_id, user_id)).fetchone()
    return _public(r) if r else None


def system_prompt(thread_id: int) -> str:
    with connect() as conn:
        return conn.execute("SELECT system FROM chat_threads WHERE id=?", (thread_id,)).fetchone()[0]


def list_threads(user_id: int | None, q: str | None = None, limit: int = 60) -> list[dict]:
    where, params = ["user_id IS ?"], [user_id]
    if q:
        where.append("norm(title) LIKE ?")
        params.append(f"%{db.norm(q)}%")  # type: ignore[arg-type]
    with connect() as conn:
        rows = conn.execute(f"SELECT * FROM chat_threads WHERE {' AND '.join(where)} "
                            "ORDER BY pinned DESC, updated_at DESC, id DESC LIMIT ?", [*params, limit]).fetchall()
    return [_public(r) for r in rows]


def update_thread(thread_id: int, user_id: int | None, data: dict) -> dict | None:
    with connect() as conn:
        if data.get("title") is not None:
            title = nfc(str(data["title"])).strip()[:120]
            if not title:
                raise ValueError("Tên hội thoại không được để trống")
            conn.execute("UPDATE chat_threads SET title=? WHERE id=? AND user_id IS ?", (title, thread_id, user_id))
        if data.get("pinned") is not None:
            conn.execute("UPDATE chat_threads SET pinned=? WHERE id=? AND user_id IS ?",
                         (int(bool(data["pinned"])), thread_id, user_id))
    return thread(thread_id, user_id)


def delete_thread(thread_id: int, user_id: int | None) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM chat_threads WHERE id=? AND user_id IS ?", (thread_id, user_id)).rowcount > 0


# --- Lịch sử cho LLM --------------------------------------------------------------------------------------------------
def add_message(thread_id: int, role: str, content: list[dict]) -> None:
    now = db._now()
    with connect() as conn:
        conn.execute("INSERT INTO chat_messages(thread_id, role, content, created_at) VALUES (?,?,?,?)",
                     (thread_id, role, json.dumps(content, ensure_ascii=False), now))
        conn.execute("UPDATE chat_threads SET updated_at=? WHERE id=?", (now, thread_id))


def messages(thread_id: int) -> list[dict]:
    with connect() as conn:
        return [{"role": r["role"], "content": json.loads(r["content"])} for r in conn.execute(
            "SELECT role, content FROM chat_messages WHERE thread_id=? ORDER BY id", (thread_id,))]


# --- Phần hiển thị ----------------------------------------------------------------------------------------------------
def add_item(thread_id: int, kind: str, data: dict) -> dict:
    now = db._now()
    with connect() as conn:
        iid = conn.execute("INSERT INTO chat_items(thread_id, kind, data, created_at) VALUES (?,?,?,?)",
                           (thread_id, kind, json.dumps(data, ensure_ascii=False), now)).lastrowid
    return {"id": iid, "kind": kind, "at": now, **data}


def update_item(item_id: int, **changes: Any) -> dict:
    with connect() as conn:
        r = conn.execute("SELECT * FROM chat_items WHERE id=?", (item_id,)).fetchone()
        data = json.loads(r["data"]) | changes
        conn.execute("UPDATE chat_items SET data=? WHERE id=?", (json.dumps(data, ensure_ascii=False), item_id))
    return {"id": item_id, "kind": r["kind"], "at": r["created_at"], **data}


def items(thread_id: int) -> list[dict]:
    with connect() as conn:
        return [{"id": r["id"], "kind": r["kind"], "at": r["created_at"], **json.loads(r["data"])} for r in conn.execute(
            "SELECT * FROM chat_items WHERE thread_id=? ORDER BY id", (thread_id,))]


def item(item_id: int, thread_id: int) -> dict | None:
    return next((x for x in items(thread_id) if x["id"] == item_id), None)


# --- Lượt đang chờ người dùng duyệt ------------------------------------------------------------------------------------
def pending(thread_id: int) -> dict[str, dict] | None:
    with connect() as conn:
        r = conn.execute("SELECT results FROM chat_pending WHERE thread_id=?", (thread_id,)).fetchone()
    return json.loads(r[0]) if r else None


def save_pending(thread_id: int, results: dict[str, dict] | None) -> None:
    with connect() as conn:
        if results is None:
            conn.execute("DELETE FROM chat_pending WHERE thread_id=?", (thread_id,))
        else:
            conn.execute("INSERT INTO chat_pending(thread_id, results) VALUES (?,?) ON CONFLICT(thread_id) DO UPDATE "
                         "SET results=excluded.results", (thread_id, json.dumps(results, ensure_ascii=False)))
