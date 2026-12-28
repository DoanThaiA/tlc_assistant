"""Khớp tên người với nhân viên; CEO và những người được ra lệnh."""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from .. import db, zalo
from ..db import connect, nfc
from .policy import policy


_SPLIT_PEOPLE = re.compile(r"\s*(?:,|;|&|\+|/|\bvà\b|\bva\b)\s*", re.I)

_HONORIFICS = {"anh", "chi", "em", "ban", "co", "chu", "ong", "ba", "sep", "a", "c", "e", "mr", "ms", "bac", "di"}


def _name_words(text: str | None) -> list[str]:
    return zalo._squash(text).replace("@", " ").split()


def resolve_people(text: str | None) -> list[dict]:
    """'anh Dũng và chị Hướng' -> [{input, name, zalo_name, employee_id, ambiguous}] (khớp danh sách nhân viên)."""
    raw = [x.strip(" @\t") for x in _SPLIT_PEOPLE.split(nfc(text or "")) if x.strip(" @\t")]
    if not raw:
        return []
    emps = db.list_employees()
    out: list[dict] = []
    for item in raw[:20]:
        words = [w for w in re.findall(r"\w+", item)]
        folded = _name_words(item)
        while len(folded) > 1 and folded[0] in _HONORIFICS:
            folded, words = folded[1:], words[1:]
        core = " ".join(words) or item
        target = set(folded)
        matches = []
        for e in emps:
            for cand in (e.get("zalo_name"), e["name"]):
                if cand and target and target <= set(_name_words(cand)):
                    matches.append(e)
                    break
        person: dict[str, Any] = {"input": item, "name": core, "zalo_name": core, "employee_id": None}
        if len(matches) == 1:
            e = matches[0]
            person.update(name=e["name"], zalo_name=e.get("zalo_name") or e["name"], employee_id=e["id"])
        elif len(matches) > 1:
            person["ambiguous"] = [m.get("zalo_name") or m["name"] for m in matches[:5]]
        out.append(person)
    return out


def commanders() -> list[str]:
    """CEO (người được hỏi trong hội thoại nhắn riêng bật trả lời) + người khai báo thêm trong chính sách."""
    names: list[str] = []
    with connect() as conn:
        for (askers,) in conn.execute("SELECT allowed_askers FROM zalo_conversations "
                                      "WHERE kind='direct' AND reply=1 AND watch=1"):
            names += [x.strip() for x in (askers or "").split(",") if x.strip()]
    names += policy().get("commanders") or []
    return list(dict.fromkeys(names))


def is_commander(name: str | None, conversation: sqlite3.Row | dict | None = None) -> bool:
    """Người gửi có phải CEO / người được ra lệnh không.

    Nhắn riêng: khớp một phần tên là đủ ("Thái" = "Doãn Quốc Thái"). Trong NHÓM ai cũng tự đặt được tên hiển thị, nên
    phải trùng đủ tên với người được ra lệnh hoặc với tên hội thoại nhắn riêng của CEO — "Doãn Quốc Thái (Fake)" không
    được."""
    if not name or not name.strip():
        return False
    names = commanders()
    if conversation is None or conversation["kind"] == "direct":
        return any(zalo.asker_allowed(c, name) for c in names)
    with connect() as conn:
        direct = [r["name"] for r in conn.execute("SELECT name, allowed_askers FROM zalo_conversations "
                                                  "WHERE kind='direct' AND reply=1 AND watch=1")
                  if r["allowed_askers"] and zalo.asker_allowed(r["allowed_askers"], r["name"])]
    return any(zalo.same_name(n, name) for n in names + direct)


def _conv_row(conn: sqlite3.Connection, conv_id: int | None) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM zalo_conversations WHERE id=?", (conv_id,)).fetchone() if conv_id else None


def _can_notify(row: sqlite3.Row | None) -> bool:
    return bool(row and row["watch"] and row["notify"])


def ceo_conversation(conn: sqlite3.Connection | None = None) -> dict | None:
    """Hội thoại nhận nhắc việc / điểm việc của CEO."""
    def pick(c: sqlite3.Connection) -> dict | None:
        name = policy().get("ceo_conversation")
        if name:
            r = zalo._find_conv(c, name)
            if r is not None and _can_notify(r):
                return dict(r)
        for r in c.execute("SELECT * FROM zalo_conversations WHERE kind='direct' AND reply=1 AND watch=1 AND notify=1 "
                           "AND COALESCE(allowed_askers,'')<>'' ORDER BY id"):
            return dict(r)
        return None

    if conn is not None:
        return pick(conn)
    with connect() as c:
        return pick(c)
