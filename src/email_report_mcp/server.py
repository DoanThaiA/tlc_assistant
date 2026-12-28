"""Lắp máy chủ HTTP: MCP (mcp_tools), trang web + REST API (webapi), /ingest, /hotline/sync, xác thực API key.

Luồng dữ liệu: Gmail --(Apps Script)--> POST /ingest (chờ lọc) --> lọc --> kho hỏi đáp
               Zalo --(Chrome extension / Claude)--> tin nhắn, câu hỏi của CEO --> hàng đợi trả lời
Người dùng: trang web (Bàn điều hành, Trợ lý AI, quản trị) hoặc Claude qua MCP.
"""

from __future__ import annotations

import hmac
import json
import logging
import re
from typing import Any
from urllib.parse import parse_qs

import anyio
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import db, hotline, ingest, schedules, tasks, webapi
from .assistant import automation, engine
from .config import settings
from .mcp_tools import mcp
from .mcp_tools.emails import ReportInput


log = logging.getLogger("email_report_mcp")


@mcp.custom_route("/health", methods=["GET"])
async def health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


@mcp.custom_route("/ingest", methods=["POST"])
async def ingest_http(request: Request) -> JSONResponse:
    """REST endpoint cho Google Apps Script. Email vào trạng thái CHỜ DUYỆT (pending) để Claude lọc.
    Body: {"source": "gmail", "reports": [ {cùng cấu trúc ReportInput}, ... ]}"""
    try:
        payload = await request.json()
        items = payload.get("reports") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            raise ValueError("Body phải là JSON dạng {\"reports\": [...]}")
        parsed = [ReportInput.model_validate(x).model_dump() for x in items]
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": "bad_request", "message": str(e)}, status_code=400)
    try:
        result = await anyio.to_thread.run_sync(
            ingest.save_batch, parsed, payload.get("source") or "http", "pending")
    except ValueError as e:
        return JSONResponse({"error": "bad_request", "message": str(e)}, status_code=400)
    return JSONResponse(result)


@mcp.custom_route("/hotline/sync", methods=["GET", "POST"])
async def hotline_sync(request: Request) -> JSONResponse:
    """Cho Apps Script (apps-script/Hotline.gs) ghi sổ ca Hotline vào Google Sheet.
    GET ?limit=50 -> {columns, items: [{id, code, rev, stt, values}], remaining}: các ca mới / đã đổi chưa ghi.
    POST {"done": [{"id", "rev", "stt"}]} -> báo đã ghi xong (stt = STT dòng trong Sheet)."""
    try:
        if request.method == "GET":
            limit = int(request.query_params.get("limit") or 50)
            return JSONResponse(await anyio.to_thread.run_sync(hotline.pending_sync, limit))
        payload = await request.json()
        done = payload.get("done") if isinstance(payload, dict) else None
        if not isinstance(done, list):
            raise ValueError("Body phải là JSON dạng {\"done\": [{\"id\", \"rev\", \"stt\"}]}")
        return JSONResponse(await anyio.to_thread.run_sync(hotline.ack_sync, done))
    except (ValueError, KeyError, TypeError) as e:
        return JSONResponse({"error": "bad_request", "message": str(e)}, status_code=400)


webapi.register(mcp)


class ApiKeyMiddleware:
    # Trang giao diện + đăng nhập công khai; dữ liệu (/api/*) cần cookie phiên hoặc API key
    PUBLIC_PATHS = {"/health", "/", "/favicon.ico", "/api/login", "/api/logout"}
    PUBLIC_PREFIXES = ("/assets/",)

    def __init__(self, app: Any, keys: list[str], enabled: bool | None = None):
        self.app = app
        self.keys = [k.encode() for k in keys]
        self.enabled = bool(self.keys) if enabled is None else enabled

    def _ok(self, scope: dict) -> bool:
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        candidates: list[str] = []
        auth = headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            candidates.append(auth[7:].strip())
        if headers.get("x-api-key"):
            candidates.append(headers["x-api-key"].strip())
        qs = parse_qs(scope.get("query_string", b"").decode("latin-1"))
        candidates += qs.get("key", [])
        return any(hmac.compare_digest(c.encode(), k) for c in candidates for k in self.keys)

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        path = scope.get("path", "")
        if (scope["type"] != "http" or not self.enabled or path in self.PUBLIC_PATHS
                or path.startswith(self.PUBLIC_PREFIXES)):
            await self.app(scope, receive, send)
            return
        user = None
        if self._ok(scope):
            user = webapi.API_USER
        elif path.startswith("/api/"):
            user = await webapi.session_from_scope(scope)
        if user:
            # Quyền (admin / user) của từng API được kiểm tra trong webapi
            scope["erm_user"] = user
            await self.app(scope, receive, send)
            return
        body = json.dumps({"error": "unauthorized", "message": "Thiếu hoặc sai API key"}).encode()
        await send({"type": "http.response.start", "status": 401,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


class RedactKeyFilter(logging.Filter):
    """Che API key (?key=...) trong access log của uvicorn."""

    _re = re.compile(r"([?&]key=)[^&\s]+")

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple):
            record.args = tuple(self._re.sub(r"\1***", a) if isinstance(a, str) else a for a in args)
        if isinstance(record.msg, str) and "key=" in record.msg:
            record.msg = self._re.sub(r"\1***", record.msg)
        return True


def serve() -> None:
    db.init_db()
    from . import ocr

    ocr.start_worker()
    schedules.seed_defaults()
    if automation.install():
        log.info("Trợ lý AI tự động đang bật (%s)", engine.provider_name())
    tasks.start_scheduler()
    for name in ("uvicorn.access", "uvicorn.error", "uvicorn"):
        logging.getLogger(name).addFilter(RedactKeyFilter())
    if not webapi.auth_enabled():
        log.warning("MCP_API_KEYS và ADMIN_PASSWORD trống — server KHÔNG có xác thực. Chỉ dùng khi chạy nội bộ!")
    guards = [Middleware(ApiKeyMiddleware, keys=settings.api_keys, enabled=webapi.auth_enabled())]
    if settings.demo:   # demo không có mật khẩu: chặn trang web lạ trỏ tên miền của nó về máy này để gọi API
        guards.insert(0, Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"]))
    mcp.run(
        transport="http",
        host=settings.host,
        port=settings.port,
        path=settings.path,
        stateless_http=True,
        middleware=guards,
        allowed_hosts=settings.allowed_hosts or None,
        show_banner=False,
    )
