"""Tài khoản đăng nhập trang web: 1 tài khoản quản trị "admin" + các tài khoản người dùng do admin tạo.

- Vai trò lấy theo tên đăng nhập: "admin" là quản trị, mọi tài khoản khác là người dùng
  (dùng được mọi chức năng, trừ quản lý tài khoản).
- Mật khẩu lưu dạng băm scrypt. Riêng admin: khi chưa đổi mật khẩu trên web (password_hash NULL) thì dùng
  ADMIN_PASSWORD trong .env (hoặc một API key nếu không đặt). Đổi rồi thì chỉ dùng mật khẩu trong CSDL.
- `version` tăng mỗi khi đổi / đặt lại mật khẩu hoặc khoá tài khoản -> mọi phiên cũ mất hiệu lực ngay.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
import unicodedata
from typing import Any

from . import db
from .config import settings

ADMIN = "admin"
MIN_PASSWORD, MAX_PASSWORD = 8, 128
_USERNAME = re.compile(r"[a-z0-9][a-z0-9._@-]{2,63}")
_N, _R, _P = 2**14, 8, 1
_COLS = ("id", "username", "name", "role", "active", "version", "created_at", "last_login_at")


class WrongPassword(Exception):
    """Mật khẩu hiện tại không đúng."""


# ---------------------------------------------------------------------------
# Mật khẩu
# ---------------------------------------------------------------------------
def _bytes(pw: str) -> bytes:
    # Cùng một mật khẩu có dấu gõ trên máy khác nhau có thể ra chuỗi Unicode khác nhau
    return unicodedata.normalize("NFC", pw).encode("utf-8", "surrogatepass")


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(_bytes(pw), salt=salt, n=_N, r=_R, p=_P)
    return f"scrypt${_N}${_R}${_P}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def _hash_ok(pw: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, dk = stored.split("$")
        got = hashlib.scrypt(_bytes(pw), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p))
        return hmac.compare_digest(got, base64.b64decode(dk))
    except ValueError:
        return False


# Tên đăng nhập không tồn tại vẫn tốn thời gian băm như thật -> không dò được tên qua thời gian phản hồi
_DUMMY = hash_password(secrets.token_urlsafe(12))


def _env_password_ok(pw: str) -> bool:
    allowed = [settings.admin_password] if settings.admin_password else settings.api_keys
    return any(hmac.compare_digest(_bytes(pw), _bytes(k)) for k in allowed)


def _password_ok(row: sqlite3.Row, pw: str) -> bool:
    if row["password_hash"]:
        return _hash_ok(pw, row["password_hash"])
    return row["username"] == ADMIN and _env_password_ok(pw)


def check_new_password(pw: Any) -> str:
    if not isinstance(pw, str) or len(pw) < MIN_PASSWORD:
        raise ValueError(f"Mật khẩu phải có ít nhất {MIN_PASSWORD} ký tự")
    if len(pw) > MAX_PASSWORD:
        raise ValueError(f"Mật khẩu tối đa {MAX_PASSWORD} ký tự")
    if not pw.strip():
        raise ValueError("Mật khẩu không được toàn khoảng trắng")
    return pw


# ---------------------------------------------------------------------------
# Đăng nhập / phiên
# ---------------------------------------------------------------------------
def clean_username(value: Any) -> str:
    return str(value or "").strip().lower()


def _public(row: sqlite3.Row | None) -> dict | None:
    return {k: row[k] for k in _COLS} if row else None


def _by_id(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()


def authenticate(username: str, password: str) -> dict | None:
    password = password[:1024]
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE username=?", (clean_username(username),)).fetchone()
    if not row:
        _hash_ok(password, _DUMMY)
        return None
    if not _password_ok(row, password) or not row["active"]:
        return None
    with db.connect() as conn:
        conn.execute("UPDATE users SET last_login_at=? WHERE id=?", (db._now(), row["id"]))
    return _public(row)


def for_session(user_id: int, version: int) -> dict | None:
    """Tài khoản của phiên, None nếu đã xoá / khoá / đổi mật khẩu sau khi phiên được tạo."""
    with db.connect() as conn:
        return _public(conn.execute("SELECT * FROM users WHERE id=? AND version=? AND active=1",
                                    (user_id, version)).fetchone())


def _set_password(user_id: int, pw: str) -> dict:
    hashed = hash_password(pw)
    with db.connect() as conn:
        conn.execute("UPDATE users SET password_hash=?, version=version+1 WHERE id=?", (hashed, user_id))
        return _public(_by_id(conn, user_id))  # type: ignore[return-value]


def change_password(user_id: int, current: str, new: Any) -> dict:
    with db.connect() as conn:
        row = _by_id(conn, user_id)
    if not row or not _password_ok(row, current[:1024]):
        raise WrongPassword("Mật khẩu hiện tại không đúng")
    check_new_password(new)
    if hmac.compare_digest(_bytes(current), _bytes(new)):
        raise ValueError("Mật khẩu mới phải khác mật khẩu hiện tại")
    return _set_password(user_id, new)


def reset_password(username: str, pw: str) -> dict:
    """Đặt lại mật khẩu từ dòng lệnh (kể cả admin khi quên mật khẩu)."""
    check_new_password(pw)
    with db.connect() as conn:
        row = conn.execute("SELECT id FROM users WHERE username=?", (clean_username(username),)).fetchone()
    if not row:
        raise ValueError(f"Không có tài khoản '{username}'")
    return _set_password(row["id"], pw)


# ---------------------------------------------------------------------------
# Admin quản lý tài khoản người dùng
# ---------------------------------------------------------------------------
def list_users() -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM users ORDER BY role='admin' DESC, username").fetchall()
    return [_public(r) for r in rows]  # type: ignore[misc]


def _clean_name(value: Any) -> str:
    name = db.nfc(str(value or "")).strip()
    if not name:
        raise ValueError("Họ tên không được để trống")
    if len(name) > 100:
        raise ValueError("Họ tên tối đa 100 ký tự")
    return name


def create_user(data: dict[str, Any]) -> dict:
    username = clean_username(data.get("username"))
    if not _USERNAME.fullmatch(username):
        raise ValueError("Tên đăng nhập dài 3-64 ký tự, chỉ gồm chữ không dấu, số và . _ - @, "
                         "bắt đầu bằng chữ hoặc số")
    name = _clean_name(data.get("name"))
    hashed = hash_password(check_new_password(data.get("password")))
    try:
        with db.connect() as conn:
            uid = conn.execute("INSERT INTO users(username, name, role, password_hash) VALUES(?,?,'user',?)",
                               (username, name, hashed)).lastrowid
            return _public(_by_id(conn, uid))  # type: ignore[arg-type, return-value]
    except sqlite3.IntegrityError as e:
        raise db.Conflict(f"Tên đăng nhập '{username}' đã tồn tại") from e


def _managed(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
    row = _by_id(conn, user_id)
    if row and row["role"] == "admin":
        raise ValueError("Không sửa / xoá được tài khoản quản trị ở đây. Đổi mật khẩu admin bằng nút “Đổi mật khẩu”.")
    return row


def update_user(user_id: int, data: dict[str, Any]) -> dict | None:
    """Sửa họ tên, khoá / mở, đặt lại mật khẩu. Không đổi được tên đăng nhập."""
    name = _clean_name(data["name"]) if "name" in data else None
    active = data.get("active")
    if active is not None and not isinstance(active, bool):
        raise ValueError("active phải là true / false")
    hashed = hash_password(check_new_password(data["password"])) if data.get("password") else None
    with db.connect() as conn:
        row = _managed(conn, user_id)
        if not row:
            return None
        if name is not None:
            conn.execute("UPDATE users SET name=? WHERE id=?", (name, user_id))
        if active is not None and bool(row["active"]) != active:
            conn.execute("UPDATE users SET active=?, version=version+1 WHERE id=?", (int(active), user_id))
        if hashed:
            conn.execute("UPDATE users SET password_hash=?, version=version+1 WHERE id=?", (hashed, user_id))
        return _public(_by_id(conn, user_id))


def delete_user(user_id: int) -> bool:
    with db.connect() as conn:
        if not _managed(conn, user_id):
            return False
        return conn.execute("DELETE FROM users WHERE id=?", (user_id,)).rowcount > 0
