"""Email báo cáo, quy tắc lọc, thống kê nộp báo cáo."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from starlette.requests import Request

from .. import db, ingest, zalo
from .core import _body, _int, _json, _q, _report_id, _run, api, NotFound


@api
async def overview(_: Request) -> Any:
    def work() -> dict:
        from .. import ocr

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
