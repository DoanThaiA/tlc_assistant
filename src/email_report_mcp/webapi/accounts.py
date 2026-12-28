"""Đăng nhập, tài khoản của tôi, quản lý người dùng."""

from __future__ import annotations

from typing import Any

import anyio
from starlette.requests import Request

from .. import db, users
from ..config import settings
from .core import (
    _add_fail, _body, _clear_fail, _client_ip, _err, _json, _run, _set_session, _too_many, api, API_USER,
    auth_enabled, COOKIE, current_user, NotFound,
)


@api(role="public")
async def login(request: Request) -> Any:
    data = await _body(request)
    if not auth_enabled():
        return {"ok": True}
    ip, username = _client_ip(request), users.clean_username(data.get("username"))
    if _too_many(ip, username):
        return _err(429, "too_many_attempts", "Sai quá nhiều lần, thử lại sau 10 phút")
    _add_fail(ip, username)
    user = await _run(users.authenticate, username, str(data.get("password") or ""))
    if not user:
        await anyio.sleep(0.5)
        return _err(401, "invalid_login", "Sai tên đăng nhập hoặc mật khẩu")
    _clear_fail(ip, username)
    resp = _json({"ok": True, "role": user["role"]})
    _set_session(resp, request, user)
    return resp


@api(role="public")
async def logout(_: Request) -> Any:
    resp = _json({"ok": True})
    resp.delete_cookie(COOKIE, path="/")
    return resp


@api
async def me(request: Request) -> Any:
    user = current_user(request) or API_USER
    return {
        "authenticated": True,
        "auth_enabled": auth_enabled(),
        "username": user["username"],
        "name": user["name"],
        "role": user["role"],
        "can_change_password": user["id"] is not None,
        "mcp_path": settings.path,
        "today": db.today(),
        "timezone": settings.timezone.key,
        "work_days": settings.work_days,
        "company": settings.company,
        "demo": settings.demo,
    }


@api
async def account_password(request: Request) -> Any:
    """Tự đổi mật khẩu: các phiên đang mở ở nơi khác bị đăng xuất, phiên hiện tại giữ nguyên."""
    user = current_user(request) or API_USER
    if user["id"] is None:
        raise ValueError("Cần đăng nhập bằng tài khoản để đổi mật khẩu")
    data = await _body(request)
    ip = _client_ip(request)
    if _too_many(ip, user["username"]):
        return _err(429, "too_many_attempts", "Sai quá nhiều lần, thử lại sau 10 phút")
    _add_fail(ip, user["username"])
    try:
        fresh = await _run(users.change_password, user["id"], str(data.get("current_password") or ""),
                           data.get("new_password"))
    except users.WrongPassword as e:
        await anyio.sleep(0.5)
        return _err(400, "wrong_password", str(e))
    except ValueError:
        _clear_fail(ip, user["username"])
        raise
    _clear_fail(ip, user["username"])
    resp = _json({"ok": True})
    _set_session(resp, request, fresh)
    return resp


@api(role="admin")
async def users_list(_: Request) -> Any:
    return await _run(users.list_users)


@api(role="admin")
async def user_create(request: Request) -> Any:
    return _json(await _run(users.create_user, await _body(request)), 201)


@api(role="admin")
async def user_update(request: Request) -> Any:
    u = await _run(users.update_user, int(request.path_params["id"]), await _body(request))
    if not u:
        raise NotFound("Không tìm thấy tài khoản")
    return u


@api(role="admin")
async def user_delete(request: Request) -> Any:
    uid = int(request.path_params["id"])
    if not await _run(users.delete_user, uid):
        raise NotFound("Không tìm thấy tài khoản")
    return {"deleted": 1, "id": uid}
