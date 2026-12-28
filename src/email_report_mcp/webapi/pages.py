"""Trang giao diện và file tĩnh trong web/ (HTML, ES module, CSS — không có bước build)."""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from pathlib import Path

from starlette.requests import Request
from starlette.responses import Response

from .core import SECURITY_HEADERS

WEB = Path(__file__).resolve().parent.parent / "web"
TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml",
         ".webp": "image/webp", ".png": "image/png"}


def _files() -> list[Path]:
    return sorted(p for p in WEB.rglob("*") if p.suffix in TYPES and p.is_file())


@lru_cache(maxsize=4)
def _version(stamp: tuple[tuple[str, int, int], ...]) -> str:
    digest = hashlib.sha256()
    for name, _, _ in stamp:
        digest.update((WEB / name).read_bytes())
    return digest.hexdigest()[:10]


def version() -> str:
    """Dấu phiên bản chung cho mọi asset: đổi một file là trình duyệt tải lại cả bộ (module import lẫn nhau)."""
    return _version(tuple((p.relative_to(WEB).as_posix(), p.stat().st_mtime_ns, p.stat().st_size) for p in _files()))


async def index(_: Request) -> Response:
    html = (WEB / "index.html").read_text(encoding="utf-8")
    html = re.sub(r'"/assets/([^"?]+)"', rf'"/assets/v-{version()}/\1"', html)
    return Response(html, media_type="text/html; charset=utf-8", headers={**SECURITY_HEADERS, "Cache-Control": "no-cache"})


async def asset(request: Request) -> Response:
    """/assets/v-<phiên bản>/js/app.js -> web/js/app.js. Có phiên bản trong đường dẫn nên import tương đối giữa các
    module cũng tự mang theo phiên bản, cache được vĩnh viễn."""
    name = request.path_params["name"]
    m = re.match(r"v-([0-9a-f]{10})/(.+)", name)
    current = bool(m) and m[1] == version()
    path = (WEB / (m[2] if m else name)).resolve()
    if not path.is_relative_to(WEB) or path.suffix not in TYPES or not path.is_file():
        return Response("Not found", status_code=404, headers=SECURITY_HEADERS)
    cache = "public, max-age=31536000, immutable" if current else "no-cache"
    return Response(path.read_bytes(), media_type=TYPES[path.suffix], headers={**SECURITY_HEADERS, "Cache-Control": cache})
