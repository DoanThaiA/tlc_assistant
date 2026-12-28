"""Lịch họp, sổ CEO, khách hàng, dòng tiền, rủi ro và dự báo."""

from __future__ import annotations

from typing import Any

from starlette.requests import Request

from ..ceo import cash, customers, insights, journal, meetings
from ..config import settings
from .core import NotFound, _actor, _body, _flag, _int, _json, _q, _run, api


def _id(request: Request) -> int:
    return int(request.path_params["id"])


def _remove(fn: Any, what: str) -> Any:
    @api
    async def handler(request: Request) -> Any:
        if not await _run(fn, _id(request)):
            raise NotFound(f"Không tìm thấy {what}")
        return {"deleted": 1, "id": _id(request)}
    return handler


async def _found(fn: Any, request: Request, what: str) -> dict:
    row = await _run(fn, _id(request))
    if not row:
        raise NotFound(f"Không tìm thấy {what}")
    return row


# --- Lịch họp -------------------------------------------------------------------------------------------------------------
@api
async def meetings_list(request: Request) -> Any:
    args = [_q(request, k) for k in ("from", "to", "status", "q")]
    rows = await _run(meetings.listing, *args)
    return {"meetings": rows, "no_minutes": await _run(meetings.without_minutes), "statuses": meetings.STATUSES, "holidays": settings.holidays}


@api
async def meeting_create(request: Request) -> Any:
    return _json(await _run(meetings.save, await _body(request), _actor(request)), 201)


@api
async def meeting_get(request: Request) -> Any:
    return await _found(meetings.get, request, "cuộc họp")


@api
async def meeting_update(request: Request) -> Any:
    await _found(meetings.get, request, "cuộc họp")
    return await _run(meetings.save, await _body(request), _actor(request), _id(request))


@api
async def meeting_prep(request: Request) -> Any:
    await _found(meetings.get, request, "cuộc họp")
    return await _run(meetings.prep, _id(request))


@api
async def meeting_minutes(request: Request) -> Any:
    await _found(meetings.get, request, "cuộc họp")
    return await _run(meetings.finish, _id(request), (await _body(request)).get("note"))


@api
async def meeting_slots(request: Request) -> Any:
    return {"slots": await _run(meetings.free_slots, _int(request, "days", 5), _int(request, "minutes", 60), _q(request, "start"))}


# --- Sổ CEO ----------------------------------------------------------------------------------------------------------------
@api
async def journal_list(request: Request) -> Any:
    res = await _run(journal.listing, _q(request, "kind"), _q(request, "q"), None, None, _flag(request, "due"))
    return res | {"kinds": journal.KINDS, "ratings": journal.RATINGS}


@api
async def journal_create(request: Request) -> Any:
    return _json(await _run(journal.save, await _body(request), _actor(request)), 201)


@api
async def journal_get(request: Request) -> Any:
    return await _found(journal.get, request, "mục trong sổ")


@api
async def journal_update(request: Request) -> Any:
    await _found(journal.get, request, "mục trong sổ")
    return await _run(journal.save, await _body(request), _actor(request), _id(request))


# --- Khách hàng --------------------------------------------------------------------------------------------------------------
@api
async def customers_list(request: Request) -> Any:
    quiet = customers.QUIET_DAYS if _flag(request, "quiet") else None
    return await _run(customers.listing, _q(request, "kind"), _q(request, "level"), _q(request, "q"), quiet) | {"levels": customers.LEVELS}


@api
async def customer_create(request: Request) -> Any:
    data = await _body(request)
    if await _run(customers.exists, data.get("name")):
        raise ValueError(f"Đã có khách hàng tên {data['name']}")
    return _json(await _run(customers.save, data), 201)


@api
async def customer_get(request: Request) -> Any:
    await _found(customers.find, request, "khách hàng")
    return await _run(customers.profile, _id(request))


@api
async def customer_update(request: Request) -> Any:
    await _found(customers.find, request, "khách hàng")
    return await _run(customers.save, await _body(request), _id(request))


# --- Dòng tiền ----------------------------------------------------------------------------------------------------------------
@api
async def cash_get(request: Request) -> Any:
    return {"position": await _run(cash.position), "forecast": await _run(cash.forecast, _int(request, "days", 28)),
            "items": await _run(cash.items)}


@api
async def cash_try(request: Request) -> Any:
    """Thử giả định: chỉ tính, không lưu."""
    data = await _body(request)
    return await _run(cash.forecast, int(data.get("days") or 28), data.get("changes") or [])


@api
async def cash_position(request: Request) -> Any:
    data = await _body(request)
    return await _run(cash.set_position, data.get("amount"), data.get("day"), data.get("safe"))


@api
async def cash_item_create(request: Request) -> Any:
    return _json(await _run(cash.save, await _body(request)), 201)


@api
async def cash_item_update(request: Request) -> Any:
    return await _run(cash.save, await _body(request), _id(request))


# --- Rủi ro, dự báo, tải việc ----------------------------------------------------------------------------------------------------
@api
async def insights_get(_: Request) -> Any:
    return {"risks": await _run(insights.risks), "month": await _run(insights.forecast), "workload": await _run(insights.workload)}


ROUTES = [
    ("GET", "/api/meetings", meetings_list),
    ("POST", "/api/meetings", meeting_create),
    ("GET", "/api/meetings/slots", meeting_slots),
    ("GET", "/api/meetings/{id:int}", meeting_get),
    ("PUT", "/api/meetings/{id:int}", meeting_update),
    ("DELETE", "/api/meetings/{id:int}", _remove(meetings.remove, "cuộc họp")),
    ("GET", "/api/meetings/{id:int}/prep", meeting_prep),
    ("PUT", "/api/meetings/{id:int}/minutes", meeting_minutes),
    ("GET", "/api/journal", journal_list),
    ("POST", "/api/journal", journal_create),
    ("GET", "/api/journal/{id:int}", journal_get),
    ("PUT", "/api/journal/{id:int}", journal_update),
    ("DELETE", "/api/journal/{id:int}", _remove(journal.remove, "mục trong sổ")),
    ("GET", "/api/customers", customers_list),
    ("POST", "/api/customers", customer_create),
    ("GET", "/api/customers/{id:int}", customer_get),
    ("PUT", "/api/customers/{id:int}", customer_update),
    ("DELETE", "/api/customers/{id:int}", _remove(customers.remove, "khách hàng")),
    ("GET", "/api/cash", cash_get),
    ("POST", "/api/cash/try", cash_try),
    ("PUT", "/api/cash/position", cash_position),
    ("POST", "/api/cash/items", cash_item_create),
    ("PUT", "/api/cash/items/{id:int}", cash_item_update),
    ("DELETE", "/api/cash/items/{id:int}", _remove(cash.remove, "khoản thu chi")),
    ("GET", "/api/insights", insights_get),
]
