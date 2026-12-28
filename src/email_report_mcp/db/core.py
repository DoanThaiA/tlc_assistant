"""Kết nối, khởi tạo / nâng cấp CSDL, thời gian và cài đặt chung (app_settings)."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from typing import Any, Iterator

from .. import clock
from ..config import settings
from .schema import DEFAULT_CATEGORIES, DEFAULT_RULES
from .text import nfc, norm, person_match


_shared: ContextVar[sqlite3.Connection | None] = ContextVar("db_shared", default=None)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    shared = _shared.get()
    if shared is not None:   # đang trong single_transaction(): dùng chung kết nối, nơi mở ngoài cùng mới chốt
        yield shared
        return
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.create_function("norm", 1, norm, deterministic=True)
    conn.create_function("person_match", 4, person_match, deterministic=True)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


@contextmanager
def single_transaction() -> Iterator[None]:
    """Gộp mọi thao tác ghi bên trong thành MỘT giao dịch: nạp dữ liệu lớn nhanh gấp nhiều lần, lỗi thì bỏ cả."""
    with connect() as conn:
        token = _shared.set(conn)
        try:
            yield
        finally:
            _shared.reset(token)


def today() -> str:
    return clock.now().date().isoformat()


def _now() -> str:
    return clock.now().isoformat(timespec="seconds")


def _check_date(value: str | None, name: str) -> str | None:
    if value is None or value == "":
        return None
    try:
        return date.fromisoformat(str(value).strip()).isoformat()
    except ValueError as e:
        raise ValueError(f"{name} phải có dạng YYYY-MM-DD, nhận được: {value!r}") from e


_REL_UNITS = {"m": 1, "p": 1, "ph": 1, "phut": 1, "min": 1, "h": 60, "g": 60, "gio": 60, "d": 1440, "n": 1440,
              "ngay": 1440, "w": 10080, "t": 10080, "tuan": 10080}


def parse_moment(value: str | None, name: str = "since") -> str | None:
    """Mốc thời gian chính xác tới giờ, trả về ISO theo múi giờ cấu hình.
    Nhận: khoảng lùi từ bây giờ ('30m', '3h', '3 giờ', '2d', '2 ngày', '1w', '1 tuần'), ngày 'YYYY-MM-DD'
    (= 00:00 ngày đó) hoặc ngày giờ ISO ('2026-12-09T08:00', thiếu múi giờ = giờ Việt Nam)."""
    if value is None or str(value).strip() == "":
        return None
    s = str(value).strip()
    key = norm(s).replace(" ", "")
    if key in ("today", "homnay", "yesterday", "homqua"):
        d = clock.now().date() - timedelta(days=1 if key in ("yesterday", "homqua") else 0)
        return datetime(d.year, d.month, d.day, tzinfo=settings.timezone).isoformat(timespec="seconds")
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)([a-z]+)", key)
    if m and m.group(2) in _REL_UNITS:
        minutes = float(m.group(1).replace(",", ".")) * _REL_UNITS[m.group(2)]
        dt = clock.now() - timedelta(minutes=minutes)
        return dt.replace(microsecond=0).isoformat(timespec="seconds")
    if len(s) == 10:
        d = date.fromisoformat(_check_date(s, name))
        return datetime(d.year, d.month, d.day, tzinfo=settings.timezone).isoformat(timespec="seconds")
    try:
        dt = datetime.fromisoformat(s.replace(" ", "T", 1).replace("Z", "+00:00"))
    except ValueError as e:
        raise ValueError(f"{name} phải là khoảng lùi ('3h', '2d', '1w'), ngày YYYY-MM-DD hoặc ngày giờ ISO "
                         f"(2026-12-09T08:00) — nhận được: {value!r}") from e
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=settings.timezone)
    return dt.astimezone(settings.timezone).replace(microsecond=0).isoformat(timespec="seconds")


class Conflict(Exception):
    """Dữ liệu trùng (vd email đã tồn tại)."""


def get_setting(key: str, default: Any = None) -> Any:
    with connect() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    if not row or row[0] is None:
        return default
    try:
        return json.loads(row[0])
    except ValueError:
        return row[0]


def set_setting(key: str, value: Any) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO app_settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )


def filter_rules() -> str:
    return get_setting("filter_rules", DEFAULT_RULES)


def categories() -> list[dict]:
    cats = get_setting("categories", None)
    return cats if isinstance(cats, list) and cats else DEFAULT_CATEGORIES


def save_rules(rules: str | None = None, cats: list[dict] | None = None) -> dict:
    if rules is not None:
        rules = nfc(rules).strip()
        if not rules:
            raise ValueError("Quy tắc lọc không được để trống")
        set_setting("filter_rules", rules)
    if cats is not None:
        clean: list[dict] = []
        for c in cats:
            code = re.sub(r"[^a-z0-9_]+", "_", norm(str(c.get("code", ""))).strip()).strip("_")
            if code and code not in {x["code"] for x in clean}:
                clean.append({"code": code, "name": nfc(str(c.get("name") or code)).strip()})
        if not clean:
            raise ValueError("Cần ít nhất một nhóm phân loại")
        set_setting("categories", clean)
    return {"filter_rules": filter_rules(), "categories": categories()}
