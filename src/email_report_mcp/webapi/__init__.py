"""Trang web + REST API: giao diện ở "/", dữ liệu ở "/api/*".

Đăng nhập bằng tên đăng nhập + mật khẩu (xem users.py) -> cookie phiên ký HMAC, HttpOnly, SameSite=Strict.
Các API cũng nhận API key như MCP (header Bearer / X-API-Key) để gọi từ script, với quyền quản trị.

Phân quyền: mọi tài khoản đã đăng nhập có quyền như nhau, riêng quản lý tài khoản (/api/users) và sửa hướng dẫn
sử dụng chỉ admin: @api(role="admin").
"""

from .core import API_USER, auth_enabled, session_from_scope  # noqa: F401
from .routes import register  # noqa: F401
