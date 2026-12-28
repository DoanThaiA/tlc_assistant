"""Trợ lý tự làm việc trong máy chủ, không cần ai mở trang web: trả lời trên Zalo, chạy lịch báo cáo, làm việc CEO giao,
quét việc trong tin mới. Nhận cùng một dạng sự kiện mà trước đây gửi cho routine Claude bên ngoài ("[SỰ KIỆN: ...]").

Có Claude: LLM làm theo đúng chỉ dẫn của máy chủ (get_instructions) bằng các tool MCP, quyền gửi tin do máy chủ kiểm tra.
Chưa có Claude: rules.py làm theo luật cố định.
"""

from __future__ import annotations

import asyncio
import logging
import re
import threading

from .. import db, schedules, tasks
from ..config import settings
from . import engine, rules, toolbox
from .provider import Provider, ProviderError, Reply

log = logging.getLogger("email_report_mcp.assistant")

MAX_STEPS = 40
# Tool MCP được dùng khi chạy tự động. Không có tool xoá dữ liệu hay đổi cấu hình.
TOOLS = [*toolbox.READ_TOOLS, "get_instructions", "review_emails", "save_tasks", "update_task", "get_unscanned_messages",
         "classify_zalo_messages", "mark_messages_scanned", "save_hotline_cases", "update_hotline_case", "send_zalo_message",
         "claim_zalo_question", "record_zalo_reply", "get_zalo_replies", "save_schedule", "finish_schedule_run"]

_scan_lock = threading.Lock()


def event_reply(conversation: str, sender: str, sent_at: str, text: str) -> str:
    return (f"[SỰ KIỆN: tin_zalo] Hội thoại: {conversation}. Người gửi: {sender}. Lúc: {sent_at}. Nội dung: {text}\n"
            "Gọi get_instructions(event='tin_zalo') rồi làm theo.")


async def converse(provider: Provider, system: str, tools: dict[str, toolbox.Tool], text: str,
                   ctx: toolbox.Context) -> str:
    """Một lượt không có người ngồi trước màn hình: chạy tới khi có câu trả lời cuối cùng."""
    messages: list[dict] = [{"role": "user", "content": [{"type": "text", "text": text}]}]
    specs = [t.api() for t in tools.values()]
    for _ in range(MAX_STEPS):
        reply: Reply | None = None
        async for ev in provider.stream(system, specs, messages):
            if isinstance(ev, Reply):
                reply = ev
        if reply is None:
            raise ProviderError("Trợ lý không trả lời")
        if reply.stop_reason in engine.STOP_MESSAGES:
            raise ProviderError(engine.STOP_MESSAGES[reply.stop_reason])
        messages.append({"role": "assistant", "content": reply.content})
        calls = [b for b in reply.content if b.get("type") == "tool_use"]
        if reply.stop_reason == "pause_turn":
            continue
        if not calls:
            return "\n\n".join(b["text"] for b in reply.content if b.get("type") == "text").strip()
        results = []
        for c in calls:
            tool = tools.get(c["name"])
            problem = tool.check(c["input"]) if tool else f"Không có công cụ {c['name']}"
            res = toolbox.Result(problem, is_error=True) if problem or not tool else await toolbox.run(tool, c["input"], ctx)
            results.append(engine._result(c["id"], res.text(), res.is_error))
        messages.append({"role": "user", "content": results})
    raise ProviderError("Quá nhiều bước mà chưa xong")


async def _mcp_tools() -> dict[str, toolbox.Tool]:
    from ..mcp_tools import mcp

    found = {t.name: t for t in await mcp.list_tools()}
    return {n: toolbox.Tool(n, found[n].description or n, found[n].parameters, lambda a: "") for n in TOOLS}


async def _with_llm(text: str) -> None:
    out = await converse(engine.make_provider("anthropic"), tasks.ROUTINE_INSTRUCTIONS, await _mcp_tools(), text,
                         toolbox.Context("trợ lý"))
    log.info("Trợ lý tự động: %s", " ".join(out.split())[:300])


def _number(text: str, key: str) -> int:
    m = re.search(rf"{key}=(\d+)", text)
    if not m:
        raise ValueError(f"Sự kiện thiếu {key}")
    return int(m[1])


def _check_run(run_id: int) -> None:
    """LLM xong lượt mà quên báo kết thúc -> chốt lượt theo việc đã làm thật."""
    run = schedules.get_run(run_id)
    if not run or run["status"] not in ("pending", "fired"):
        return
    if not run["outbox_ids"]:
        raise ProviderError("Trợ lý kết thúc mà chưa gửi báo cáo")
    schedules.finish_run(run_id, "done", "Đã gửi báo cáo")


def handle(text: str) -> tuple[bool, str]:
    """Làm một sự kiện, chạy trong luồng nền. Trả (xong?, lỗi) để bên gọi tự thử lại."""
    kind = m[1] if (m := re.match(r"\[SỰ KIỆN: (\w+)\]", text)) else "tin_zalo"
    live = engine.provider_name() == "anthropic"
    try:
        if kind == "quet_viec":
            with _scan_lock:   # hai lượt quét cùng lúc sẽ tạo việc trùng
                asyncio.run(_with_llm(text)) if live else rules.scan()
        elif kind == "lich_dinh_ky":
            run_id = _number(text, "run_id")
            asyncio.run(_with_llm(text)) if live else rules.run_schedule(run_id)
            _check_run(run_id)
        elif kind == "viec_tro_ly":
            asyncio.run(_with_llm(text)) if live else rules.do_job(_number(text, "task_id"))
        elif live:
            asyncio.run(_with_llm(text))
        else:
            m = re.search(r"Hội thoại: (.+?)\. Người gửi: (.+?)\. Lúc: (\S+?)\. Nội dung: (.+?)(?:\nGọi get_instructions|$)",
                          text, re.S)
            if not m:
                raise ValueError("Không đọc được tin Zalo trong sự kiện")
            rules.answer_zalo(*m.groups())
        return True, ""
    except (ProviderError, ValueError, db.Conflict) as e:
        return False, str(e)
    except Exception as e:  # noqa: BLE001
        log.exception("Trợ lý tự động lỗi")
        return False, f"lỗi nội bộ: {type(e).__name__}"


def submit(text: str) -> None:
    """Làm nền, không chờ."""
    def work() -> None:
        ok, err = handle(text)
        if not ok:
            log.warning("Sự kiện không làm được: %s", err)

    threading.Thread(target=work, name="assistant-event", daemon=True).start()


def enabled() -> bool:
    return settings.assistant_automation or settings.demo


def install() -> bool:
    """Nhận sự kiện của máy chủ khi được bật và không cấu hình routine bên ngoài."""
    on = enabled() and not settings.routine_webhook_url
    tasks.set_runner(handle if on else None)
    return on
