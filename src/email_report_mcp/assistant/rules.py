"""Việc tự động khi chưa nối LLM: trả lời Zalo, báo cáo định kỳ, quét việc — theo luật cố định trên dữ liệu thật."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from .. import clock, db, hotline, schedules, tasks, zalo
from ..db import norm
from . import offline, prompt, toolbox
from .provider import ProviderError


def plain(md: str) -> str:
    """Markdown -> chữ thường cho Zalo (Zalo không hiện markdown)."""
    out = []
    for line in md.splitlines():
        if re.fullmatch(r"\s*\|?[\s:|-]+\|?\s*", line) and "-" in line:
            continue                                   # dòng kẻ của bảng
        if line.strip().startswith("|"):
            line = "- " + ": ".join(line.strip().strip("|").split("|")[:1]) + ": " + ", ".join(
                c.strip() for c in line.strip().strip("|").split("|")[1:])
        line = re.sub(r"\[([^\]]+)\]\((?:page:[^)]*)\)", "", line)
        # Nguồn trong ngoặc; " - " trong tên nhóm đổi thành "–" để bước dàn dòng Zalo không tưởng là gạch đầu dòng
        line = re.sub(r"\[([^\]]+)\]\((?:email|zalo):[^)]*\)", lambda m: "(" + m[1].replace(" - ", " – ") + ")", line)
        line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)
        line = re.sub(r"[.!]\s*(\([^()]+\))\s*$", r" \1", line)      # nguồn nằm trong câu, không rớt xuống dòng
        out.append(re.sub(r"\*\*|^#+\s*", "", line).replace("; ", ", ").rstrip())   # Zalo tách dòng ở dấu ;
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def _ask(question: str, ctx: toolbox.Context, report: bool = False) -> str:
    from .automation import converse

    async def go() -> str:
        head = f"{offline.REPORT_TAG}]" if report else prompt.context_line(ctx.actor)
        return await converse(offline.OfflineProvider(0), "", await toolbox.tools(), f"{head}\n{question}", ctx)
    return plain(asyncio.run(go()))


# --- Trả lời câu hỏi trên Zalo ------------------------------------------------------------------------------------------
def answer_zalo(conversation: str, sender: str, sent_at: str, text: str) -> None:
    claim = zalo.claim_question(conversation, sender, sent_at, text)
    if not claim["allowed"]:
        return
    rid = claim["reply_id"]
    question = re.sub(r"^\s*@?\s*(trợ lý( ai| ceo)?|maria)\s*(ơi)?\s*[,:]?\s*", "", text, flags=re.I) or text
    with db.connect() as conn:
        conv = conn.execute("SELECT * FROM zalo_conversations WHERE name=?", (claim["conversation"],)).fetchone()
    try:
        if offline._action(question) and not tasks.is_commander(sender, conv):
            answer = ("Dạ việc giao việc, nhắn hộ, đặt lịch em chỉ nhận từ CEO ạ.\n"
                      "Anh/chị cần tra cứu thông tin trong email, Zalo thì em làm được ngay.")
        else:
            private = conv["kind"] == "direct" and tasks.is_commander(sender, conv)
            answer = _ask(question, toolbox.Context(sender, rid, private))
    except ProviderError as e:
        zalo.record_reply(rid, "skipped", note=str(e))
        raise
    tasks.request_send(conversation, answer[:tasks.MAX_TEXT], reply_id=rid)


# --- Báo cáo định kỳ, việc giao cho trợ lý --------------------------------------------------------------------------------
_REPORT = {"diem_tin_sang": "Hôm nay có gì cần chú ý?", "viec_can_xu_ly": "Việc nào đang chờ tôi quyết định?",
           "nhac_nop_bao_cao": "Hôm qua ai chưa nộp báo cáo?", "tong_hop_ngay": "Tổng hợp tình hình hôm nay",
           "thong_ke_tuan": "Chuẩn bị họp giao ban"}


def _alerts(since: str) -> str:
    mails = [m for m in db.attention_items(None, None, since=since, limit=20)["items"] if m.get("important")]
    msgs = zalo.messages(since=since, important_only=True, limit=10)["messages"]
    lines = [f"- {m.get('summary') or m['subject']} {offline._mail(m)}" for m in mails[:6]]
    lines += [f"- {m.get('summary') or m['text'][:160]} {offline._msg(m)}" for m in msgs[:6]]
    return "Tin quan trọng mới:\n" + "\n".join(lines) if lines else ""


def _to_ceo(conversation: str) -> bool:
    """Hội thoại nhận kết quả có phải chat riêng của CEO không."""
    with db.connect() as conn:
        ceo = tasks.ceo_conversation(conn)
    return bool(ceo) and ceo["kind"] == "direct" and ceo["name"] == conversation


def run_schedule(run_id: int) -> None:
    ins = schedules.instructions(run_id)
    ctx = toolbox.Context("lịch tự động", private=_to_ceo(ins["target_conversation"]))
    if ins["preset"] == "canh_bao_quan_trong":
        text = plain(_alerts(ins["since"]))
    elif ins["preset"] == "custom":
        with db.connect() as conn:
            want = conn.execute("SELECT instructions FROM ceo_schedules WHERE id=?", (ins["schedule_id"],)).fetchone()[0]
        want = re.sub(r"\b(mỗi|hằng|hàng)\s+(sáng|trưa|chiều|tối|ngày|tuần)|\b\d{1,2}(h|:|\s*giờ)\d{0,2}|"
                      r"\b(gửi|nhắn|báo)(\s+cho)?\s+(anh|em|tôi|chị)\b", " ", want or "", flags=re.I)
        text = _ask(" ".join(want.split()), ctx, True)
    else:
        text = _ask(_REPORT[ins["preset"]], ctx, True)
    if not text or (ins["skip_if_empty"] and text.startswith("Hiện không có")):
        schedules.finish_run(run_id, "skipped", "không có gì mới")
        return
    tasks.request_send(ins["target_conversation"], f"{ins['schedule']}\n\n{text}"[:tasks.MAX_TEXT], run_id=run_id)
    schedules.finish_run(run_id, "done", "Đã gửi " + ins["target_conversation"])


def do_job(task_id: int) -> None:
    t = tasks.get_task(task_id)
    if not t or t["status"] not in tasks.ACTIVE:
        return
    with db.connect() as conn:
        ceo = tasks.ceo_conversation(conn)
    target = t.get("remind_conversation") or t.get("conversation") or (ceo and ceo["name"])
    if not target:
        raise ValueError("Chưa có hội thoại để gửi kết quả")
    text = _ask(f"{t['title']} {t.get('detail') or ''}", toolbox.Context("trợ lý", private=_to_ceo(target)), True)
    tasks.request_send(target, text[:tasks.MAX_TEXT], task_id=task_id)
    tasks.update_task(task_id, {"status": "done", "note": f"Đã gửi kết quả vào {target}"})


# --- Quét việc trong tin mới ------------------------------------------------------------------------------------------------
_CATEGORY = [("khieu_nai", r"phan anh|khieu nai|khach (che|keu|bao)|bao hanh"), ("chat_luong", r"\bloi\b|chat luong|qa\b|nhap nhay"),
             ("cong_no", r"cong no|no qua han|tra no"), ("tai_chinh", r"thanh toan|chuyen khoan|\btien\b|ngan hang"),
             ("hop_dong", r"hop dong"), ("khach_hang", r"don hang|bao gia|chiet khau|doanh so|\bnpp\b|khach"),
             ("san_xuat", r"san xuat|xuong|may (hong|dung)|vat tu|linh kien|\bchip\b"),
             ("kho_van", r"\bkho\b|giao hang|xe tai"), ("nhan_su", r"nghi viec|tuyen|nhan su|luong")]
_IMPORTANT = r"\bgap\b|su co|\bhong\b|loi hang loat|khieu nai|tre (han|giao|tien do)|dung may|mat khach|huy (don|hop dong)|xin (duyet|y kien)|thu hoi"
_VERB = (r"\b(gui|lam|kiem tra|chot|lien he|chuan bi|bao cao|xu ly|hoan thanh|goi|lap|soan|nho|giup|nop|cap nhat|xac nhan|"
         r"trien khai|sap xep|ra soat|doi chieu|thu|giao|len)\b")
_DONE = r"\b(da xong|xong roi|xong nhe|xong a|hoan thanh|hoan tat|da gui|da nop|da lam|da chot)\b"
_PRODUCT = r"(SunEye(?:\s*\d+W)?|(?:đèn|led)\s+[\w-]+(?:\s+[\w-]+)?(?:\s*\d+W)?|ốp trần\s*\d*W?)"


def _codes() -> set[str]:
    return {c["code"] for c in db.categories()}


def _classify(m: dict, codes: set[str]) -> dict:
    q = norm(m["text"])
    cat = next((c for c, p in _CATEGORY if c in codes and re.search(p, q)), "khac")
    first = re.split(r"(?<=[.!?])\s|\n", m["text"].strip())[0]
    return {"id": m["id"], "category": cat, "summary": (first if len(first) <= 180 else first[:179] + "…"),
            "tags": [], "important": bool(re.search(_IMPORTANT, q))}


def _close_done(m: dict, open_tasks: list[dict]) -> bool:
    """Người làm nhắn 'đã gửi ... rồi' -> chốt đúng việc của người đó."""
    if not re.search(_DONE, norm(m["text"])):
        return False
    words = tasks._tokens(m["text"])
    best, score = None, 0
    for t in open_tasks:
        if t["assignee"] and zalo.same_name(t["assignee"], m["sender"]):
            n = len(words & tasks._tokens(t["title"]))
            if n > score:
                best, score = t, n
    if not best or score < 2:
        return False
    tasks.update_task(best["id"], {"status": "done", "note": f"{m['sender']} báo xong trong nhóm {m['conversation']}: "
                                                             f"{m['text'][:200]}"})
    return True


def _find_tasks(m: dict, minutes: bool = False) -> list[dict]:
    """Câu giao việc: có tên người làm + động từ chỉ việc, người nhắn không phải chính người đó.
    minutes: biên bản họp, câu nào có tên người cũng là việc."""
    out: list[dict[str, Any]] = []
    due_all = offline.parse_due(m["text"], clock.now())
    names = "|".join(sorted({re.escape(e["name"].split()[-1]) for e in db.list_employees()}))
    # Tách câu; "Long gửi ..., Mai chuẩn bị ..." là hai việc dù cùng một câu
    for part in re.split(rf"(?<=[.!?;])\s+|\n+|,\s+(?=(?:anh |chị |em |còn )?@?(?:{names})\b)", m["text"]):
        who, q = offline.find_person(part), norm(part)
        if not who or zalo.same_name(who["name"], m["sender"]) or not (minutes or re.search(_VERB, q)):
            continue
        if re.search(r"^\s*(cam on|chuc mung|ok\b)|\bda\b.*\b(gui|xong|lam|nop)\b|\?\s*$", q):
            continue
        due = offline.parse_due(part, clock.now()) or due_all
        short = re.escape(who["name"].split()[-1])
        title = re.sub(rf"^\W*(nhờ|giao cho|giao|nhắc|bảo|đề nghị|yêu cầu)?\s*(cho\s+)?(anh|chị|em|bạn)?\s*@?({re.escape(who['name'])}|"
                       rf"{short})\s*(ơi|nhé|à)?\W*", "", part.strip(), flags=re.I)
        title = re.sub(offline._DUE_WORDS, "", title, flags=re.I).strip(" ,.;:!") or part.strip()
        title = re.sub(r"^(giúp|nhớ|hãy|phải|em|anh|chị)\s+(anh|em|chị|tôi)?\s*", "", title, flags=re.I)
        out.append({"type": "giao_viec", "title": title[0].upper() + title[1:200], "assignee": who["name"],
                    "assigner": m["sender"], "due_at": due, "conversation": m["conversation"], "source_zalo_id": m["id"],
                    "detail": m["text"][:500], "needs_confirm": due is None})
    return out


def _hotline_case(m: dict) -> dict | None:
    q = norm(m["text"])
    if not re.search(r"\bloi\b|\bhong\b|khong sang|nhap nhay|chay|\bvo\b|chap|nong|phan anh|vao nuoc|\bhu\b|xin doi|doi tra|tra lai", q) or re.search(r"^qa\b", q):
        return None
    product = re.search(_PRODUCT, m["text"], re.I)
    name = product[1].strip() if product else "Chưa rõ sản phẩm"
    return {"source_zalo_id": m["id"], "product": name[0].upper() + name[1:],
            "issue": m["text"][:300]}


def scan() -> dict:
    """Chấm tin mới, ghi việc, chốt việc báo xong, ghi ca Hotline. Không gửi tin nào."""
    created, closed, cases = 0, 0, 0
    codes = _codes()
    while True:
        batch = tasks.unscanned_messages(80)
        msgs = batch["messages"]
        if not msgs:
            break
        todo = [_classify(m, codes) for m in msgs if not m["reviewed"]]
        if todo:
            zalo.classify_messages(todo)
        for m in msgs:
            if _close_done(m, batch["open_tasks"]):
                closed += 1
                continue
            if hotline.is_hotline(m["conversation"]) and (case := _hotline_case(m)):
                cases += len(hotline.save_cases([case])["created"])
            if (items := _find_tasks(m)):
                created += len(tasks.save_tasks(items)["created"])
        tasks.mark_scanned(batch["upto_id"])
    return {"created": created, "closed": closed, "cases": cases}
