"""Vòng lặp trợ lý: gửi hội thoại cho LLM -> chạy công cụ -> gửi kết quả -> ... cho tới khi có câu trả lời.

Một LƯỢT (Turn) chạy nền độc lập với trình duyệt: đóng tab rồi mở lại vẫn thấy tiếp, nhiều tab xem cùng lúc được. Công cụ
cần duyệt thì lượt dừng, ghi trạng thái xuống CSDL và chạy tiếp khi người dùng bấm (kể cả sau khi khởi động lại máy chủ).
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, AsyncIterator

import anyio

from ..config import settings
from . import prompt, store, toolbox
from .provider import Provider, ProviderError, Reply, Status, TextDelta

log = logging.getLogger("email_report_mcp.assistant")

MAX_STEPS = 24            # số lần gọi LLM tối đa trong một lượt
MAX_QUESTION = 8_000
STOP_MESSAGES = {
    "max_tokens": "Câu trả lời quá dài nên bị dừng giữa chừng. Hãy hỏi hẹp hơn.",
    "refusal": "Trợ lý từ chối trả lời yêu cầu này vì lý do an toàn.",
    "model_context_window_exceeded": "Hội thoại quá dài. Mở hội thoại mới để hỏi tiếp.",
    "schema_enforcement_failed": "Trợ lý trả dữ liệu sai định dạng. Thử hỏi lại.",
}


# --- Chọn bộ não ------------------------------------------------------------------------------------------------------------
def provider_name() -> str:
    from .claude import has_credentials

    if settings.llm_provider == "offline":
        return "offline"
    if settings.llm_provider == "anthropic" or has_credentials():
        return "anthropic"
    return "offline"


def make_provider(name: str, model: str | None = None) -> Provider:
    if name == "anthropic":
        from .claude import ClaudeProvider

        return ClaudeProvider(model)
    from .offline import OfflineProvider

    return OfflineProvider()


def status() -> dict:
    name = provider_name()
    return {"provider": name, "live": name == "anthropic",
            "model": settings.llm_model if name == "anthropic" else "Mô phỏng", "effort": settings.llm_effort,
            "automation": settings.assistant_automation or settings.demo}


# --- Lượt đang chạy ---------------------------------------------------------------------------------------------------------
class Turn:
    """Các sự kiện của một lượt; người xem vào sau vẫn nhận đủ từ đầu."""

    def __init__(self, thread_id: int):
        self.thread_id = thread_id
        self.events: list[dict] = []
        self.done = False
        self.task: asyncio.Task | None = None
        self._news = asyncio.Condition()

    async def emit(self, type_: str, **data: Any) -> None:
        async with self._news:
            self.events.append({"type": type_, **data})
            self._news.notify_all()

    async def close(self) -> None:
        async with self._news:
            self.done = True
            self._news.notify_all()

    async def watch(self) -> AsyncIterator[dict]:
        i = 0
        while True:
            async with self._news:
                await self._news.wait_for(lambda: i < len(self.events) or self.done)
                batch, finished = self.events[i:], self.done
                i = len(self.events)
            for e in batch:
                yield e
            if finished and i == len(self.events):
                return


_turns: dict[int, Turn] = {}


def current(thread_id: int) -> Turn | None:
    t = _turns.get(thread_id)
    return t if t and not t.done else None


def _launch(thread: dict, ctx: toolbox.Context) -> Turn:
    turn = Turn(thread["id"])
    _turns[thread["id"]] = turn
    turn.task = asyncio.create_task(_guard(turn, thread, ctx), name=f"chat-{thread['id']}")
    return turn


async def _db(fn: Any, *args: Any) -> Any:
    return await anyio.to_thread.run_sync(lambda: fn(*args))


async def _add(turn: Turn, kind: str, **data: Any) -> dict:
    item = await _db(store.add_item, turn.thread_id, kind, data)
    await turn.emit("item", item=item)
    return item


async def _guard(turn: Turn, thread: dict, ctx: toolbox.Context) -> None:
    try:
        await _loop(turn, thread, ctx)
    except asyncio.CancelledError:
        await _add(turn, "error", text="Đã dừng theo yêu cầu.", stopped=True)
    except ProviderError as e:
        await _add(turn, "error", text=str(e))
    except Exception:  # noqa: BLE001
        log.exception("Lượt trợ lý lỗi (hội thoại %s)", turn.thread_id)
        await _add(turn, "error", text="Trợ lý gặp lỗi nội bộ. Thử hỏi lại; nếu vẫn lỗi hãy xem nhật ký máy chủ.")
    finally:
        await turn.emit("done")
        await turn.close()


async def _loop(turn: Turn, thread: dict, ctx: toolbox.Context) -> None:
    provider = make_provider(thread["provider"], thread["model"])
    tools = await toolbox.tools()
    api_tools = [t.api() for t in tools.values() if ctx.private or not t.private]
    # Tài khoản thường: dựng lại chỉ dẫn, hội thoại mở từ trước có thể còn lưu lời CEO dặn
    system = await _db(store.system_prompt, thread["id"]) if ctx.private else await _db(prompt.build, False)
    for _ in range(MAX_STEPS):
        reply: Reply | None = None
        await turn.emit("thinking")
        async for ev in provider.stream(system, api_tools, await _db(store.messages, thread["id"])):
            if isinstance(ev, TextDelta):
                await turn.emit("delta", text=ev.text)
            elif isinstance(ev, Status):
                await turn.emit("status", text=ev.text)
            else:
                reply = ev
        if reply is None:
            raise ProviderError("Trợ lý không trả lời. Thử hỏi lại.")
        calls = [b for b in reply.content if b.get("type") == "tool_use"]
        if reply.stop_reason in STOP_MESSAGES:   # không chạy công cụ của câu trả lời dở dang
            if reply.stop_reason == "max_tokens":
                await _show_text(turn, reply)
            await _add(turn, "error", text=STOP_MESSAGES[reply.stop_reason])
            return
        await _db(store.add_message, thread["id"], "assistant", reply.content)
        await _show_text(turn, reply)
        if reply.stop_reason == "pause_turn":
            continue
        if not calls:
            return
        results = await _run_calls(turn, tools, calls, ctx)
        if any("item" in r for r in results.values()):
            await _db(store.save_pending, thread["id"], results)
            return
        await _db(store.add_message, thread["id"], "user", list(results.values()))
    await _add(turn, "error", text="Đã tra cứu quá nhiều bước mà chưa xong. Hãy hỏi cụ thể hơn.")


async def _show_text(turn: Turn, reply: Reply) -> None:
    for b in reply.content:
        if b.get("type") == "text" and b["text"].strip():
            await _add(turn, "text", text=b["text"])


def _result(call_id: str, text: str, is_error: bool = False) -> dict:
    r: dict[str, Any] = {"type": "tool_result", "tool_use_id": call_id, "content": text}
    return r | {"is_error": True} if is_error else r


async def _run_calls(turn: Turn, tools: dict[str, toolbox.Tool], calls: list[dict],
                     ctx: toolbox.Context) -> dict[str, dict]:
    """Chạy các công cụ LLM yêu cầu. Công cụ cần duyệt -> {"item": id thẻ} thay cho kết quả."""
    results: dict[str, dict] = {}

    async def one(call: dict) -> None:
        tool, args, cid = tools.get(call["name"]), call.get("input"), call["id"]
        problem = (f"Không có công cụ {call['name']}" if tool is None else toolbox.PRIVATE if tool.private and not ctx.private
                   else tool.check(args))
        if problem or tool is None:
            results[cid] = _result(cid, problem or "", True)
            return
        if tool.confirm:
            try:
                view = await _db(tool.preview, args)
            except (ValueError, KeyError, TypeError) as e:
                results[cid] = _result(cid, str(e), True)
                return
            item = await _add(turn, "action", tool=tool.name, call=cid, input=args, view=view, status="pending",
                              editable=list(tool.editable))
            results[cid] = {"item": item["id"]}
            return
        step = await _add(turn, "step", tool=tool.name, label=tool.label(args), status="running")
        res = await toolbox.run(tool, args, ctx)
        step = await _db(lambda: store.update_item(step["id"], status="failed" if res.is_error else "done",
                                                   note=res.text()[:300] if res.is_error else None))
        await turn.emit("item", item=step)
        if res.card and not res.is_error:
            await _add(turn, "card", card=res.card)
        results[cid] = _result(cid, res.text(), res.is_error)

    waits = [c for c in calls if (t := tools.get(c["name"])) and t.confirm]
    async with anyio.create_task_group() as group:   # tra cứu thì chạy cùng lúc
        for call in calls:
            if call not in waits:
                group.start_soon(one, call)
    for call in waits:                               # thẻ chờ duyệt hiện đúng thứ tự LLM gọi
        await one(call)
    return {c["id"]: results[c["id"]] for c in calls}   # giữ thứ tự LLM gọi


# --- Người dùng nhắn / duyệt / dừng ------------------------------------------------------------------------------------------
def _unanswered(thread_id: int) -> list[dict]:
    """Kết quả cho các công cụ LLM đã gọi mà chưa có kết quả (người dùng nhắn tiếp thay vì duyệt, bấm dừng, máy chủ tắt
    giữa chừng): API bắt buộc mỗi tool_use phải có tool_result ngay sau."""
    msgs = store.messages(thread_id)
    if not msgs or msgs[-1]["role"] != "assistant":
        return []
    waiting = store.pending(thread_id) or {}
    out = []
    for b in msgs[-1]["content"]:
        if b.get("type") != "tool_use":
            continue
        r = waiting.get(b["id"], {})
        if "item" in r:
            store.update_item(r["item"], status="skipped")
            out.append(_result(b["id"], "Người dùng chưa duyệt hành động này và nhắn tiếp. Không tự làm lại."))
        else:
            out.append(r or _result(b["id"], "Bị dừng giữa chừng, chưa có kết quả", True))
    store.save_pending(thread_id, None)
    return out


async def ask(user_id: int | None, actor: str, text: str, thread_id: int | None = None, *, private: bool) -> tuple[dict, Turn]:
    """private: người hỏi được xem dữ liệu riêng của CEO (tài khoản quản trị)."""
    text = text.strip()
    if not text:
        raise ValueError("Câu hỏi trống")
    if len(text) > MAX_QUESTION:
        raise ValueError(f"Câu hỏi quá dài (tối đa {MAX_QUESTION} ký tự)")
    if thread_id:
        thread = await _db(store.thread, thread_id, user_id)
        if not thread:
            raise ValueError("Không tìm thấy hội thoại")
    else:
        name = await _db(provider_name)
        title = " ".join(text.split())
        thread = await _db(store.create_thread, user_id, title if len(title) <= 70 else title[:69] + "…", name,
                           settings.llm_model if name == "anthropic" else "offline", await _db(prompt.build, private))
    def record() -> None:
        content = _unanswered(thread["id"])
        content.append({"type": "text", "text": f"{prompt.context_line(actor)}\n{text}"})
        store.add_message(thread["id"], "user", content)
        store.add_item(thread["id"], "user", {"text": text})

    async with _lock(thread["id"]):
        if current(thread["id"]):
            raise ValueError("Trợ lý đang trả lời, đợi xong hoặc bấm dừng trước")
        await _db(record)
        return thread, _launch(thread, toolbox.Context(actor, private=private))


async def decide(thread: dict, actor: str, item_id: int, approve: bool, edits: dict | None = None, *,
                 private: bool) -> Turn | None:
    """Người dùng duyệt / bỏ qua một thẻ. Đủ mọi thẻ của lượt thì trợ lý chạy tiếp (trả về Turn)."""
    tid = thread["id"]
    async with _lock(tid):   # bấm hai lần / hai tab: chỉ lần đầu có tác dụng
        waiting = await _db(store.pending, tid) or {}
        call_id = next((k for k, r in waiting.items() if r.get("item") == item_id), None)
        item = await _db(store.item, item_id, tid)
        if not call_id or not item or item["status"] != "pending":
            raise ValueError("Hành động này đã được xử lý")
        ctx = toolbox.Context(actor, private=private)
        if approve:
            waiting[call_id] = await _approve(item, call_id, edits or {}, ctx)
        else:
            await _db(lambda: store.update_item(item_id, status="rejected"))
            waiting[call_id] = _result(call_id, "Người dùng bấm Bỏ qua, không thực hiện hành động này.")
        if any("item" in r for r in waiting.values()):
            await _db(store.save_pending, tid, waiting)
            return None
        await _db(store.add_message, tid, "user", list(waiting.values()))
        await _db(store.save_pending, tid, None)
        return _launch(thread, ctx)


async def _approve(item: dict, call_id: str, edits: dict, ctx: toolbox.Context) -> dict:
    tool = (await toolbox.tools())[item["tool"]]
    changed = {k: str(v).strip() for k, v in edits.items()
               if k in tool.editable and str(v).strip() != item["input"].get(k)}
    if any(not v for v in changed.values()):
        raise ValueError("Nội dung không được để trống")
    args = item["input"] | changed
    res = await toolbox.run(tool, args, ctx)
    view = await _db(tool.preview, args) if changed and tool.preview else item["view"]
    await _db(lambda: store.update_item(item["id"], status="failed" if res.is_error else "done", view=view,
                                        note=res.text()[:300] if res.is_error else None))
    edited = f"Người dùng đã sửa trước khi duyệt: {json.dumps(changed, ensure_ascii=False)}\n" if changed else ""
    return _result(call_id, "Người dùng đã duyệt.\n" + edited + res.text(), res.is_error)


_locks: dict[int, asyncio.Lock] = {}


def _lock(thread_id: int) -> asyncio.Lock:
    return _locks.setdefault(thread_id, asyncio.Lock())


async def stop(thread_id: int) -> bool:
    turn = current(thread_id)
    if not turn or not turn.task:
        return False
    turn.task.cancel()
    return True
