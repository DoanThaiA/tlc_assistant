"""Hỏi đáp trên tin Zalo: tìm kiếm, nguyên văn, điểm tin, bản tin tổng hợp."""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from .. import db
from ..db import connect, norm
from .images import _images_for
from .messages import UNREVIEWED
from .text import _default_range, _squash


_SELECT = ("SELECT m.id, c.name AS conversation, m.sender, m.sent_at, m.msg_date, m.category, m.summary, m.tags, "
           "m.important, m.text FROM zalo_messages m JOIN zalo_conversations c ON c.id = m.conversation_id")


def _filters(where: list[str], params: list[Any], *, conversation: str | None = None, sender: str | None = None,
             date_from: str | None = None, date_to: str | None = None, category: str | None = None,
             tag: str | None = None, important_only: bool = False, since: str | None = None,
             until: str | None = None, unreviewed_only: bool = False) -> None:
    s = db.parse_moment(since, "since")
    if s:
        where.append("m.sent_at >= ?")
        params.append(s)
    u = db.parse_moment(until, "until")
    if u:
        where.append("m.sent_at <= ?")
        params.append(u)
    if unreviewed_only:
        where.append("m." + UNREVIEWED)
    if conversation:
        where.append("c.name_norm LIKE ?")
        params.append(f"%{_squash(conversation)}%")
    if sender:
        where.append("norm(COALESCE(m.sender,'')) LIKE ?")
        params.append(f"%{_squash(sender)}%")
    df = db._check_date(date_from, "date_from")
    dt = db._check_date(date_to, "date_to")
    if df:
        where.append("m.msg_date >= ?")
        params.append(df)
    if dt:
        where.append("m.msg_date <= ?")
        params.append(dt)
    if category:
        cats = [x.strip() for x in category.split(",") if x.strip()]
        where.append(f"m.category IN ({','.join('?' * len(cats))})")
        params += cats
    if tag:
        for t in db.tags_list(db.norm_tags(tag)):
            where.append("m.tags LIKE ?")
            params.append(f"%,{t}%")
    if important_only:
        where.append("m.important = 1")


def _out(r: sqlite3.Row, text_chars: int | None = None) -> dict:
    d = dict(r)
    d["tags"] = db.tags_list(d.get("tags"))
    d["important"] = bool(d["important"])
    if text_chars is not None and d.get("text") and len(d["text"]) > text_chars:
        d["text"] = d["text"][:text_chars] + "…"
    return d


def search(query: str, conversation: str | None = None, sender: str | None = None, date_from: str | None = None,
           date_to: str | None = None, category: str | None = None, tag: str | None = None,
           important_only: bool = False, sort: str = "relevance", limit: int = 30, since: str | None = None,
           until: str | None = None) -> dict:
    tokens = re.findall(r"\w+", norm(query))
    if not tokens:
        raise ValueError("Từ khoá tìm kiếm rỗng")
    order = {"newest": "m.sent_at DESC", "oldest": "m.sent_at ASC"}.get(sort, "score")

    def run(match: str) -> tuple[int, list[sqlite3.Row]]:
        where, params = ["zalo_messages_fts MATCH ?"], [match]
        _filters(where, params, conversation=conversation, sender=sender, date_from=date_from, date_to=date_to,
                 category=category, tag=tag, important_only=important_only, since=since, until=until)
        base = (" FROM zalo_messages_fts JOIN zalo_messages m ON m.id = zalo_messages_fts.rowid "
                "JOIN zalo_conversations c ON c.id = m.conversation_id WHERE " + " AND ".join(where))
        with connect() as conn:
            total = conn.execute("SELECT COUNT(*)" + base, params).fetchone()[0]
            rows = conn.execute(
                _SELECT.split(" FROM ")[0] + ", bm25(zalo_messages_fts, 1.0, 3.0, 2.0) AS score" + base
                + f" ORDER BY {order} LIMIT ?", [*params, max(1, min(limit, 100))]).fetchall()
            imgs.update(_images_for(conn, [r["id"] for r in rows]))
        return total, rows

    imgs: dict[int, list[dict]] = {}

    terms = [db.fts_term(t) for t in tokens]
    mode = "all_words"
    total, rows = run(" AND ".join(terms))
    if not rows and len(tokens) > 1:
        mode = "any_word"
        total, rows = run(" OR ".join(terms))
    results = []
    for r in rows:
        d = _out(r)
        d.pop("score", None)
        mi = imgs.get(d["id"], [])
        img_text = "\n".join(f"[Ảnh: {i.get('description') or 'ảnh'}] {i.get('text') or ''}".strip() for i in mi)
        d["text"] = db._snippet("\n".join(filter(None, [d["text"], img_text])), tokens)
        if mi:
            d["images"] = [{k: v for k, v in i.items() if k != "text"} for i in mi]
        results.append(d)
    return {"query": query, "match_mode": mode, "total_matching": total, "count": len(results), "results": results}


def messages(conversation: str | None = None, sender: str | None = None, date_from: str | None = None,
             date_to: str | None = None, category: str | None = None, tag: str | None = None,
             important_only: bool = False, limit: int = 100, offset: int = 0, order: str = "oldest",
             max_chars_each: int = 2000, since: str | None = None, until: str | None = None,
             unreviewed_only: bool = False) -> dict:
    """order: oldest | newest | important_first (vượt limit thì giữ tin quan trọng + mới nhất, trả theo thời gian)."""
    where: list[str] = []
    params: list[Any] = []
    _filters(where, params, conversation=conversation, sender=sender, date_from=date_from, date_to=date_to,
             category=category, tag=tag, important_only=important_only, since=since, until=until,
             unreviewed_only=unreviewed_only)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    base = " FROM zalo_messages m JOIN zalo_conversations c ON c.id = m.conversation_id" + w
    lim = [*params, max(1, min(limit, 500)), max(0, offset)]
    with connect() as conn:
        total = conn.execute("SELECT COUNT(*)" + base, params).fetchone()[0]
        unreviewed = conn.execute("SELECT COUNT(*)" + base + (" AND " if w else " WHERE ") + "m." + UNREVIEWED,
                                  params).fetchone()[0]
        if order == "important_first":
            rows = conn.execute(f"SELECT * FROM ({_SELECT}{w} ORDER BY m.important DESC, m.sent_at DESC "
                                "LIMIT ? OFFSET ?) ORDER BY sent_at", lim).fetchall()
        else:
            rows = conn.execute(
                _SELECT + w + f" ORDER BY m.sent_at {'DESC' if order == 'newest' else 'ASC'} LIMIT ? OFFSET ?",
                lim).fetchall()
        imgs = _images_for(conn, [r["id"] for r in rows], max_chars_each)
    out = []
    for r in rows:
        d = _out(r, max_chars_each)
        if r["id"] in imgs:
            d["images"] = imgs[r["id"]]
        out.append(d)
    return {"total": total, "unreviewed": unreviewed, "offset": offset, "count": len(rows), "messages": out}


def _range_with_since(date_from: str | None, date_to: str | None, since: str | None,
                      days: int = 1) -> tuple[str, str]:
    """Khoảng ngày mặc định; có since mà không có date_from thì bắt đầu từ ngày của since."""
    s = db.parse_moment(since, "since")
    if s and not date_from:
        date_from = s[:10]
    return _default_range(date_from, date_to, days)


def digest(date_from: str | None = None, date_to: str | None = None, conversation: str | None = None,
           category: str | None = None, important_only: bool = False, limit: int = 500,
           since: str | None = None, until: str | None = None, sender: str | None = None,
           tag: str | None = None) -> dict:
    """Điểm tin Zalo: nhóm theo hội thoại, mỗi tin một dòng (tóm tắt), kèm danh sách tin quan trọng.
    Vượt limit thì giữ tin quan trọng + mới nhất (truncated=true)."""
    df, dt = _range_with_since(date_from, date_to, since)
    data = messages(conversation=conversation, sender=sender, date_from=df, date_to=dt, category=category,
                    tag=tag, important_only=important_only, limit=limit, max_chars_each=300, since=since,
                    until=until, order="important_first")
    names = {c["code"]: c["name"] for c in db.categories()}
    groups: dict[str, list[dict]] = {}
    important = []
    for m in data["messages"]:
        item = {"id": m["id"], "at": m["sent_at"], "from": m["sender"], "category": m["category"],
                "summary": m["summary"] or m["text"], "important": m["important"], "tags": m["tags"]}
        groups.setdefault(m["conversation"], []).append(item)
        if m["important"]:
            important.append({**item, "conversation": m["conversation"]})
    convs = []
    for name, items in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        cats: dict[str, int] = {}
        for x in items:
            cats[x["category"]] = cats.get(x["category"], 0) + 1
        convs.append({"conversation": name, "count": len(items),
                      "categories": [{"code": k, "name": names.get(k, k), "count": v}
                                     for k, v in sorted(cats.items(), key=lambda kv: -kv[1])],
                      "items": items})
    out = {"date_from": df, "date_to": dt, "total_matching": data["total"], "returned": data["count"],
           "truncated": data["total"] > data["count"], "important": important, "conversations": convs}
    if since or until:
        out.update(since=db.parse_moment(since, "since"), until=db.parse_moment(until, "until"))
    if data["unreviewed"]:
        out["unreviewed"] = data["unreviewed"]
        out["note"] = (f"{data['unreviewed']} tin chưa được chấm (chưa tóm tắt / chưa xét quan trọng) — summary là "
                       "nguyên văn; đọc kỹ các tin này, không chỉ dựa vào danh sách important.")
    return out


def summary() -> dict:
    today = db.today()
    with connect() as conn:
        r = conn.execute("SELECT COUNT(*) AS total, MIN(msg_date) AS first_date, MAX(msg_date) AS last_date, "
                         "COALESCE(SUM(important),0) AS important FROM zalo_messages").fetchone()
        t = conn.execute("SELECT COUNT(*), COALESCE(SUM(important),0) FROM zalo_messages WHERE msg_date=?",
                         (today,)).fetchone()
        convs = conn.execute("SELECT COUNT(*), MAX(last_scanned_at), COALESCE(SUM(reply),0) "
                             "FROM zalo_conversations WHERE watch=1").fetchone()
        replies = conn.execute("SELECT COUNT(*) FROM zalo_replies WHERE status='sent' "
                               "AND substr(replied_at,1,10)=?", (today,)).fetchone()[0]
        unrev = conn.execute(f"SELECT COUNT(*) FROM zalo_messages WHERE {UNREVIEWED}").fetchone()[0]
    return {**dict(r), "today": t[0], "today_important": t[1], "unreviewed": unrev,
            "watched_conversations": convs[0], "reply_conversations": convs[2], "last_scanned_at": convs[1],
            "replies_sent_today": replies}


def briefing(date_from: str | None = None, date_to: str | None = None, important_only: bool = False,
             since: str | None = None, until: str | None = None, email_important_only: bool = False) -> dict:
    df, dt = _range_with_since(date_from, date_to, since)
    # Email: có since thì lọc theo giờ gửi, không chặn thêm theo report_date (ngày của nội dung có thể sớm hơn)
    edf = date_from if since else df
    edt = date_to if since else dt
    email = db.digest(edf, edt, limit=300, since=since, until=until, important_only=email_important_only)
    attention = db.attention_items(edf, edt, limit=30, since=since, until=until)
    z = digest(df, dt, important_only=important_only, since=since, until=until)
    seen = {x["id"] for x in email["important"]}
    out = {
        "date_from": df, "date_to": dt,
        "email": {"total": email["total_matching"], "truncated": email["truncated"],
                  "important": email["important"],
                  "attention": [a for a in attention.get("items", []) if a["id"] not in seen],
                  "groups": email["groups"]},
        "zalo": {"total": z["total_matching"], "truncated": z["truncated"], "important": z["important"],
                 "unreviewed": z.get("unreviewed", 0), "conversations": z["conversations"]},
        "pending_emails": db.overview()["pending"],
        "zalo_last_scanned_at": summary()["last_scanned_at"],
    }
    if since or until:
        out.update(since=db.parse_moment(since, "since"), until=db.parse_moment(until, "until"))
    if z.get("note"):
        out["note"] = z["note"]
    return out
