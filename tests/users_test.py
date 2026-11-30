"""Kiểm thử tài khoản admin / user, phân quyền, đổi mật khẩu và trang hướng dẫn trên server thật với CSDL tạm.

Chạy:  uv run python tests/users_test.py
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx2 as httpx

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

PORT = 8771
KEY = "test-key-users"
PW = "mat-khau-ban-dau"
BASE = f"http://127.0.0.1:{PORT}"


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)
    print("  ✓", msg)


def client(username: str | None = None, password: str = "") -> httpx.Client:
    c = httpx.Client(base_url=BASE, timeout=15)
    if username is not None:
        r = c.post("/api/login", json={"username": username, "password": password})
        assert r.status_code == 200, f"login {username}: {r.status_code} {r.text}"
    return c


def login_status(username: str, password: str) -> int:
    return client().post("/api/login", json={"username": username, "password": password}).status_code


def main() -> None:
    tmp = tempfile.mkdtemp()
    env = {**os.environ, "OCR_SPACE_API_KEY": "", "MCP_API_KEYS": KEY, "ADMIN_PASSWORD": PW, "MCP_PORT": str(PORT),
           "MCP_HOST": "127.0.0.1", "DB_PATH": str(Path(tmp) / "t.db"), "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen([sys.executable, "-m", "email_report_mcp", "serve"], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    try:
        for _ in range(60):
            try:
                if httpx.get(f"{BASE}/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.3)
        run(env)
        print("\nTẤT CẢ ĐỀU QUA ✅")
    finally:
        proc.terminate()
        proc.wait(10)


def run(env: dict) -> None:
    print("Đăng nhập theo tên")
    check(client().post("/api/login", json={"password": PW}).status_code == 401, "thiếu tên đăng nhập -> 401")
    check(login_status("admin", "sai") == 401, "admin sai mật khẩu -> 401")
    check(login_status("admin", KEY) == 401, "API key không phải mật khẩu admin khi đã đặt ADMIN_PASSWORD")
    admin = client("  Admin ", PW)
    me = admin.get("/api/me").json()
    check(me["role"] == "admin" and me["username"] == "admin" and me["can_change_password"], "admin: vai trò admin")

    print("Tạo tài khoản")
    new = {"username": "An.Nguyen", "name": "Nguyễn Văn An", "password": "mật-khẩu-1"}
    r = admin.post("/api/users", json=new)
    check(r.status_code == 201 and r.json()["username"] == "an.nguyen" and r.json()["role"] == "user", "tạo user")
    check("password_hash" not in r.json() and "password_hash" not in admin.get("/api/users").text, "không lộ password_hash")
    uid = r.json()["id"]
    check(admin.post("/api/users", json=new).status_code == 409, "trùng tên đăng nhập -> 409")
    check(admin.post("/api/users", json={**new, "username": "ADMIN"}).status_code == 409, "không tạo trùng admin")
    for bad in ({"username": "a b c"}, {"username": "ăn.nguyễn"}, {"username": "x"}, {"password": "ngan"},
                {"password": " " * 10}, {"name": " "}):
        check(admin.post("/api/users", json={**new, "username": "moi.user", **bad}).status_code == 400, f"từ chối {bad}")
    r = admin.post("/api/users", json={**new, "username": "binh", "role": "admin"})
    check(r.json()["role"] == "user", "không tự phong role=admin qua API")
    bid = r.json()["id"]
    admin_id = next(u["id"] for u in admin.get("/api/users").json() if u["role"] == "admin")
    check(admin.delete(f"/api/users/{admin_id}").status_code == 400, "không xoá được admin")
    check(admin.put(f"/api/users/{admin_id}", json={"active": False}).status_code == 400, "không khoá được admin")

    print("Phân quyền user")
    user = client("AN.NGUYEN", "mật-khẩu-1")
    me = user.get("/api/me").json()
    check(me["role"] == "user" and me["name"] == "Nguyễn Văn An", "/api/me của user")
    src = (Path(__file__).parents[1] / "src/email_report_mcp/admin.py").read_text(encoding="utf-8")
    routes = re.findall(r'route\("(/api/[^"]+)", methods=\["(\w+)"\]\)', src)
    check(len(routes) > 35, f"tìm thấy {len(routes)} route")
    anon = client()
    for path, method in routes:
        if path in ("/api/login", "/api/logout"):
            continue
        url = path.replace("{id:int}", "999999")
        kw = {} if method in ("GET", "DELETE") else {"json": {}}
        want = path.startswith("/api/users")
        r = user.request(method, url, **kw)
        if (r.status_code == 403) != want or r.status_code in (401, 500):
            raise AssertionError(f"user gọi {method} {path} -> {r.status_code}")
        r = anon.request(method, url, **kw)
        if r.status_code != 401:
            raise AssertionError(f"chưa đăng nhập gọi {method} {path} -> {r.status_code}, phải 401")
    check(True, "user gọi được mọi API trừ /api/users (403); chưa đăng nhập -> 401")
    check(user.post("/api/employees", json={"email": "x@y.vn", "name": "X"}).status_code == 201, "user thêm được nhân viên")
    check(user.post("/api/users", json={**new, "username": "lau"}).status_code == 403, "user không tạo được tài khoản")
    check(user.put(f"/api/users/{admin_id}", json={"password": "chiem-quyen"}).status_code == 403, "user không đặt lại được mật khẩu admin")
    check(user.post("/mcp", json={}).status_code == 401, "cookie user không mở được /mcp")

    print("Đổi mật khẩu")
    user2 = client("an.nguyen", "mật-khẩu-1")
    ch = lambda c, cur, new: c.post("/api/account/password", json={"current_password": cur, "new_password": new})  # noqa: E731
    check(ch(user, "sai", "mat-khau-moi-1").json()["error"] == "wrong_password", "sai mật khẩu hiện tại")
    check(ch(user, "mật-khẩu-1", "ngan").status_code == 400, "mật khẩu mới quá ngắn")
    check(ch(user, "mật-khẩu-1", "mật-khẩu-1").status_code == 400, "mật khẩu mới trùng cũ")
    check(ch(user, "mật-khẩu-1", "mat-khau-moi-1").status_code == 200, "user đổi mật khẩu")
    check(user.get("/api/me").status_code == 200, "phiên hiện tại vẫn dùng được")
    check(user2.get("/api/me").status_code == 401, "phiên ở máy khác bị đăng xuất")
    check(login_status("an.nguyen", "mật-khẩu-1") == 401 and login_status("an.nguyen", "mat-khau-moi-1") == 200, "mật khẩu cũ hết hiệu lực")
    keyc = httpx.Client(base_url=BASE, headers={"Authorization": f"Bearer {KEY}"})
    check(ch(keyc, PW, "mat-khau-moi-2").status_code == 400, "API key không đổi được mật khẩu")
    old_admin = client("admin", PW)
    check(ch(admin, PW, "admin-mat-khau-moi").status_code == 200, "admin đổi mật khẩu")
    check(old_admin.get("/api/me").status_code == 401 and login_status("admin", PW) == 401, "ADMIN_PASSWORD trong .env hết tác dụng")
    check(login_status("admin", "admin-mat-khau-moi") == 200, "admin vào bằng mật khẩu mới")

    print("Admin đặt lại / khoá / xoá")
    check(admin.put(f"/api/users/{uid}", json={"password": "dat-lai-123"}).status_code == 200, "đặt lại mật khẩu")
    check(user.get("/api/me").status_code == 401 and login_status("an.nguyen", "dat-lai-123") == 200, "phiên cũ bị đăng xuất, vào được bằng mật khẩu mới")
    user = client("an.nguyen", "dat-lai-123")
    admin.put(f"/api/users/{uid}", json={"active": False})
    check(user.get("/api/me").status_code == 401 and login_status("an.nguyen", "dat-lai-123") == 401, "khoá: đăng xuất ngay, không vào lại được")
    admin.put(f"/api/users/{uid}", json={"active": True})
    user = client("an.nguyen", "dat-lai-123")
    check(admin.delete(f"/api/users/{uid}").status_code == 200 and user.get("/api/me").status_code == 401, "xoá: đăng xuất ngay")
    again = admin.post("/api/users", json={**new, "username": "nguoi.moi"}).json()
    check(again["id"] not in (uid, bid) and user.get("/api/me").status_code == 401, "id tài khoản không dùng lại")

    print("Hướng dẫn sử dụng")
    binh = client("binh", "mật-khẩu-1")
    check(client().get("/api/guide").status_code == 401, "hướng dẫn cần đăng nhập")
    for who, c in (("admin", admin), ("user", binh)):
        g = c.get("/api/guide").json()
        parts = [x for ch_ in g["chapters"] for x in (ch_, *ch_["sections"])]
        ids = [x["id"] for x in parts]
        refs = set(re.findall(r"\[\[([\w-]+)\]\]", str(g)))
        check(len(ids) == len(set(ids)) and refs <= set(ids), f"{who}: {len(ids)} mục, mọi liên kết mục đều có đích")
        links = set(re.findall(r"\]\(#/(\w+)\)", str(g)))
        check("users" not in links or who == "admin", f"{who}: chỉ dẫn tới trang được vào")
        for x in (b["name"] for pt in parts for b in pt["blocks"] if b["kind"] == "img"):
            r = c.get(f"/api/guide/images/{x}")
            check(r.status_code == 200 and r.headers["content-type"] == "image/webp", f"{who}: ảnh {x}")
        check(all(pt["blocks"] for pt in parts if "sections" not in pt), f"{who}: không có mục rỗng")
    check("tai-khoan" not in binh.get("/api/guide").text, "user không thấy mục Tài khoản")
    for bad in ("content.py", "..%2Fadmin.py", "khong-co.webp"):
        check(admin.get(f"/api/guide/images/{bad}").status_code == 404, f"không đọc được {bad}")
    r = admin.put("/api/guide/info", json={"gmail": "bc@congty.vn", "la": "x"})
    check(r.status_code == 200, "admin sửa thông tin truy cập")
    info = {x["key"]: x["value"] for x in binh.get("/api/guide").json()["info"]}
    check(info == {"gmail": "bc@congty.vn", "zalo": "", "support": ""}, "user xem được thông tin truy cập")

    print("Quên mật khẩu admin (dòng lệnh)")
    cmd = [sys.executable, "-m", "email_report_mcp", "reset-password"]
    r = subprocess.run(cmd, input="ngan\n", text=True, encoding="utf-8", env=env, capture_output=True)
    check(r.returncode != 0, "mật khẩu ngắn bị từ chối")
    r = subprocess.run(cmd, input="dat-lai-tu-may-chu\n", text=True, encoding="utf-8", env=env, capture_output=True)
    check(r.returncode == 0 and login_status("admin", "dat-lai-tu-may-chu") == 200, "reset-password admin")
    check(admin.get("/api/me").status_code == 401, "phiên admin cũ bị đăng xuất")

    print("Chặn dò mật khẩu")
    codes = [login_status("binh", f"sai-{i}") for i in range(11)]
    check(codes[:10] == [401] * 10 and codes[10] == 429, "sai 10 lần -> 429")
    check(login_status("binh", "mật-khẩu-1") == 429, "đang khoá thì mật khẩu đúng cũng không vào được")
    check(login_status("admin", "dat-lai-tu-may-chu") == 200, "tài khoản khác cùng mạng vẫn vào được")


if __name__ == "__main__":
    main()
