"""Trang Hướng dẫn sử dụng."""

from __future__ import annotations

from typing import Any

from starlette.requests import Request
from starlette.responses import Response

from .. import guide
from .core import _body, _json, _run, api, API_USER, current_user, NotFound, SECURITY_HEADERS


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
