"""Cấu hình đọc từ biến môi trường / file .env."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()
if not os.environ.get("ANTHROPIC_API_KEY", "x").strip():   # dòng để trống trong .env không được che phiên "ant auth login"
    del os.environ["ANTHROPIC_API_KEY"]


def _list(name: str, default: str = "") -> list[str]:
    raw = os.getenv(name, default)
    return [x.strip() for x in raw.split(",") if x.strip()]


@dataclass
class Settings:
    # --- Server HTTP ---
    host: str = os.getenv("MCP_HOST", "127.0.0.1")
    port: int = int(os.getenv("MCP_PORT", "8000"))
    path: str = os.getenv("MCP_PATH", "/mcp")
    # Khoá truy cập: client gửi qua header "Authorization: Bearer <key>" hoặc query "?key=<key>"
    api_keys: list[str] = field(default_factory=lambda: _list("MCP_API_KEYS"))
    # Host header được phép (khi chạy sau domain/reverse proxy). Để trống = không kiểm tra.
    allowed_hosts: list[str] = field(default_factory=lambda: _list("MCP_ALLOWED_HOSTS"))

    # --- Trang quản trị (giao diện web ở "/") ---
    # Mật khẩu đăng nhập; để trống = đăng nhập bằng một trong các MCP_API_KEYS
    admin_password: str = os.getenv("ADMIN_PASSWORD", "")
    # Khoá ký cookie phiên; để trống = tự suy ra từ API key/mật khẩu
    session_secret: str = os.getenv("SESSION_SECRET", "")
    session_hours: int = int(os.getenv("ADMIN_SESSION_HOURS", "12"))

    # --- CSDL ---
    db_path: Path = Path(os.getenv("DB_PATH", "data/reports.db"))

    # --- Nghiệp vụ ---
    # Múi giờ dùng để xác định "ngày báo cáo"
    timezone: ZoneInfo = ZoneInfo(os.getenv("TIMEZONE", "Asia/Ho_Chi_Minh"))
    # Ngày làm việc phải nộp báo cáo (1=Thứ 2 ... 7=Chủ nhật)
    work_days: list[int] = field(
        default_factory=lambda: [int(x) for x in _list("WORK_DAYS", "1,2,3,4,5")]
    )
    # Ngày nghỉ lễ: "MM-DD" (lặp hằng năm) hoặc "YYYY-MM-DD". Để trống = chỉ tính theo WORK_DAYS
    holidays: list[str] = field(default_factory=lambda: _list("HOLIDAYS"))

    # --- OCR file đính kèm (PDF scan, ảnh) bằng OCR.space; để trống key = tắt OCR ---
    ocr_api_key: str = os.getenv("OCR_SPACE_API_KEY", "").strip()
    ocr_url: str = os.getenv("OCR_SPACE_URL", "https://api.ocr.space/parse/image")
    ocr_engine: int = int(os.getenv("OCR_ENGINE", "2"))
    ocr_language: str = os.getenv("OCR_LANGUAGE", "").strip()       # Engine 2 tự nhận diện ngôn ngữ
    ocr_max_bytes: int = int(os.getenv("OCR_MAX_BYTES", "1000000"))  # gói miễn phí: 1 MB / lần gửi
    ocr_pdf_pages: int = int(os.getenv("OCR_PDF_PAGES", "3"))        # gói miễn phí: 3 trang PDF / lần gửi
    ocr_max_pages: int = int(os.getenv("OCR_MAX_PAGES", "30"))       # tối đa số trang OCR mỗi file
    ocr_daily_limit: int = int(os.getenv("OCR_DAILY_LIMIT", "450"))  # gói miễn phí: 500 lượt / ngày / IP
    ocr_min_image_bytes: int = int(os.getenv("OCR_MIN_IMAGE_BYTES", "15000"))  # ảnh nhỏ hơn = logo/chữ ký
    ocr_timeout: int = int(os.getenv("OCR_TIMEOUT", "120"))
    ocr_poll_seconds: float = float(os.getenv("OCR_POLL_SECONDS", "10"))

    # --- Ảnh trong tin Zalo: máy chủ chỉ tải ảnh từ các tên miền này (CDN ảnh của Zalo), rồi OCR ---
    zalo_image_hosts: list[str] = field(
        default_factory=lambda: [h.lower().lstrip(".") for h in _list("ZALO_IMAGE_HOSTS", "zdn.vn,zadn.vn,zalo.me")]
    )
    zalo_image_max_bytes: int = int(os.getenv("ZALO_IMAGE_MAX_BYTES", str(15 * 1024 * 1024)))
    zalo_image_timeout: int = int(os.getenv("ZALO_IMAGE_TIMEOUT", "20"))

    # --- Nhắc việc: bộ hẹn giờ chạy nền trong server (0 = tắt, vd khi chạy kiểm thử) ---
    task_scheduler: bool = os.getenv("TASK_SCHEDULER", "1").strip().lower() not in ("0", "false", "no", "off")
    task_tick_seconds: int = int(os.getenv("TASK_TICK_SECONDS", "30"))
    # Routine Claude được gọi khi tới giờ làm việc CEO giao cho trợ lý (POST JSON {"text": ...}). Trống = không gọi,
    # việc nằm trong start_cycle cho lượt định kỳ kế tiếp.
    routine_webhook_url: str = os.getenv("ROUTINE_WEBHOOK_URL", "").strip()
    routine_webhook_token: str = os.getenv("ROUTINE_WEBHOOK_TOKEN", "").strip()
    routine_webhook_headers: dict = field(
        default_factory=lambda: json.loads(os.getenv("ROUTINE_WEBHOOK_HEADERS", "") or "{}"))

    # --- Trợ lý AI trên trang web: máy chủ tự gọi LLM, không cần Claude Desktop ---
    # auto = có khoá Anthropic (ANTHROPIC_API_KEY hoặc `ant auth login`) thì dùng Claude, không thì mô phỏng
    llm_provider: str = os.getenv("LLM_PROVIDER", "auto").strip().lower()   # auto | anthropic | offline
    llm_model: str = os.getenv("LLM_MODEL", "").strip() or "claude-opus-5-6"
    llm_effort: str = os.getenv("LLM_EFFORT", "medium").strip().lower()      # low | medium | high | xhigh | max
    # 1 = Trợ lý AI trong máy chủ tự làm lịch tự động, quét việc, việc giao cho trợ lý (tốn lượt gọi LLM).
    # Có ROUTINE_WEBHOOK_URL thì routine bên ngoài làm, mục này không dùng.
    assistant_automation: bool = os.getenv("ASSISTANT_AUTOMATION", "0").strip().lower() in ("1", "true", "yes", "on")
    company: str = os.getenv("COMPANY_NAME", "").strip() or "TLC"
    # Chế độ demo (lệnh `email-report-mcp demo`): CSDL riêng với công ty mẫu, Zalo mô phỏng
    demo: bool = False


    def is_work_day(self, d: date) -> bool:
        return d.isoweekday() in self.work_days and not {f"{d:%m-%d}", d.isoformat()} & set(self.holidays)


settings = Settings()
