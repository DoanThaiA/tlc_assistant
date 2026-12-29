"""Nền chung của REST API: phiên đăng nhập, chống dò mật khẩu, decorator @api (quyền, lỗi -> JSON 4xx, chống CSRF)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from functools import partial, wraps
from typing import Any, Awaitable, Callable
from urllib.parse import quote

import anyio
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from .. import db, users
from ..config import settings


COOKIE = "erm_session"

SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


def auth_enabled() -> bool:
    return bool(settings.api_keys or settings.admin_password)


def _secret() -> bytes:
    if settings.session_secret:
        return settings.session_secret.encode()
    material = "erm-session|" + ",".join(sorted(settings.api_keys)) + "|" + settings.admin_password
    return hashlib.sha256(material.encode()).digest()


def _sign(payload: str) -> str:
    mac = hmac.new(_secret(), payload.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")


# Người gọi bằng API key (hoặc server không bật xác thực): quyền quản trị, không gắn với tài khoản nào
API_USER: dict[str, Any] = {"id": None, "username": "", "name": "API key", "role": "admin"}


def make_session(user: dict) -> str:
    exp = int(time.time()) + settings.session_hours * 3600
    payload = f"{exp}.{user['id']}.{user['version']}.{secrets.token_urlsafe(9)}"
    return f"{payload}.{_sign(payload)}"


def valid_session(token: str | None) -> dict | None:
    """Tài khoản của phiên, None nếu phiên sai / hết hạn / đã bị thu hồi."""
    if not token or token.count(".") != 4:
        return None
    payload, sig = token.rsplit(".", 1)
    if not hmac.compare_digest(sig.encode(), _sign(payload).encode()):
        return None
    exp, uid, version, _ = payload.split(".")
    return users.for_session(int(uid), int(version)) if int(exp) > time.time() else None


async def session_from_scope(scope: dict) -> dict | None:
    for k, v in scope.get("headers", []):
        if k == b"cookie":
            for part in v.decode("latin-1").split(";"):
                name, _, value = part.strip().partition("=")
                if name == COOKIE and value:
                    user = await anyio.to_thread.run_sync(valid_session, value)
                    if user:
                        return user
    return None


def current_user(request: Request) -> dict | None:
    user = request.scope.get("erm_user")
    return user if user or auth_enabled() else API_USER


def _set_session(resp: Response, request: Request, user: dict) -> None:
    resp.set_cookie(COOKIE, make_session(user), max_age=settings.session_hours * 3600, path="/",
                    httponly=True, samesite="strict", secure=_is_https(request))


# Chặn dò mật khẩu trong 10 phút: tối đa 10 lần sai cho mỗi tên đăng nhập và 50 lần cho mỗi IP.
# Giới hạn theo IP không xoá khi đăng nhập đúng -> người có tài khoản cũng không dò được mật khẩu của người khác.
_FAILS: dict[str, list[float]] = {}

_MAX_FAILS, _MAX_FAILS_IP, _WINDOW = 10, 50, 600


def _client_ip(request: Request) -> str:
    # X-Real-IP do nginx đặt (client không giả được). Phần tử ĐẦU của X-Forwarded-For thì client tự ghi được
    # -> dùng phần tử CUỐI (do proxy gần nhất thêm vào) để chống lách giới hạn đăng nhập sai.
    real = request.headers.get("x-real-ip")
    if real:
        return real.strip()
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[-1].strip()
    return request.client.host if request.client else "?"


def _recent_fails(key: str) -> int:
    now = time.time()
    recent = [t for t in _FAILS.get(key, []) if now - t < _WINDOW]
    if recent:
        _FAILS[key] = recent
    else:
        _FAILS.pop(key, None)
    return len(recent)


def _fail_key(ip: str, username: str) -> str:
    return f"{ip}|{username[:64]}"


def _too_many(ip: str, username: str) -> bool:
    return _recent_fails(_fail_key(ip, username)) >= _MAX_FAILS or _recent_fails(ip) >= _MAX_FAILS_IP


def _add_fail(ip: str, username: str) -> None:
    # Ghi trước khi kiểm tra mật khẩu để nhiều yêu cầu song song không vượt được giới hạn
    for key in (ip, _fail_key(ip, username)):
        _FAILS.setdefault(key, []).append(time.time())


def _clear_fail(ip: str, username: str) -> None:
    _FAILS.pop(_fail_key(ip, username), None)
    if _FAILS.get(ip):
        _FAILS[ip].pop()  # bỏ lượt vừa ghi của chính lần đăng nhập đúng này


def _is_https(request: Request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https"


class NotFound(Exception):
    pass


def _json(data: Any, status: int = 200) -> JSONResponse:
    return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})


def attachment(name: str, media_type: str, data: bytes) -> Response:
    """File tải về, tên có dấu tiếng Việt."""
    return Response(data, media_type=media_type, headers={
        **SECURITY_HEADERS, "Cache-Control": "no-store", "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}"})


def _err(status: int, code: str, message: str) -> JSONResponse:
    return _json({"error": code, "message": message}, status)


def api(fn: Callable[[Request], Awaitable[Any]] | None = None, *, role: str = "user") -> Any:
    """Bọc handler: kiểm tra quyền, chuyển lỗi thành JSON 4xx, chặn POST/PUT không phải JSON (chống CSRF).

    role: "user" (mặc định, mọi tài khoản đã đăng nhập) | "admin" | "public" (không cần đăng nhập).
    """
    if fn is None:
        return partial(api, role=role)

    @wraps(fn)
    async def wrapper(request: Request) -> Response:
        if role != "public":
            user = current_user(request)
            if not user:
                return _err(401, "unauthorized", "Cần đăng nhập")
            if role == "admin" and user["role"] != "admin":
                return _err(403, "forbidden", "Chỉ quản trị viên mới có quyền này")
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            ctype = request.headers.get("content-type", "")
            if request.method != "DELETE" and not ctype.startswith("application/json"):
                return _err(415, "unsupported_media_type", "Body phải là JSON (Content-Type: application/json)")
        try:
            result = await fn(request)
        except NotFound as e:
            return _err(404, "not_found", str(e) or "Không tìm thấy")
        except db.Conflict as e:
            return _err(409, "conflict", str(e))
        except (ValueError, TypeError) as e:
            return _err(400, "bad_request", str(e))
        if isinstance(result, Response):
            return result
        return _json(result)

    return wrapper


ceo_api = api(role="admin")   # trang riêng của CEO: chỉ tài khoản quản trị


async def _body(request: Request) -> dict[str, Any]:
    try:
        data = await request.json()
    except Exception as e:  # noqa: BLE001
        raise ValueError("JSON không hợp lệ") from e
    if not isinstance(data, dict):
        raise ValueError("Body phải là object JSON")
    return data


def _q(request: Request, name: str) -> str | None:
    v = request.query_params.get(name)
    return v.strip() if v and v.strip() else None


def _int(request: Request, name: str, default: int) -> int:
    v = request.query_params.get(name)
    try:
        return int(v) if v not in (None, "") else default
    except ValueError as e:
        raise ValueError(f"{name} phải là số") from e


def _run(fn: Callable[..., Any], *args: Any) -> Awaitable[Any]:
    return anyio.to_thread.run_sync(lambda: fn(*args))


async def _report_id(request: Request) -> int:
    return int(request.path_params["id"])


def _flag(request: Request, name: str) -> bool:
    return (request.query_params.get(name) or "").lower() in ("1", "true", "yes", "on")


def _actor(request: Request) -> str:
    u = current_user(request) or {}
    return u.get("name") or u.get("username") or "quản trị"


def _optbool(request: Request, name: str) -> bool | None:
    v = (request.query_params.get(name) or "").lower()
    return True if v in ("1", "true") else False if v in ("0", "false") else None
