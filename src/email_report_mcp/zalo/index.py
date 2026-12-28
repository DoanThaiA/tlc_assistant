"""Chỉ mục toàn văn của tin Zalo."""

from __future__ import annotations

import sqlite3

from ..db import norm


def _index(conn: sqlite3.Connection, mid: int) -> None:
    conn.execute("DELETE FROM zalo_messages_fts WHERE rowid=?", (mid,))
    m = conn.execute("SELECT m.*, c.name AS conversation FROM zalo_messages m "
                     "JOIN zalo_conversations c ON c.id=m.conversation_id WHERE m.id=?", (mid,)).fetchone()
    if m:
        imgs = [x for i in conn.execute("SELECT description, text FROM zalo_images WHERE message_id=? ORDER BY id",
                                        (mid,)) for x in (i["description"], i["text"])]
        conn.execute(
            "INSERT INTO zalo_messages_fts(rowid, body, meta, sender) VALUES (?,?,?,?)",
            (mid, norm(" ".join(filter(None, [m["summary"], m["text"], *imgs]))),
             norm(" ".join(filter(None, [m["conversation"], (m["tags"] or "").replace(",", " "),
                                         (m["category"] or "").replace("_", " ")]))),
             norm(m["sender"])))
