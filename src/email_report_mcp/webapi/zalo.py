"""Zalo: nhật ký trả lời, hội thoại, tin nhắn, quy tắc."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from starlette.requests import Request

from .. import db, zalo
from .core import _body, _flag, _int, _json, _q, _run, api, NotFound


@api
async def replies_list(request: Request) -> Any:
    return await _run(lambda: zalo.admin_replies(
        _int(request, "conversation_id", 0) or None, _q(request, "status"), _q(request, "q"),
        _q(request, "date_from"), _q(request, "date_to"), _q(request, "asker"),
        _int(request, "limit", 50), _int(request, "offset", 0)))


@api
async def replies_stats(request: Request) -> Any:
    today = date.fromisoformat(db.today())
    df = _q(request, "date_from") or (today - timedelta(days=13)).isoformat()
    dt = _q(request, "date_to") or today.isoformat()
    return await _run(zalo.reply_stats, df, dt)


@api
async def reply_get(request: Request) -> Any:
    r = await _run(zalo.reply_detail, int(request.path_params["id"]))
    if not r:
        raise NotFound("Không tìm thấy câu hỏi")
    return r


@api
async def zalo_conversations(_: Request) -> Any:
    return {"conversations": await _run(zalo.admin_conversations)}


@api
async def zalo_conversation_create(request: Request) -> Any:
    return _json(await _run(zalo.admin_create_conversation, await _body(request)), 201)


@api
async def zalo_conversation_update(request: Request) -> Any:
    c = await _run(zalo.admin_update_conversation, int(request.path_params["id"]), await _body(request))
    if not c:
        raise NotFound("Không tìm thấy hội thoại")
    return c


@api
async def zalo_conversation_delete(request: Request) -> Any:
    r = await _run(zalo.admin_delete_conversation, int(request.path_params["id"]))
    if not r:
        raise NotFound("Không tìm thấy hội thoại")
    return r


@api
async def zalo_messages_list(request: Request) -> Any:
    return await _run(lambda: zalo.admin_messages(
        _int(request, "conversation_id", 0) or None, _q(request, "q"), _q(request, "sender"),
        _q(request, "category"), _flag(request, "important"), _q(request, "date_from"), _q(request, "date_to"),
        _flag(request, "has_images"), _int(request, "limit", 50), _int(request, "offset", 0)))


@api
async def zalo_messages_stats(request: Request) -> Any:
    today = date.fromisoformat(db.today())
    df = _q(request, "date_from") or (today - timedelta(days=13)).isoformat()
    dt = _q(request, "date_to") or today.isoformat()
    return await _run(zalo.admin_message_stats, df, dt, _int(request, "conversation_id", 0) or None)


@api
async def zalo_message_get(request: Request) -> Any:
    m = await _run(zalo.admin_message_detail, int(request.path_params["id"]))
    if not m:
        raise NotFound("Không tìm thấy tin nhắn")
    return m


@api
async def zalo_message_update(request: Request) -> Any:
    m = await _run(zalo.admin_update_message, int(request.path_params["id"]), await _body(request))
    if not m:
        raise NotFound("Không tìm thấy tin nhắn")
    return m


@api
async def zalo_messages_delete(request: Request) -> Any:
    ids = (await _body(request)).get("ids")
    if not isinstance(ids, list) or not ids or not all(isinstance(i, int) for i in ids):
        raise ValueError("ids phải là danh sách mã tin nhắn")
    return {"deleted": await _run(zalo.delete_messages, ids[:500])}


@api
async def zalo_rules_get(_: Request) -> Any:
    return {"rules": await _run(zalo.rules), "default_rules": zalo.DEFAULT_ZALO_RULES}


@api
async def zalo_rules_put(request: Request) -> Any:
    rules = (await _body(request)).get("rules")
    if not isinstance(rules, str) or not rules.strip():
        raise ValueError("Quy tắc Zalo không được để trống")
    res = await _run(zalo.save_rules, rules, "replace")
    return {"rules": res["rules"], "default_rules": zalo.DEFAULT_ZALO_RULES}
