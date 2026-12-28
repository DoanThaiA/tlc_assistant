"""API chỉ có trong chế độ demo: Zalo mô phỏng và nạp lại dữ liệu mẫu."""

from __future__ import annotations

from typing import Any

from starlette.requests import Request

from ..config import settings
from .core import _body, _run, api, NotFound


def _demo_only() -> None:
    if not settings.demo:
        raise NotFound("Chỉ có trong chế độ demo")


@api
async def zalo_overview(_: Request) -> Any:
    _demo_only()
    from ..demo import simulator

    return await _run(simulator.overview)


@api
async def zalo_conversation(request: Request) -> Any:
    _demo_only()
    from ..demo import simulator

    return await _run(simulator.conversation, int(request.path_params["id"]))


@api
async def zalo_send(request: Request) -> Any:
    _demo_only()
    from ..demo import simulator

    data = await _body(request)
    return await _run(simulator.send, int(request.path_params["id"]), str(data.get("sender") or ""),
                      str(data.get("text") or ""))


@api
async def scenario_list(_: Request) -> Any:
    _demo_only()
    from ..demo import scenarios

    return scenarios.listing()


@api(role="admin")
async def reset(_: Request) -> Any:
    _demo_only()
    from ..demo import seed

    return await _run(seed.reset)


@api
async def activity(_: Request) -> Any:
    _demo_only()
    from ..demo import external

    return await _run(external.activity)


ROUTES = [
    ("POST", "/api/demo/activity", activity),
    ("GET", "/api/demo/scenarios", scenario_list),
    ("GET", "/api/demo/zalo", zalo_overview),
    ("GET", "/api/demo/zalo/{id:int}", zalo_conversation),
    ("POST", "/api/demo/zalo/{id:int}/send", zalo_send),
    ("POST", "/api/demo/reset", reset),
]
