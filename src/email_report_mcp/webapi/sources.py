"""Trang Kết nối dữ liệu: tình trạng CRM, kế toán, đồng bộ, đối chiếu với báo cáo."""

from __future__ import annotations

from typing import Any

from starlette.requests import Request

from .. import metrics
from ..sources import checks, sync
from .core import _actor, _body, _run, ceo_api


@ceo_api
async def overview(_: Request) -> Any:
    return {"sources": await _run(sync.status), "checks": await _run(checks.listing), "pipeline": await _run(sync.pipeline),
            "today": await _run(metrics.today_so_far), "every_minutes": sync.EVERY_MINUTES}


@ceo_api
async def sync_now(request: Request) -> Any:
    before = await _run(metrics.today_so_far)
    return {"results": await _run(sync.run_all, _actor(request)), "before": before, "today": await _run(metrics.today_so_far)}


@ceo_api
async def figure_decide(request: Request) -> Any:
    data = await _body(request)
    return await _run(checks.decide, int(request.path_params["id"]), str(data.get("action") or ""), _actor(request), data.get("value"), data.get("note"))


ROUTES = [
    ("GET", "/api/sources", overview),
    ("POST", "/api/sources/sync", sync_now),
    ("POST", "/api/sources/figures/{id:int}", figure_decide),
]
