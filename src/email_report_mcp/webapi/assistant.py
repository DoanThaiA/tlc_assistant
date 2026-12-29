"""Trợ lý AI trên trang web: hội thoại, luồng trả lời trực tiếp (SSE), thẻ chờ duyệt; Bàn điều hành và số liệu."""

from __future__ import annotations

import json
from typing import Any, AsyncIterator

from starlette.requests import Request
from starlette.responses import StreamingResponse

from .. import export, metrics
from ..assistant import automation, brief, engine, store
from .core import _actor, _body, _err, _int, _q, _run, api, attachment, ceo_api, current_user, NotFound, SECURITY_HEADERS


def _user_id(request: Request) -> int | None:
    return (current_user(request) or {}).get("id")


def _private(request: Request) -> bool:
    """Trợ lý được đưa dữ liệu riêng của CEO cho người này không."""
    return (current_user(request) or {}).get("role") == "admin"


async def _thread(request: Request) -> dict:
    t = await _run(store.thread, int(request.path_params["id"]), _user_id(request))
    if not t:
        raise NotFound("Không tìm thấy hội thoại")
    return t


@api
async def status(_: Request) -> Any:
    return await _run(engine.status)


@api
async def threads(request: Request) -> Any:
    rows = await _run(store.list_threads, _user_id(request), _q(request, "q"), min(_int(request, "limit", 60), 200))
    return {"threads": [t | {"running": engine.current(t["id"]) is not None} for t in rows]}


@api
async def thread_get(request: Request) -> Any:
    t = await _thread(request)
    return {"thread": t, "items": await _run(store.items, t["id"]), "running": engine.current(t["id"]) is not None}


@api
async def thread_update(request: Request) -> Any:
    t = await _thread(request)
    return await _run(store.update_thread, t["id"], _user_id(request), await _body(request))


@api
async def thread_delete(request: Request) -> Any:
    t = await _thread(request)
    await engine.stop(t["id"])
    return {"deleted": await _run(store.delete_thread, t["id"], _user_id(request))}


@api
async def ask(request: Request) -> Any:
    data = await _body(request)
    tid = data.get("thread_id")
    thread, _ = await engine.ask(_user_id(request), _actor(request), str(data.get("text") or ""),
                                 int(tid) if tid is not None else None, private=_private(request))
    return {"thread": thread}


@api
async def stream(request: Request) -> Any:
    """Sự kiện của lượt đang chạy, từ đầu lượt (vào lại giữa chừng vẫn đủ). Không có lượt nào -> chỉ có 'done'."""
    t = await _thread(request)
    turn = engine.current(t["id"])

    async def events() -> AsyncIterator[str]:
        if turn is None:
            yield 'data: {"type": "done"}\n\n'
            return
        async for e in turn.watch():
            yield f"data: {json.dumps(e, ensure_ascii=False)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={**SECURITY_HEADERS, "Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@api
async def decide(request: Request) -> Any:
    t = await _thread(request)
    data = await _body(request)
    edits = data.get("edits")
    turn = await engine.decide(t, _actor(request), int(data["item_id"]), data.get("approve") is True,
                               edits if isinstance(edits, dict) else None, private=_private(request))
    return {"running": turn is not None, "item": await _run(store.item, int(data["item_id"]), t["id"])}


@api
async def stop(request: Request) -> Any:
    return {"stopped": await engine.stop((await _thread(request))["id"])}


@api
async def export_text(request: Request) -> Any:
    """Văn bản trợ lý soạn (người dùng có thể đã sửa) thành Word / PDF. Không lưu lại gì."""
    d = await _body(request)
    return attachment(*await _run(export.render, str(d.get("format") or "docx"), d.get("title"), d.get("text")))


@ceo_api
async def dashboard(_: Request) -> Any:
    return await _run(brief.build)


@ceo_api
async def metric_series(request: Request) -> Any:
    return await _run(metrics.series, _q(request, "code") or "doanh_thu", _int(request, "days", metrics.PERIOD))


@api(role="admin")
async def event(request: Request) -> Any:
    """Nhận sự kiện từ Chrome extension Zalo thay cho routine Claude: cùng body {"text": ...}, xác thực bằng API key."""
    text = str((await _body(request)).get("text") or "").strip()
    if not text:
        raise ValueError("Thiếu text")
    if not automation.enabled():
        return _err(409, "automation_off", "Trợ lý tự động đang tắt: đặt ASSISTANT_AUTOMATION=1 trên máy chủ")
    automation.submit(text)
    return {"ok": True, "provider": engine.provider_name()}


ROUTES: list = [
    ("GET", "/api/dashboard", dashboard),
    ("GET", "/api/metrics/series", metric_series),
    ("GET", "/api/assistant/status", status),
    ("GET", "/api/assistant/threads", threads),
    ("POST", "/api/assistant/ask", ask),
    ("POST", "/api/assistant/export", export_text),
    ("POST", "/api/assistant/event", event),
    ("GET", "/api/assistant/threads/{id:int}", thread_get),
    ("PUT", "/api/assistant/threads/{id:int}", thread_update),
    ("DELETE", "/api/assistant/threads/{id:int}", thread_delete),
    ("GET", "/api/assistant/threads/{id:int}/stream", stream),
    ("POST", "/api/assistant/threads/{id:int}/decide", decide),
    ("POST", "/api/assistant/threads/{id:int}/stop", stop),
]
