"""Tìm dữ liệu cho từng điều CEO cần chốt trong cuộc họp (ô "Cần chốt được gì").

Tách ô đó thành từng ý, rút các cụm từ đáng tìm, dò trong tài liệu đính kèm, email, Zalo, bảng việc, sổ CEO, biên bản cũ
và số liệu kinh doanh. Cụm càng hiếm trong kho càng nặng điểm, nên "bồi hoàn Minh Phát" thắng "báo cáo". Chỉ dùng từ khoá,
không gọi LLM: ý nào không thấy thì nói là không thấy.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Callable

from .. import clock, metrics
from ..db import connect, nfc, norm
from . import cash

MAX_POINTS = 8
PER_POINT = 3
LOOK_BACK_DAYS = 120
PASSAGE_CHARS = 240
_DECAY_DAYS = 60             # tin cách đây ngần này ngày còn một nửa điểm
_KNOWN = 40                  # số email / tin tối đa chấm điểm cho mỗi ý
# So trước khi bỏ dấu, để "mình" không lẫn với tên "Minh", "chờ" không lẫn với "cho"
_STOP = set("""chốt chờ cần phải có không là và hay hoặc của cho với về từ giờ đến tới bằng ai gì nào bao nhiêu xin nên để được thì mà này đó
đây khi trước sau chỉ đã sẽ đang các những một trong ngoài theo mình họ em anh chị tôi ta ra vào lên xuống lại cả mỗi từng cùng còn nữa nếu vì
do bởi như thế sao làm đi rồi cách việc báo hỏi xem bàn thống nhất quyết định họp cuộc gặp đem đưa lấy hôm nay mai ở""".split())
_MARKS = {ord(c): "|" for c in "()[]{}.,;:?!\"/–—-+*•…"}
_WORD = re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_]+\w*")
_METRIC_WORDS = {"doanh_thu": ("doanh thu", "doanh so", "ban hang", "kinh doanh"), "don_hang": ("don hang", "so don"),
                 "thu_tien": ("thu tien", "tien thu", "thu no"), "san_luong": ("san luong",), "ty_le_loi": ("ty le loi", "hang loi")}
_CASH_WORDS = ("dong tien", "tien mat", "so du", "tien tuan", "tien thang", "han muc vay")


def split(goal: str | None) -> list[str]:
    """Mỗi dòng, mỗi câu là một ý. Câu liệt kê bằng dấu phẩy chỉ tách khi vế nào cũng đủ dài để đứng riêng."""
    out: list[str] = []
    for s in re.split(r"\n|;|(?<=[.?!])\s+", nfc(goal)):
        s = re.sub(r"^\s*(?:[-*•+]|\d+[.)])\s+", "", s).strip().rstrip(".").strip()
        parts = [p.strip() for p in re.split(r",\s+", s)]
        out += parts if len(parts) > 1 and all(len(p.split()) >= 3 for p in parts) else [s]
    return [p for p in dict.fromkeys(out) if re.search(r"\w", p)][:MAX_POINTS]


def terms(point: str) -> list[str]:
    """Cụm hai tiếng liền nhau, đã bỏ dấu. Tiếng đứng một mình chỉ lấy khi không ghép được và đủ riêng (tên, mã)."""
    runs: list[list[str]] = [[]]
    end = 0
    for m in _WORD.finditer(nfc(point)):
        if re.search(r"[^\s]", point[end:m.start()]):          # có dấu câu chen giữa thì không ghép
            runs.append([])
        end = m.end()
        if m[0].lower() in _STOP:
            runs.append([])
        else:
            runs[-1].append(m[0])
    fold = lambda w: " ".join(re.findall(r"\w+", norm(w)))  # noqa: E731
    out = []
    for run in runs:
        if len(run) == 1 and not run[0][0].isdigit() and (len(run[0]) >= 4 or run[0].isupper()):
            out.append(fold(run[0]))
        out += [f"{fold(a)} {fold(b)}" for a, b in zip(run, run[1:])]
    return list(dict.fromkeys(t for t in out if t))


def _flat(text: str | None) -> str:
    """Chữ không dấu, một dấu cách giữa các tiếng, có đệm hai đầu: dò cụm nguyên tiếng bằng phép chứa. Dấu câu thành "|" để không
    ghép hai vế ("Phú Hoà (Bình Dương)" không phải "Hoà Bình"); dấu trong số như 1.200 thì bỏ."""
    s = re.sub(r"(?<=\d)[.,](?=\d)", " ", norm(text))
    return " " + " ".join(re.findall(r"\w+|[^\w\s]", s)).translate(_MARKS) + " "


def _passage(text: str, weight: dict[str, float]) -> tuple[float, str]:
    """Câu / dòng trúng nhiều nhất trong một văn bản."""
    best, found = 0.0, ""
    for s in re.split(r"\n+|(?<=[.?!])\s+(?=\S)", text):
        flat = _flat(s)
        score = sum(w for t, w in weight.items() if f" {t} " in flat)
        if score > best:
            best, found = score, re.sub(r"^[-–*•+]\s+", "", " ".join(s.split()))
    return best, found


def _cut(text: str, weight: dict[str, float]) -> str:
    """Cắt quanh chỗ trúng đầu tiên để đoạn trích không dài quá."""
    if len(text) <= PASSAGE_CHARS:
        return text
    folded = norm(text)
    hits = [m.start() for t in weight if (m := re.search(r"\W+".join(map(re.escape, t.split())), folded))]
    start = max(0, min(min(hits, default=0) - 60, len(text) - PASSAGE_CHARS))
    if start:
        start = text.find(" ", start) + 1
    return ("…" if start else "") + text[start:start + PASSAGE_CHARS].strip() + ("…" if start + PASSAGE_CHARS < len(text) else "")


# --- Nguồn: mỗi hàm trả [{kind, id, at, who, title, summary, body, scale}] ------------------------------------------------------
def _fts(conn: sqlite3.Connection, table: str, found: list[str]) -> list[int]:
    if not found:
        return []
    match = " OR ".join(f'"{t}"' for t in found)
    return [r[0] for r in conn.execute(f"SELECT rowid FROM {table} WHERE {table} MATCH ? ORDER BY bm25({table}) LIMIT ?", (match, 5 * _KNOWN))]


def _in(ids: list[int]) -> str:
    return ",".join("?" * len(ids))


def _mails(conn: sqlite3.Connection, found: list[str], since: str) -> list[dict]:
    ids = _fts(conn, "reports_fts", found)
    out = []
    for r in conn.execute(
            "SELECT r.id, r.sent_at, r.subject, r.summary, r.category, r.body_text, r.attachments, COALESCE(e.name, r.sender_name, "
            "r.sender_email) AS who FROM reports r LEFT JOIN employees e ON e.email=r.sender_email "
            f"WHERE r.status='kept' AND r.sent_at>=? AND r.id IN ({_in(ids)})", (since, *ids)):
        atts = [a for a in json.loads(r["attachments"] or "[]") if a.get("text")]
        out.append({"kind": "email", "id": r["id"], "at": r["sent_at"], "who": r["who"], "title": r["subject"], "summary": r["summary"],
                    "body": "\n".join([r["body_text"] or "", *(a["text"] for a in atts)]),
                    "scale": 0.5 if r["category"] == "bao_cao_ngay" else 1})       # báo cáo ngày lặp lại, để dành chỗ cho thư nói riêng
    return out


def _chats(conn: sqlite3.Connection, found: list[str], since: str) -> list[dict]:
    ids = _fts(conn, "zalo_messages_fts", found)
    return [{"kind": "zalo", "id": r["id"], "at": r["sent_at"], "who": r["sender"], "title": "", "summary": r["summary"], "body": r["text"] or "", "scale": 1}
            for r in conn.execute(f"SELECT id, sent_at, sender, summary, text FROM zalo_messages WHERE sent_at>=? AND id IN ({_in(ids)})", (since, *ids))]


def _works(conn: sqlite3.Connection, found: list[str], since: str) -> list[dict]:
    ids = _fts(conn, "work_tasks_fts", found)
    state = {"done": "đã xong", "cancelled": "đã huỷ"}
    return [{"kind": "task", "id": r["id"], "at": r["created_at"], "who": ", ".join(filter(None, [r["assignee"], state.get(r["status"])])) or "Việc",
             "title": r["title"], "summary": r["title"], "body": r["detail"] or "", "scale": 1}
            for r in conn.execute("SELECT id, created_at, assignee, status, title, detail FROM work_tasks WHERE status<>'cancelled' AND created_at>=? "
                                  f"AND id IN ({_in(ids)})", (since, *ids))]


def _own(conn: sqlite3.Connection, meeting_id: int) -> list[dict]:
    """Sổ CEO, biên bản cũ và tài liệu đính kèm: ít dòng, đọc hết."""
    out = [{"kind": "journal", "id": r["id"], "at": r["decided_at"], "who": "Sổ CEO", "title": r["title"], "summary": r["title"],
            "body": "\n".join(filter(None, [r["detail"], r["expected"], r["outcome"]])), "scale": 1.2}
           for r in conn.execute("SELECT * FROM ceo_journal WHERE kind<>'remember'")]
    out += [{"kind": "meeting", "id": r["id"], "at": r["start_at"], "who": "Biên bản " + r["title"], "title": r["title"], "summary": None, "body": r["note"], "scale": 1}
            for r in conn.execute("SELECT id, start_at, title, note FROM ceo_meetings WHERE status='done' AND note IS NOT NULL AND id<>?", (meeting_id,))]
    return out + [{"kind": "file", "id": r["id"], "at": None, "who": r["name"], "title": r["name"], "summary": None, "body": r["text"], "scale": 1.5}
                  for r in conn.execute("SELECT id, name, text FROM ceo_meeting_files WHERE meeting_id=? AND text IS NOT NULL ORDER BY id", (meeting_id,))]


# --- Số liệu ------------------------------------------------------------------------------------------------------------------
def _numbers(point: str, summary: Callable[[], list[dict]], plan: Callable[[], dict]) -> list[dict]:
    """Số liệu 4 tuần mà ý này nhắc tới; nhắc tên vùng, tên xưởng thì lấy đúng dòng của vùng, xưởng đó."""
    flat, out = _flat(point), []
    asked = {c for c, words in _METRIC_WORDS.items() if any(f" {w} " in flat for w in words)}
    for m in summary():
        dims = [d for d in m["by_dim"] if _flat(d["dim"]) in flat]
        if m["code"] in asked or (dims and not asked):
            for d in dims or [m]:
                out.append({"name": m["name"] + (f" {d['dim']}" if dims else ""), "unit": m["unit"], "better": m["better"],
                            "value": d["value"], "change_pct": d["change_pct"]})
    if any(f" {w} " in flat for w in _CASH_WORDS) and plan().get("ready"):
        low = plan()["base"]["low"]
        out.append({"name": f"Tiền thấp nhất 4 tuần tới, ngày {low['day'][8:]}/{low['day'][5:7]}", "unit": "đồng", "better": "up", "value": low["amount"], "change_pct": None})
    return out[:4]


def _once(fn: Callable[[], Any]) -> Callable[[], Any]:
    box: list[Any] = []

    def get() -> Any:
        if not box:
            box.append(fn())
        return box[0]
    return get


def search(meeting: dict, aliases: list[str] | None = None) -> list[dict]:
    """[{"text", "items": [{kind, id, who, at, text}], "numbers": [...]}] cho từng ý. Ô trống thì tìm theo tên cuộc họp."""
    now = clock.now()
    since = (now - timedelta(days=LOOK_BACK_DAYS)).isoformat(timespec="seconds")
    names = [_flat(a) for a in aliases or []]
    summary, plan = _once(lambda: metrics.summary()["metrics"]), _once(cash.forecast)
    out = []
    with connect() as conn:
        own = _own(conn, meeting["id"])
        for d in own:
            d["flat"] = _flat(f"{d['title']} {d['body']}")
        size = 1 + sum(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("reports_fts", "zalo_messages_fts", "work_tasks_fts")) + len(own)
        for point in split(meeting.get("goal")) or [meeting["title"]]:
            weight: dict[str, float] = {}
            unseen = 0
            for t in terms(point):
                n = sum(conn.execute(f"SELECT COUNT(*) FROM {tb} WHERE {tb} MATCH ?", (f'"{t}"',)).fetchone()[0]
                        for tb in ("reports_fts", "zalo_messages_fts", "work_tasks_fts")) + sum(f" {t} " in d["flat"] for d in own)
                if n:
                    weight[t] = math.log(1 + size / n)
                else:
                    unseen += 1
            # Cụm chưa từng có trong kho vẫn tính điểm: "logo công ty" mà chỉ trúng "công ty" thì chưa phải là thấy
            rare = math.log(1 + size)
            total, scored = sum(weight.values()) + unseen * rare * 0.6, []
            found = list(weight)
            for d in [*own, *_mails(conn, found, since), *_chats(conn, found, since), *_works(conn, found, since)] if found else []:
                flat = d.get("flat") or _flat(f"{d['title']} {d['summary'] or ''} {d['body']}")
                hits = [t for t in weight if f" {t} " in flat]
                score = sum(weight[t] for t in hits)
                about = any(n in flat for n in names)
                need = 0.4 if not names else 0.2 if about else 0.6       # họp với một khách: tin về khách đó dễ qua, tin về nơi khác phải thật khớp
                bar = need * total if len(hits) < 2 else min(need * total, 1.3 * rare)      # ý dài: trúng hai cụm hiếm là đủ
                if not hits or score < bar:
                    continue
                near, passage = _passage(d["body"], weight)
                head = sum(weight[t] for t in hits if f" {t} " in _flat(f"{d['title']} {d['summary'] or ''}"))
                if max(near, head) < 0.75 * bar:                    # các cụm nằm rải rác, không câu nào nói về ý này
                    continue
                score = (score + 2 * max(near, head)) * d["scale"]
                if about:
                    score *= 1.4
                if d["at"]:
                    score /= 1 + max(0, (now.date() - datetime.fromisoformat(d["at"]).date()).days) / _DECAY_DAYS
                text = d["summary"] if d["summary"] and (head >= near or len(passage) < 40) else passage or d["title"]
                if d["kind"] == "file":                              # số trong bảng tính: 400000000 -> 400.000.000
                    text = re.sub(r"(?<![\d.,])[1-9]\d{5,14}(?![\d.,])", lambda m: f"{int(m[0]):,}".replace(",", "."), text)
                scored.append((score, {"kind": d["kind"], "id": d["id"], "who": d["who"], "at": d["at"], "text": _cut(text, weight)}))
            scored.sort(key=lambda x: -x[0])
            # Tài liệu đính kèm xếp riêng lên đầu, để không lấn chỗ của email và Zalo: chỗ hai bên nói khác nhau mới đáng xem
            items: list[dict] = []
            for own_file, room in ((True, 2), (False, PER_POINT)):
                rows = [x for x in scored if (x[1]["kind"] == "file") == own_file]
                for score, d in rows:
                    if room and score >= 0.4 * rows[0][0] and all(_flat(d["text"]) != _flat(x["text"]) for x in items):
                        items.append(d)
                        room -= 1
            out.append({"text": point, "items": items, "numbers": _numbers(point, summary, plan)})
    return out
