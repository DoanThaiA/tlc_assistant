"""Đọc và tìm email: danh sách, toàn văn, điểm tin, việc cần chú ý, luồng trao đổi, hồ sơ người gửi."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from .core import _check_date, categories, connect, parse_moment
from .rows import _att_brief, _JOIN, _out, _REPORT_COLS
from .schema import STATUSES
from .text import _phrases, fts_term, nfc, norm, norm_tags, tags_list


def _filters(
    where: list[str],
    params: list[Any],
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    employee: str | None = None,
    status: str | None = "kept",
    category: str | None = None,
    tag: str | None = None,
    source: str | None = None,
    sender_domain: str | None = None,
    thread_id: str | None = None,
    q: str | None = None,
    important_only: bool = False,
    since: str | None = None,
    until: str | None = None,
) -> None:
    """Bộ lọc dùng chung. status: kept (mặc định) | pending | discarded | all.
    since / until: mốc chính xác tới giờ theo thời điểm gửi email (xem parse_moment)."""
    df = _check_date(date_from, "date_from")
    dt = _check_date(date_to, "date_to")
    if df:
        where.append("r.report_date >= ?")
        params.append(df)
    if dt:
        where.append("r.report_date <= ?")
        params.append(dt)
    s = parse_moment(since, "since")
    if s:
        where.append("COALESCE(r.sent_at, r.report_date) >= ?")
        params.append(s)
    u = parse_moment(until, "until")
    if u:
        where.append("COALESCE(r.sent_at, r.report_date) <= ?")
        params.append(u)
    if important_only:
        where.append("r.important = 1")
    if employee and employee.strip():
        where.append("person_match(?, COALESCE(e.name, r.sender_name), r.sender_email, e.department)")
        params.append(employee.strip())
    if status and status != "all":
        sts = [s.strip() for s in status.split(",") if s.strip()]
        bad = [s for s in sts if s not in STATUSES]
        if bad:
            raise ValueError(f"status không hợp lệ: {bad}. Dùng kept, pending, discarded hoặc all")
        where.append(f"r.status IN ({','.join('?' * len(sts))})")
        params += sts
    if category:
        cats = [c.strip() for c in category.split(",") if c.strip()]
        where.append(f"r.category IN ({','.join('?' * len(cats))})")
        params += cats
    if tag:
        for t in tags_list(norm_tags(tag)):
            where.append("r.tags LIKE ?")
            params.append(f"%,{t}%")
    if source:
        where.append("r.source = ?")
        params.append(source)
    if sender_domain:
        dom = sender_domain.strip().lower().lstrip("@.")
        where.append("(r.sender_email LIKE ? OR r.sender_email LIKE ?)")   # đúng tên miền hoặc tên miền con
        params += [f"%@{dom}", f"%@%.{dom}"]
    if thread_id:
        where.append("r.thread_id = ?")
        params.append(thread_id)
    tokens = re.findall(r"\w+", norm(q)) if q else []
    if tokens:
        where.append("r.id IN (SELECT rowid FROM reports_fts WHERE reports_fts MATCH ?)")
        params.append(" AND ".join(fts_term(t) for t in tokens))


def _where(where: list[str]) -> str:
    return (" WHERE " + " AND ".join(where)) if where else ""


def _preview(text: str | None, n: int = 200) -> str:
    t = re.sub(r"\s+", " ", text or "").strip()
    return t if len(t) <= n else t[:n] + "…"


_ORDERS = {
    "newest": "r.report_date DESC, r.sent_at DESC",
    "oldest": "r.report_date ASC, r.sent_at ASC",
}


def list_reports(
    date_from: str | None = None,
    date_to: str | None = None,
    employee: str | None = None,
    limit: int = 50,
    offset: int = 0,
    q: str | None = None,
    source: str | None = None,
    status: str | None = "kept",
    category: str | None = None,
    tag: str | None = None,
    sender_domain: str | None = None,
    order: str = "newest",
    important_only: bool = False,
    since: str | None = None,
    until: str | None = None,
) -> dict:
    where: list[str] = []
    params: list[Any] = []
    _filters(where, params, date_from=date_from, date_to=date_to, employee=employee, status=status,
             category=category, tag=tag, source=source, sender_domain=sender_domain, q=q,
             important_only=important_only, since=since, until=until)
    w = _where(where)
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    with connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) {_JOIN}{w}", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT {_REPORT_COLS}, r.body_text, r.review_note {_JOIN}{w} "
            f"ORDER BY {_ORDERS.get(order, _ORDERS['newest'])} LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
    items = []
    for row in rows:
        d = _out(row)
        d["preview"] = _preview(d.pop("body_text"))
        items.append(d)
    return {"total": total, "offset": offset, "count": len(items), "reports": items}


def reports_full(
    date_from: str | None, date_to: str | None, employee: str | None, max_chars_each: int, limit: int,
    status: str | None = "kept", category: str | None = None, tag: str | None = None, q: str | None = None,
    sender_domain: str | None = None, important_only: bool = False, since: str | None = None,
    until: str | None = None,
) -> dict:
    where: list[str] = []
    params: list[Any] = []
    _filters(where, params, date_from=date_from, date_to=date_to, employee=employee, status=status,
             category=category, tag=tag, q=q, sender_domain=sender_domain, important_only=important_only,
             since=since, until=until)
    w = _where(where)
    with connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) {_JOIN}{w}", params).fetchone()[0]
        # Vượt giới hạn: giữ email quan trọng + mới nhất, rồi xếp lại theo dòng thời gian
        rows = conn.execute(
            f"SELECT * FROM (SELECT {_REPORT_COLS}, r.body_text, r.attachments {_JOIN}{w} "
            "ORDER BY r.important DESC, r.report_date DESC, r.sent_at DESC LIMIT ?) "
            "ORDER BY report_date, employee_name, sent_at",
            [*params, limit],
        ).fetchall()
    out = []
    for row in rows:
        d = _out(row)
        body = d.get("body_text") or ""
        if len(body) > max_chars_each:
            d["body_text"] = body[:max_chars_each] + f"\n…[đã cắt, xem đủ bằng get_report id={d['id']}]"
        d["attachments"] = _att_brief(d["attachments"], max_chars_each)
        out.append(d)
    return {"total_matching": total, "reports": out}


def digest(
    date_from: str | None, date_to: str | None, employee: str | None = None, category: str | None = None,
    tag: str | None = None, q: str | None = None, sender_domain: str | None = None, limit: int = 300,
    important_only: bool = False, since: str | None = None, until: str | None = None,
) -> dict:
    """Bản tin gọn: mỗi email 1 dòng (tóm tắt hoặc đoạn đầu), nhóm theo phân loại, kèm danh sách email QUAN TRỌNG.
    Vượt giới hạn thì giữ email quan trọng + mới nhất (truncated=true)."""
    where: list[str] = []
    params: list[Any] = []
    _filters(where, params, date_from=date_from, date_to=date_to, employee=employee, status="kept",
             category=category, tag=tag, q=q, sender_domain=sender_domain, important_only=important_only,
             since=since, until=until)
    w = _where(where)
    limit = max(1, min(limit, 1000))
    with connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) {_JOIN}{w}", params).fetchone()[0]
        n_imp = conn.execute(f"SELECT COUNT(*) {_JOIN}{w}{' AND' if w else ' WHERE'} r.important = 1",
                             params).fetchone()[0]
        rows = conn.execute(
            f"SELECT * FROM (SELECT {_REPORT_COLS}, r.body_text {_JOIN}{w} "
            "ORDER BY r.important DESC, r.report_date DESC, r.sent_at DESC LIMIT ?) ORDER BY report_date, sent_at",
            [*params, limit],
        ).fetchall()
    names = {c["code"]: c["name"] for c in categories()}
    groups: dict[str, list[dict]] = {}
    important: list[dict] = []
    for row in rows:
        d = _out(row)
        item = {"id": d["id"], "date": d["report_date"], "at": d["sent_at"], "from": d["employee_name"],
                "department": d["department"], "subject": d["subject"],
                "summary": d["summary"] or _preview(d["body_text"], 300), "tags": d["tags"],
                "important": d["important"]}
        groups.setdefault(d["category"] or "chua_phan_loai", []).append(item)
        if d["important"]:
            important.append({**item, "category": d["category"]})
    return {
        "total_matching": total, "important_total": n_imp, "returned": len(rows), "truncated": total > len(rows),
        "important": important,
        "groups": [{"category": k, "category_name": names.get(k, k), "count": len(v), "items": v}
                   for k, v in sorted(groups.items(), key=lambda kv: -len(kv[1]))],
    }


def _snippet(text: str, tokens: list[str], width: int = 160) -> str:
    text = nfc(text)
    ntext = norm(text)
    pos = -1
    for t in tokens:
        m = re.search(r"\b" + re.escape(t), ntext)
        if m and (pos < 0 or m.start() < pos):
            pos = m.start()
    if pos < 0:
        return _preview(text, width * 2)
    start = max(0, pos - width)
    end = min(len(text), pos + width)
    s = re.sub(r"\s+", " ", text[start:end]).strip()
    return ("…" if start > 0 else "") + s + ("…" if end < len(text) else "")


def _has_token(text: str, tokens: list[str]) -> bool:
    ntext = norm(nfc(text))
    return any(re.search(r"\b" + re.escape(t), ntext) for t in tokens)


def _search_snippet(body: str, atts_json: str | None, tokens: list[str]) -> tuple[str, str | None]:
    """Đoạn trích quanh từ khoá: ưu tiên nội dung email, không có thì tìm trong văn bản file đính kèm."""
    if not _has_token(body, tokens):
        for a in json.loads(atts_json or "[]"):
            if a.get("text") and _has_token(a["text"], tokens):
                return f"[Đính kèm {a.get('name')}] " + _snippet(a["text"], tokens), a.get("name")
    return _snippet(body, tokens), None


def search_reports(
    query: str,
    date_from: str | None = None,
    date_to: str | None = None,
    employee: str | None = None,
    limit: int = 20,
    status: str | None = "kept",
    category: str | None = None,
    tag: str | None = None,
    sender_domain: str | None = None,
    sort: str = "relevance",
    important_only: bool = False,
    since: str | None = None,
    until: str | None = None,
) -> dict:
    tokens = re.findall(r"\w+", norm(query))
    if not tokens:
        raise ValueError("Từ khoá tìm kiếm rỗng")
    limit = max(1, min(limit, 100))
    order = {"newest": "r.report_date DESC, r.sent_at DESC", "oldest": "r.report_date ASC, r.sent_at ASC"}.get(
        sort, "score")

    def run(match: str) -> tuple[int, list[sqlite3.Row]]:
        where = ["reports_fts MATCH ?"]
        params: list[Any] = [match]
        _filters(where, params, date_from=date_from, date_to=date_to, employee=employee, status=status,
                 category=category, tag=tag, sender_domain=sender_domain, important_only=important_only,
                 since=since, until=until)
        base = (f"FROM reports_fts JOIN reports r ON r.id = reports_fts.rowid "
                f"LEFT JOIN employees e ON e.email = r.sender_email WHERE {' AND '.join(where)}")
        with connect() as conn:
            total = conn.execute(f"SELECT COUNT(*) {base}", params).fetchone()[0]
            rows = conn.execute(
                f"SELECT {_REPORT_COLS}, r.body_text, r.attachments AS att_json, "
                f"bm25(reports_fts, 5.0, 1.0, 2.0) AS score {base} "
                f"ORDER BY {order} LIMIT ?", [*params, limit]).fetchall()
        return total, rows

    quoted = [fts_term(t) for t in tokens]
    mode = "all_words"
    total, rows = run(" AND ".join(quoted))
    if not rows and len(tokens) > 1:
        mode = "any_word"
        total, rows = run(" OR ".join(quoted))
    results = []
    for row in rows:
        d = _out(row)
        d["snippet"], in_att = _search_snippet(d.pop("body_text") or "", d.pop("att_json"), tokens)
        if in_att:
            d["matched_in_attachment"] = in_att
        d.pop("score", None)
        results.append(d)
    return {"query": query, "match_mode": mode, "total_matching": total, "count": len(results), "results": results}


# Cụm từ (không dấu) báo hiệu việc cần chú ý: vướng mắc, chậm trễ, gấp, sự cố, khiếu nại...
# Tránh từ đơn dễ nhầm (vd "gap" = gặp/gấp, "loi" = lỗi/lời, "thieu" = thiếu/giới thiệu).
ATTENTION_KEYWORDS = [
    "vuong mac", "kho khan", "tre han", "tre tien do", "cham tien do", "cham tre", "cham thanh toan",
    "qua han", "han chot", "deadline", "khan cap", "khan truong", "can gap", "rat gap", "gap rut",
    "su co", "bi loi", "gap loi", "loi he thong", "khieu nai", "phan nan", "rui ro", "can ho tro",
    "xin y kien", "xin chi dao", "de xuat", "phat sinh", "thieu vat tu", "thieu nhan su", "thieu hut",
    "huy don", "huy hop dong", "cong no", "no qua han", "urgent", "asap",
]


def attention_items(
    date_from: str | None, date_to: str | None, employee: str | None = None, category: str | None = None,
    sender_domain: str | None = None, keywords: list[str] | None = None, only_keywords: bool = False,
    limit: int = 50, since: str | None = None, until: str | None = None,
) -> dict:
    """Email đã giữ cần chú ý: đã đánh dấu QUAN TRỌNG khi duyệt, hoặc nhắc tới vướng mắc / chậm trễ / gấp / sự cố...
    (theo danh sách cụm từ). Email quan trọng xếp trước."""
    phrases = _phrases((keywords or []) if only_keywords else [*ATTENTION_KEYWORDS, *(keywords or [])])
    if not phrases:
        raise ValueError("Danh sách từ khoá rỗng")
    limit = max(1, min(limit, 200))
    match = "r.id IN (SELECT rowid FROM reports_fts WHERE reports_fts MATCH ?)"
    where = [match if only_keywords else f"({match} OR r.important = 1)"]
    params: list[Any] = [" OR ".join(f'"{p}"' for p in phrases)]
    _filters(where, params, date_from=date_from, date_to=date_to, employee=employee, status="kept",
             category=category, sender_domain=sender_domain, since=since, until=until)
    base = f"{_JOIN} WHERE {' AND '.join(where)}"
    with connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) {base}", params).fetchone()[0]
        rows = conn.execute(f"SELECT {_REPORT_COLS}, r.body_text {base} "
                            "ORDER BY r.important DESC, r.report_date DESC, r.sent_at DESC LIMIT ?",
                            [*params, limit]).fetchall()
    items = []
    counts: dict[str, int] = {}
    for row in rows:
        d = _out(row)
        body = d.pop("body_text") or ""
        hay = " " + " ".join(re.findall(r"\w+", norm(" ".join(
            filter(None, [d["subject"], d["summary"], body, " ".join(d["tags"])]))))) + " "
        hits = [p for p in phrases if f" {p} " in hay]
        for p in hits:
            counts[p] = counts.get(p, 0) + 1
        d["matched"] = hits
        d["snippet"] = _snippet(body or d["summary"] or "", hits[0].split() if hits else [])
        items.append(d)
    return {"total_matching": total, "count": len(items),
            "keyword_counts": dict(sorted(counts.items(), key=lambda kv: -kv[1])), "items": items}


def sender_profile(sender: str, date_from: str | None = None, date_to: str | None = None,
                   recent: int = 10) -> dict:
    """Hồ sơ trao đổi với một người gửi / tên miền / phòng ban: số lượng, thời gian, nhóm, tag, email gần nhất."""
    s = (sender or "").strip()
    if not s:
        raise ValueError("Cần sender (email, tên miền, tên hoặc phòng ban)")
    filt: dict[str, Any] = {"date_from": date_from, "date_to": date_to, "status": "kept"}
    if s.startswith("@") or (re.fullmatch(r"[\w.-]+\.[a-z]{2,}", s.lower()) and "@" not in s):
        filt["sender_domain"] = s
        kind = "domain"
    else:
        filt["employee"] = s
        kind = "email" if "@" in s else "name_or_department"
    where: list[str] = []
    params: list[Any] = []
    _filters(where, params, **filt)
    w = _where(where)
    recent = max(1, min(recent, 50))
    with connect() as conn:
        tot = dict(conn.execute(
            f"SELECT COUNT(*) AS total, MIN(r.report_date) AS first_date, MAX(r.report_date) AS last_date, "
            f"COUNT(DISTINCT r.sender_email) AS senders, COUNT(DISTINCT r.thread_id) AS threads {_JOIN}{w}",
            params).fetchone())
        senders = [dict(x) for x in conn.execute(
            f"SELECT r.sender_email, MAX(COALESCE(e.name, r.sender_name)) AS name, MAX(e.department) AS department, "
            f"COUNT(*) AS count, MAX(r.report_date) AS last_date {_JOIN}{w} "
            "GROUP BY r.sender_email ORDER BY count DESC LIMIT 20", params)]
        cats = [dict(x) for x in conn.execute(
            f"SELECT COALESCE(r.category,'(chưa phân loại)') AS category, COUNT(*) AS count {_JOIN}{w} "
            "GROUP BY 1 ORDER BY count DESC", params)]
        tag_counts: dict[str, int] = {}
        for (tags,) in conn.execute(f"SELECT r.tags {_JOIN}{w}", params):
            for t in tags_list(tags):
                tag_counts[t] = tag_counts.get(t, 0) + 1
        rows = conn.execute(f"SELECT {_REPORT_COLS}, r.body_text {_JOIN}{w} "
                            "ORDER BY r.report_date DESC, r.sent_at DESC LIMIT ?", [*params, recent]).fetchall()
        pw: list[str] = []
        pp: list[Any] = []
        _filters(pw, pp, **{**filt, "status": "pending"})
        pending = conn.execute(f"SELECT COUNT(*) {_JOIN}{_where(pw)}", pp).fetchone()[0]
    names = {c["code"]: c["name"] for c in categories()}
    for c in cats:
        c["category_name"] = names.get(c["category"], c["category"])
    emails = []
    for row in rows:
        d = _out(row)
        body = d.pop("body_text")
        d["summary"] = d["summary"] or _preview(body, 300)
        emails.append(d)
    return {"sender": s, "matched_as": kind, **tot, "pending_from_sender": pending, "senders": senders,
            "categories": cats,
            "top_tags": [{"tag": k, "count": v} for k, v in sorted(tag_counts.items(), key=lambda kv: -kv[1])[:15]],
            "recent_emails": emails}


def thread(thread_id: str | None = None, report_id: int | None = None, max_chars_each: int = 3000) -> dict:
    """Toàn bộ email trong cùng một luồng hội thoại, theo thời gian."""
    with connect() as conn:
        if not thread_id and report_id:
            row = conn.execute("SELECT thread_id, subject FROM reports WHERE id=?", (report_id,)).fetchone()
            if not row:
                raise ValueError(f"Không tìm thấy email id={report_id}")
            thread_id = row["thread_id"]
            if not thread_id:
                # Không có thread_id: ghép theo tiêu đề đã bỏ Re:/Fwd:
                base = re.sub(r"^\s*((re|fw|fwd|tl|chuyển tiếp)\s*:\s*)+", "", row["subject"] or "", flags=re.I)
                if len(norm(base).strip()) < 4:
                    # Tiêu đề rỗng/quá ngắn: không ghép được, chỉ trả chính email đó
                    rows = conn.execute(f"SELECT {_REPORT_COLS}, r.body_text {_JOIN} WHERE r.id=?",
                                        (report_id,)).fetchall()
                    return _thread_out(None, rows, max_chars_each)
                rows = conn.execute(
                    f"SELECT {_REPORT_COLS}, r.body_text {_JOIN} WHERE r.status != 'discarded' "
                    "AND norm(r.subject) LIKE ? ORDER BY r.sent_at", (f"%{norm(base)}%",)).fetchall()
                return _thread_out(None, rows, max_chars_each)
        if not thread_id:
            raise ValueError("Cần thread_id hoặc report_id")
        rows = conn.execute(
            f"SELECT {_REPORT_COLS}, r.body_text {_JOIN} WHERE r.thread_id=? AND r.status != 'discarded' "
            "ORDER BY r.sent_at", (thread_id,)).fetchall()
    return _thread_out(thread_id, rows, max_chars_each)


def _thread_out(thread_id: str | None, rows: list[sqlite3.Row], max_chars: int) -> dict:
    items = []
    for row in rows:
        d = _out(row)
        body = d.get("body_text") or ""
        d["body_text"] = body if len(body) <= max_chars else body[:max_chars] + "\n…[đã cắt]"
        items.append(d)
    return {"thread_id": thread_id, "count": len(items), "emails": items}
