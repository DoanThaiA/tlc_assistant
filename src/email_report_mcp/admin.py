"""Trang quản trị: giao diện web ở "/" + REST API ở "/api/*" (xem, thêm, sửa, xoá dữ liệu).

Đăng nhập bằng tên đăng nhập + mật khẩu (xem users.py) -> cookie phiên ký HMAC, HttpOnly, SameSite=Strict.
Các API cũng nhận API key như MCP (header Bearer / X-API-Key) để gọi từ script, với quyền quản trị.

Phân quyền: mọi tài khoản đã đăng nhập có quyền như nhau, riêng quản lý tài khoản (/api/users) và sửa hướng dẫn
sử dụng chỉ admin: @api(role="admin").
"""

from __future__ import annotations

import base64
import csv
import hashlib
import hmac
import io
import secrets
import time
from datetime import date, timedelta
from functools import partial, wraps
from importlib import resources
from typing import Any, Awaitable, Callable

import anyio
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from . import db, guide, ingest, schedules, tasks, users, zalo
from .config import settings

COOKIE = "erm_session"
ASSETS = {
    "app.js": "text/javascript; charset=utf-8",
    "app.css": "text/css; charset=utf-8",
}
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


# ---------------------------------------------------------------------------
# Phiên đăng nhập
# ---------------------------------------------------------------------------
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


# ---------------------------------------------------------------------------
# Tiện ích API
# ---------------------------------------------------------------------------
class NotFound(Exception):
    pass


def _json(data: Any, status: int = 200) -> JSONResponse:
    return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})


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


# ---------------------------------------------------------------------------
# Giao diện
# ---------------------------------------------------------------------------
def _asset(name: str) -> bytes:
    return resources.files(__package__).joinpath("web", name).read_bytes()


def _index_html() -> bytes:
    """index.html với ?v=<hash> cho từng asset để trình duyệt luôn lấy bản mới sau khi cập nhật."""
    html = _asset("index.html").decode()
    for name in ASSETS:
        ver = hashlib.sha256(_asset(name)).hexdigest()[:10]
        html = html.replace(f"/assets/{name}\"", f"/assets/{name}?v={ver}\"")
    return html.encode()


async def index(_: Request) -> Response:
    return Response(_index_html(), media_type="text/html; charset=utf-8",
                    headers={**SECURITY_HEADERS, "Cache-Control": "no-cache"})


async def asset(request: Request) -> Response:
    name = request.path_params["name"]
    if name not in ASSETS:
        return Response("Not found", status_code=404)
    cache = "public, max-age=31536000, immutable" if "v" in request.query_params else "no-cache"
    return Response(_asset(name), media_type=ASSETS[name], headers={**SECURITY_HEADERS, "Cache-Control": cache})


# ---------------------------------------------------------------------------
# Đăng nhập
# ---------------------------------------------------------------------------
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


# ---------------------------------------------------------------------------
# Tài khoản người dùng (admin)
# ---------------------------------------------------------------------------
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


# ---------------------------------------------------------------------------
# Hướng dẫn sử dụng (chỉ hiện sau khi đăng nhập, nội dung theo vai trò)
# ---------------------------------------------------------------------------
@api
async def guide_get(request: Request) -> Any:
    return await _run(guide.content, (current_user(request) or API_USER)["role"])


@api(role="admin")
async def guide_edit(_: Request) -> Any:
    return await _run(guide.editable)


@api(role="admin")
async def guide_put(request: Request) -> Any:
    return await _run(guide.save, await _body(request))


@api(role="admin")
async def guide_reset(_: Request) -> Any:
    return await _run(guide.reset)


@api(role="admin")
async def guide_preview(request: Request) -> Any:
    return {"blocks": await _run(guide.preview, (await _body(request)).get("text"))}


@api(role="admin")
async def guide_image_add(request: Request) -> Any:
    return _json(await _run(guide.add_image, (await _body(request)).get("data")), 201)


@api(role="admin")
async def guide_info_put(request: Request) -> Any:
    return {"info": await _run(guide.save_info, await _body(request))}


@api
async def guide_image(request: Request) -> Any:
    data = await _run(guide.image, request.path_params["name"], (current_user(request) or API_USER)["role"])
    if data is None:
        raise NotFound("Không có ảnh này")
    return Response(data, media_type="image/webp",
                    headers={**SECURITY_HEADERS, "Cache-Control": "private, max-age=3600"})


# ---------------------------------------------------------------------------
# Tổng quan / thống kê
# ---------------------------------------------------------------------------
@api
async def overview(_: Request) -> Any:
    def work() -> dict:
        from . import ocr

        cp = db.checkpoint()
        return {"today": db.today(), **db.overview(), "latest_sent_at": cp["latest_sent_at"], "ocr": ocr.status(),
                "zalo": zalo.summary(),
                "recent_imports": cp["recent_imports"], "sources": db.sources(),
                "category_list": db.categories()}
    return await _run(work)


@api
async def submissions(request: Request) -> Any:
    return await _run(db.submission_status, _q(request, "date") or db.today())


@api
async def stats(request: Request) -> Any:
    today = date.fromisoformat(db.today())
    df = _q(request, "date_from") or (today - timedelta(days=13)).isoformat()
    dt = _q(request, "date_to") or today.isoformat()
    return await _run(db.stats, df, dt)


@api
async def imports(request: Request) -> Any:
    return await _run(db.list_imports, _int(request, "limit", 50), _int(request, "offset", 0))


# ---------------------------------------------------------------------------
# Báo cáo
# ---------------------------------------------------------------------------
@api
async def reports_list(request: Request) -> Any:
    return await _run(lambda: db.list_reports(
        _q(request, "date_from"), _q(request, "date_to"), _q(request, "employee"),
        _int(request, "limit", 50), _int(request, "offset", 0), _q(request, "q"), _q(request, "source"),
        status=_q(request, "status") or "kept", category=_q(request, "category"), tag=_q(request, "tag"),
        order=_q(request, "order") or ("oldest" if _q(request, "status") == "pending" else "newest"),
    ))


@api
async def report_create(request: Request) -> Any:
    data = await _body(request)
    if not (data.get("body") or data.get("body_text") or "").strip():
        raise ValueError("Nội dung báo cáo không được để trống")
    item = {**data, "body": data.get("body") or data.get("body_text")}

    def work() -> dict:
        r = ingest.normalize(item, (data.get("source") or "manual").strip() or "manual")
        r["status"] = "kept"
        if r.get("category") and r["category"] not in {c["code"] for c in db.categories()}:
            raise ValueError(f"Nhóm '{r['category']}' không có trong danh mục")
        new_id = db.insert_report(r)
        if not new_id:
            raise db.Conflict(f"Báo cáo đã tồn tại (id={db.find_by_message_id(r['message_id'])})")
        return db.get_report(new_id)  # type: ignore[return-value]

    return _json(await _run(work), 201)


async def _report_id(request: Request) -> int:
    return int(request.path_params["id"])


@api
async def report_get(request: Request) -> Any:
    r = await _run(db.get_report, await _report_id(request))
    if not r:
        raise NotFound("Không tìm thấy báo cáo")
    return r


@api
async def report_update(request: Request) -> Any:
    data = await _body(request)
    if "body" in data and "body_text" not in data:
        data["body_text"] = data["body"]
    if data.get("sent_at"):
        data["sent_at"] = ingest.parse_sent_at(str(data["sent_at"])).isoformat(timespec="seconds")
    r = await _run(db.update_report, await _report_id(request), data)
    if not r:
        raise NotFound("Không tìm thấy báo cáo")
    return r


@api
async def report_delete(request: Request) -> Any:
    rid = await _report_id(request)
    if not await _run(db.delete_report, rid):
        raise NotFound("Không tìm thấy báo cáo")
    return {"deleted": 1, "id": rid}


@api
async def reports_bulk_delete(request: Request) -> Any:
    ids = (await _body(request)).get("ids")
    if not isinstance(ids, list) or not ids:
        raise ValueError("Cần danh sách ids")
    return {"deleted": await _run(db.delete_reports, ids)}


@api
async def reports_review(request: Request) -> Any:
    decisions = (await _body(request)).get("decisions")
    if not isinstance(decisions, list) or not decisions:
        raise ValueError("Cần danh sách decisions")
    if len(decisions) > 500:
        raise ValueError("Tối đa 500 email mỗi lần")
    return await _run(db.review, decisions)


@api
async def reports_purge(request: Request) -> Any:
    days = (await _body(request)).get("older_than_days", 30)
    if not isinstance(days, int) or days < 0:
        raise ValueError("older_than_days phải là số nguyên >= 0")
    return {"purged": await _run(db.purge_discarded, days), "older_than_days": days}


@api
async def report_thread(request: Request) -> Any:
    return await _run(lambda: db.thread(None, int(request.path_params["id"])))


@api
async def rules_get(_: Request) -> Any:
    return await _run(lambda: {"filter_rules": db.filter_rules(), "categories": db.categories(),
                               "default_rules": db.DEFAULT_RULES})


@api
async def rules_put(request: Request) -> Any:
    data = await _body(request)
    cats = data.get("categories")
    if cats is not None and not isinstance(cats, list):
        raise ValueError("categories phải là danh sách")
    return await _run(db.save_rules, data.get("filter_rules"), cats)


# ---------------------------------------------------------------------------
# Nhân viên
# ---------------------------------------------------------------------------
@api
async def employees_list(request: Request) -> Any:
    inactive = request.query_params.get("include_inactive", "1") not in ("0", "false")
    return await _run(db.admin_list_employees, _q(request, "q"), inactive)


@api
async def employee_create(request: Request) -> Any:
    return _json(await _run(db.create_employee, await _body(request)), 201)


@api
async def employee_get(request: Request) -> Any:
    e = await _run(db.get_employee, int(request.path_params["id"]))
    if not e:
        raise NotFound("Không tìm thấy nhân viên")
    return e


@api
async def employee_update(request: Request) -> Any:
    e = await _run(db.update_employee, int(request.path_params["id"]), await _body(request))
    if not e:
        raise NotFound("Không tìm thấy nhân viên")
    return e


@api
async def employee_delete(request: Request) -> Any:
    eid = int(request.path_params["id"])
    if not await _run(db.delete_employee, eid):
        raise NotFound("Không tìm thấy nhân viên")
    return {"deleted": 1, "id": eid}


@api
async def employees_import(request: Request) -> Any:
    """Nhập CSV: cột email,name,department (dòng tiêu đề tuỳ chọn)."""
    text = str((await _body(request)).get("csv") or "")
    if not text.strip():
        raise ValueError("CSV trống")

    def work() -> dict:
        rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
        if rows and rows[0] and rows[0][0].strip().lower() in ("email", "e-mail"):
            rows = rows[1:]
        ok, errors = 0, []
        for i, row in enumerate(rows, 1):
            if not row or not any(c.strip() for c in row):
                continue
            try:
                email, name = row[0].strip(), (row[1].strip() if len(row) > 1 else "")
                if not name:
                    raise ValueError("thiếu họ tên")
                db._clean_employee({"email": email, "name": name})
                db.upsert_employee(email, name, (row[2].strip() if len(row) > 2 else "") or None)
                ok += 1
            except Exception as e:  # noqa: BLE001
                errors.append({"line": i, "error": str(e)})
        return {"imported": ok, "errors": errors}

    return await _run(work)


# ---------------------------------------------------------------------------
# Lịch sử trả lời của trợ lý (Zalo)
# ---------------------------------------------------------------------------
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


def _flag(request: Request, name: str) -> bool:
    return (request.query_params.get(name) or "").lower() in ("1", "true", "yes", "on")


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


# ---------------------------------------------------------------------------
# Công việc & nhắc việc, hàng đợi gửi Zalo (outbox)
# ---------------------------------------------------------------------------
def _actor(request: Request) -> str:
    u = current_user(request) or {}
    return u.get("name") or u.get("username") or "quản trị"


def _optbool(request: Request, name: str) -> bool | None:
    v = (request.query_params.get(name) or "").lower()
    return True if v in ("1", "true") else False if v in ("0", "false") else None


@api
async def tasks_list(request: Request) -> Any:
    res = await _run(lambda: tasks.list_tasks(
        _q(request, "status") or "active", _q(request, "type"), _q(request, "assignee"), None, _q(request, "q"),
        _q(request, "due_from"), _q(request, "due_to"), _optbool(request, "needs_confirm"), _q(request, "source"),
        _int(request, "limit", 50), _int(request, "offset", 0), _int(request, "conversation_id", 0) or None, False))
    res["stats"] = await _run(tasks.admin_stats)
    return res


@api
async def task_create(request: Request) -> Any:
    data = await _body(request)
    data["source"] = "admin"
    res = await _run(tasks.save_tasks, [data], _actor(request))
    if res["errors"]:
        raise ValueError(res["errors"][0]["error"])
    if res["duplicates"]:
        raise db.Conflict(f"Đã có việc #{res['duplicates'][0]['task_id']} giống hệt đang mở")
    return _json(await _run(tasks.get_task, res["created"][0]["id"]), 201)


@api
async def task_get(request: Request) -> Any:
    t = await _run(tasks.get_task, int(request.path_params["id"]))
    if not t:
        raise NotFound("Không tìm thấy việc")
    return t


@api
async def task_update(request: Request) -> Any:
    tid = int(request.path_params["id"])
    if not await _run(tasks.get_task, tid):
        raise NotFound("Không tìm thấy việc")
    await _run(tasks.update_task, tid, await _body(request), _actor(request))
    return await _run(tasks.get_task, tid)


@api
async def task_delete(request: Request) -> Any:
    tid = int(request.path_params["id"])
    if not await _run(tasks.delete_task, tid):
        raise NotFound("Không tìm thấy việc")
    return {"deleted": 1, "id": tid}


@api
async def task_settings_get(_: Request) -> Any:
    return await _run(tasks.admin_settings)


@api
async def task_settings_put(request: Request) -> Any:
    return await _run(tasks.admin_save_settings, await _body(request))


@api
async def outbox_list(request: Request) -> Any:
    return await _run(lambda: tasks.list_outbox(_q(request, "status"), _int(request, "conversation_id", 0) or None,
                                                _q(request, "kind"), _int(request, "limit", 50),
                                                _int(request, "offset", 0)))


@api
async def outbox_cancel(request: Request) -> Any:
    return await _run(tasks.mark_outbox, int(request.path_params["id"]), "cancelled", f"Huỷ bởi {_actor(request)}")


@api
async def outbox_retry(request: Request) -> Any:
    return await _run(tasks.retry_outbox, int(request.path_params["id"]))


@api
async def outbox_claim(request: Request) -> Any:
    """Chrome extension lấy tin tới giờ gửi: {limit, worker, conversation}. Tin được khoá 5 phút."""
    data = await _body(request)
    limit = int(data.get("limit") or 5)
    worker = str(data.get("worker") or "extension")
    if (await _run(tasks.policy))["outbox_sender"] == "claude" and not worker.startswith("claude"):
        # Claude in Chrome đang là bên gửi: extension không lấy tin (tránh hai bên cùng gửi / gắn thẻ sai)
        return {"now": tasks._iso(tasks._now()), "count": 0, "items": [], "sender": "claude",
                "note": "outbox_sender=claude: tin do Claude in Chrome gửi, extension không lấy"}
    return await _run(tasks.claim_outbox, limit, worker, data.get("conversation"))


@api
async def outbox_result(request: Request) -> Any:
    """Chrome extension báo kết quả gửi: {status: sent | failed, error}."""
    data = await _body(request)
    return await _run(tasks.mark_outbox, int(request.path_params["id"]), str(data.get("status") or ""),
                      data.get("error"), str(data.get("worker") or "extension"))


# ---------------------------------------------------------------------------
# Lịch tự động (báo cáo định kỳ gửi CEO)
# ---------------------------------------------------------------------------
@api
async def schedules_list(_: Request) -> Any:
    def work() -> dict:
        schedules.seed_defaults()
        res = schedules.list_schedules()
        res["stats"] = schedules.admin_stats()
        return res

    return await _run(work)


@api
async def schedule_create(request: Request) -> Any:
    data = await _body(request)
    return _json(await _run(lambda: schedules.save_schedule(data, _actor(request), via_admin=True)), 201)


@api
async def schedule_update(request: Request) -> Any:
    sid = int(request.path_params["id"])
    data = await _body(request)
    if not await _run(schedules.get_schedule, sid):
        raise NotFound("Không tìm thấy lịch")
    return await _run(lambda: schedules.save_schedule(data, _actor(request), sid, via_admin=True))


@api
async def schedule_delete(request: Request) -> Any:
    sid = int(request.path_params["id"])
    if not await _run(schedules.delete_schedule, sid):
        raise NotFound("Không tìm thấy lịch")
    return {"deleted": 1, "id": sid}


@api
async def schedule_run_now(request: Request) -> Any:
    sid = int(request.path_params["id"])
    if not await _run(schedules.get_schedule, sid):
        raise NotFound("Không tìm thấy lịch")
    return await _run(lambda: schedules.run_now(sid, _actor(request)))


@api
async def schedule_runs(request: Request) -> Any:
    return await _run(lambda: schedules.list_runs(_int(request, "schedule_id", 0) or None, _q(request, "status"),
                                                  _int(request, "limit", 50), _int(request, "offset", 0)))


@api
async def schedule_run_get(request: Request) -> Any:
    r = await _run(schedules.get_run, int(request.path_params["id"]))
    if not r:
        raise NotFound("Không tìm thấy lượt chạy")
    return r


@api
async def schedule_run_close(request: Request) -> Any:
    """Đóng tay một lượt đang treo (vd routine không chạy)."""
    rid = int(request.path_params["id"])
    if not await _run(schedules.get_run, rid):
        raise NotFound("Không tìm thấy lượt chạy")
    return await _run(lambda: schedules.finish_run(rid, "failed", f"Đóng bởi {_actor(request)}"))


@api
async def schedule_claim(request: Request) -> Any:
    """Chrome extension lấy lượt lịch tới giờ để gọi routine: {limit, worker} -> {items: [{run_id, text, ...}]}.
    Lượt trả về đã bị khoá (fired); extension phải báo kết quả ở /api/schedules/runs/{id}/fired."""
    data = await _body(request)
    return await _run(schedules.claim_runs, str(data.get("worker") or "extension"), int(data.get("limit") or 3))


@api
async def schedule_run_fired(request: Request) -> Any:
    """Extension báo kết quả gọi routine: {ok: bool, error, session_url}. Lỗi -> máy chủ xếp lại (tối đa 3 lần)."""
    data = await _body(request)
    rid = int(request.path_params["id"])
    return await _run(lambda: schedules.report_fire(rid, bool(data.get("ok")), data.get("error"),
                                                    data.get("session_url")))


# ---------------------------------------------------------------------------
def register(mcp: Any) -> None:
    route = mcp.custom_route
    route("/", methods=["GET"])(index)
    route("/assets/{name}", methods=["GET"])(asset)
    route("/api/login", methods=["POST"])(login)
    route("/api/logout", methods=["POST"])(logout)
    route("/api/me", methods=["GET"])(me)
    route("/api/account/password", methods=["POST"])(account_password)
    route("/api/users", methods=["GET"])(users_list)
    route("/api/users", methods=["POST"])(user_create)
    route("/api/users/{id:int}", methods=["PUT"])(user_update)
    route("/api/users/{id:int}", methods=["DELETE"])(user_delete)
    route("/api/guide", methods=["GET"])(guide_get)
    route("/api/guide", methods=["PUT"])(guide_put)
    route("/api/guide", methods=["DELETE"])(guide_reset)
    route("/api/guide/edit", methods=["GET"])(guide_edit)
    route("/api/guide/preview", methods=["POST"])(guide_preview)
    route("/api/guide/images", methods=["POST"])(guide_image_add)
    route("/api/guide/info", methods=["PUT"])(guide_info_put)
    route("/api/guide/images/{name}", methods=["GET"])(guide_image)
    route("/api/overview", methods=["GET"])(overview)
    route("/api/submissions", methods=["GET"])(submissions)
    route("/api/stats", methods=["GET"])(stats)
    route("/api/imports", methods=["GET"])(imports)
    route("/api/reports", methods=["GET"])(reports_list)
    route("/api/reports", methods=["POST"])(report_create)
    route("/api/reports/delete", methods=["POST"])(reports_bulk_delete)
    route("/api/reports/review", methods=["POST"])(reports_review)
    route("/api/reports/purge-discarded", methods=["POST"])(reports_purge)
    route("/api/reports/{id:int}/thread", methods=["GET"])(report_thread)
    route("/api/rules", methods=["GET"])(rules_get)
    route("/api/rules", methods=["PUT"])(rules_put)
    route("/api/reports/{id:int}", methods=["GET"])(report_get)
    route("/api/reports/{id:int}", methods=["PUT"])(report_update)
    route("/api/reports/{id:int}", methods=["DELETE"])(report_delete)
    route("/api/replies", methods=["GET"])(replies_list)
    route("/api/replies/stats", methods=["GET"])(replies_stats)
    route("/api/replies/{id:int}", methods=["GET"])(reply_get)
    route("/api/zalo/conversations", methods=["GET"])(zalo_conversations)
    route("/api/zalo/conversations", methods=["POST"])(zalo_conversation_create)
    route("/api/zalo/conversations/{id:int}", methods=["PUT"])(zalo_conversation_update)
    route("/api/zalo/conversations/{id:int}", methods=["DELETE"])(zalo_conversation_delete)
    route("/api/zalo/messages", methods=["GET"])(zalo_messages_list)
    route("/api/zalo/messages/stats", methods=["GET"])(zalo_messages_stats)
    route("/api/zalo/messages/delete", methods=["POST"])(zalo_messages_delete)
    route("/api/zalo/messages/{id:int}", methods=["GET"])(zalo_message_get)
    route("/api/zalo/messages/{id:int}", methods=["PUT"])(zalo_message_update)
    route("/api/zalo/rules", methods=["GET"])(zalo_rules_get)
    route("/api/zalo/rules", methods=["PUT"])(zalo_rules_put)
    route("/api/tasks", methods=["GET"])(tasks_list)
    route("/api/tasks", methods=["POST"])(task_create)
    route("/api/tasks/settings", methods=["GET"])(task_settings_get)
    route("/api/tasks/settings", methods=["PUT"])(task_settings_put)
    route("/api/tasks/{id:int}", methods=["GET"])(task_get)
    route("/api/tasks/{id:int}", methods=["PUT"])(task_update)
    route("/api/tasks/{id:int}", methods=["DELETE"])(task_delete)
    route("/api/outbox", methods=["GET"])(outbox_list)
    route("/api/outbox/claim", methods=["POST"])(outbox_claim)
    route("/api/outbox/{id:int}/result", methods=["POST"])(outbox_result)
    route("/api/outbox/{id:int}/cancel", methods=["POST"])(outbox_cancel)
    route("/api/outbox/{id:int}/retry", methods=["POST"])(outbox_retry)
    route("/api/schedules", methods=["GET"])(schedules_list)
    route("/api/schedules", methods=["POST"])(schedule_create)
    route("/api/schedules/claim", methods=["POST"])(schedule_claim)
    route("/api/schedules/runs", methods=["GET"])(schedule_runs)
    route("/api/schedules/runs/{id:int}/fired", methods=["POST"])(schedule_run_fired)
    route("/api/schedules/runs/{id:int}", methods=["GET"])(schedule_run_get)
    route("/api/schedules/runs/{id:int}/close", methods=["POST"])(schedule_run_close)
    route("/api/schedules/{id:int}", methods=["PUT"])(schedule_update)
    route("/api/schedules/{id:int}", methods=["DELETE"])(schedule_delete)
    route("/api/schedules/{id:int}/run", methods=["POST"])(schedule_run_now)
    route("/api/employees", methods=["GET"])(employees_list)
    route("/api/employees", methods=["POST"])(employee_create)
    route("/api/employees/import", methods=["POST"])(employees_import)
    route("/api/employees/{id:int}", methods=["GET"])(employee_get)
    route("/api/employees/{id:int}", methods=["PUT"])(employee_update)
    route("/api/employees/{id:int}", methods=["DELETE"])(employee_delete)
