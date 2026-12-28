"""Lệnh `email-report-mcp demo`: chạy trọn hệ thống với công ty mẫu trên máy này.

An toàn khi chạy cạnh dữ liệu thật: CSDL riêng (data/demo.db), chỉ nghe 127.0.0.1, bỏ mọi kết nối ra ngoài trong .env (routine,
OCR, API key của bản thật) — trừ khoá Claude để trợ lý trả lời.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import webbrowser
from pathlib import Path

from .. import config, db
from . import company, timeline


def _configure(port: int) -> None:
    s = config.settings
    s.demo = True
    s.company = company.COMPANY
    s.db_path = Path(os.getenv("DEMO_DB_PATH", "data/demo.db")).resolve()
    s.host, s.port = "127.0.0.1", port
    # Chỉ nhận địa chỉ máy này: demo không có mật khẩu, trang web lạ không được gọi vào
    s.allowed_hosts = [f"127.0.0.1:{port}", f"localhost:{port}", "127.0.0.1", "localhost"]
    s.api_keys, s.admin_password = [], ""
    s.routine_webhook_url = s.routine_webhook_token = s.ocr_api_key = ""
    s.task_scheduler, s.task_tick_seconds = True, 15
    s.holidays = list(timeline.HOLIDAYS)


def run(port: int, reset: bool = False, open_browser: bool = False) -> None:
    _configure(port)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    from .. import sources
    from . import external, seed, simulator

    if seed.is_demo_db():
        if reset or seed.is_outdated():
            db.init_db()
            seed.reset()
            print("Đã nạp lại dữ liệu mẫu.")
    else:
        info = seed.seed()
        print(f"Đã tạo {info['company']}: {info['employees']} nhân viên, {info['emails']} email.")

    from ..assistant import engine
    from ..server import serve
    from ..webapi import core

    core.API_USER["name"] = company.CEO
    simulator.start()
    sources.set_connectors(external.connectors())
    st = engine.status()
    url = f"http://127.0.0.1:{port}/"
    print(f"\n  Mở {url}\n  Trợ lý: " + (f"Claude ({st['model']})" if st["live"] else
                                           "chế độ mô phỏng, chưa nối Claude (xem README, mục Nối Claude)"))
    print("  Dừng: Ctrl+C\n")
    sys.stdout.flush()
    if open_browser:
        threading.Timer(1.5, webbrowser.open, [url]).start()
    serve()
