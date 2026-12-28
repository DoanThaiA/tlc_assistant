"""Nhân viên."""

from __future__ import annotations

import csv
import io
from typing import Any

from starlette.requests import Request

from .. import db
from .core import _body, _json, _q, _run, api, NotFound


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
