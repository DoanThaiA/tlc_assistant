"""Công việc, hàng đợi tin gửi, lịch tự động."""

from __future__ import annotations

from typing import Any

from starlette.requests import Request

from .. import db, schedules, tasks
from .core import _actor, _body, _int, _json, _optbool, _q, _run, api, NotFound


@api
async def tasks_list(request: Request) -> Any:
    res = await _run(lambda: tasks.list_tasks(
        _q(request, "status") or "active", _q(request, "type"), _q(request, "assignee"), None, _q(request, "q"),
        _q(request, "due_from"), _q(request, "due_to"), _optbool(request, "needs_confirm"), _q(request, "source"),
        _int(request, "limit", 50), _int(request, "offset", 0), _int(request, "conversation_id", 0) or None, False,
        _q(request, "scope")))
    res["stats"] = await _run(tasks.admin_stats, _q(request, "scope"))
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
    await _run(tasks.update_task, tid, await _body(request), _actor(request), True)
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
    return await _run(tasks.claim_outbox, limit, str(data.get("worker") or "extension"), data.get("conversation"))


@api
async def outbox_result(request: Request) -> Any:
    """Chrome extension báo kết quả gửi: {status: sent | failed, error}."""
    data = await _body(request)
    return await _run(tasks.mark_outbox, int(request.path_params["id"]), str(data.get("status") or ""),
                      data.get("error"), str(data.get("worker") or "extension"))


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
