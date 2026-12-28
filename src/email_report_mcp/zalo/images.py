"""Ảnh trong tin Zalo: tải an toàn từ CDN Zalo, lưu chờ OCR."""

from __future__ import annotations

import io
import sqlite3
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from ..config import settings
from ..db import connect, nfc
from .index import _index
from .text import _iso, _now_dt


MAX_IMAGES_PER_MESSAGE = 20

MAX_IMAGES_PER_CALL = 60

IMAGE_TEXT_CHARS = 20000

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
       "Chrome/130.0 Safari/537.36")


def _host_ok(url: str | None) -> bool:
    try:
        p = urllib.parse.urlsplit(url or "")
    except ValueError:
        return False
    host = (p.hostname or "").lower()
    return p.scheme in ("http", "https") and any(host == h or host.endswith("." + h)
                                                 for h in settings.zalo_image_hosts)


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, ANN201
        if not _host_ok(newurl):
            raise urllib.error.URLError("link chuyển hướng ra ngoài tên miền ảnh Zalo")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_image(url: str) -> bytes:
    """Tải ảnh từ CDN Zalo (chỉ các tên miền ZALO_IMAGE_HOSTS). Lỗi -> ValueError có lý do dễ hiểu."""
    if not _host_ok(url):
        raise ValueError("link không thuộc tên miền ảnh Zalo (ZALO_IMAGE_HOSTS)")
    opener = urllib.request.build_opener(_SafeRedirect)
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Referer": "https://chat.zalo.me/",
                                               "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"})
    try:
        with opener.open(req, timeout=settings.zalo_image_timeout) as r:
            data = r.read(settings.zalo_image_max_bytes + 1)
    except urllib.error.HTTPError as e:
        raise ValueError(f"máy chủ ảnh trả về HTTP {e.code} (link cần đăng nhập Zalo hoặc đã hết hạn)") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ValueError(f"không tải được ảnh: {getattr(e, 'reason', e)}") from e
    if len(data) > settings.zalo_image_max_bytes:
        raise ValueError("ảnh quá lớn")
    from PIL import Image

    try:
        Image.open(io.BytesIO(data)).verify()
    except Exception as e:  # noqa: BLE001
        raise ValueError("link không trả về ảnh (có thể cần đăng nhập Zalo / link hết hạn)") from e
    return data


def _clip(text: str | None, n: int = IMAGE_TEXT_CHARS) -> str | None:
    t = nfc(text).strip()
    return (t[:n] + "…") if len(t) > n else (t or None)


def _add_images(conn: sqlite3.Connection, mid: int, images: list[dict], now: str, ocr_on: bool,
                fetch: list[tuple[int, str]], to_read: list[dict], counts: dict[str, int]) -> None:
    for img in images[:MAX_IMAGES_PER_MESSAGE]:
        url = (img.get("url") or "").strip() or None
        desc = _clip(img.get("description"), 500)
        text = _clip(img.get("text"))
        if not (url or desc or text):
            continue
        if url is None and conn.execute("SELECT 1 FROM zalo_images WHERE message_id=? AND url IS NULL AND "
                                        "COALESCE(description,'')=?", (mid, desc or "")).fetchone():
            counts["duplicate"] += 1
            continue
        reason = None
        if text:
            status, source = "ok", "claude"
        elif not url:
            status, source = "described", None
        elif not url.startswith(("http://", "https://")):
            status, source, reason = "download_failed", None, "link không phải http(s) (vd blob:) — máy chủ không tải được"
        elif not _host_ok(url):
            status, source, reason = "download_failed", None, "link không thuộc tên miền ảnh Zalo (ZALO_IMAGE_HOSTS)"
        elif not ocr_on:
            status, source, reason = "no_ocr", None, "máy chủ chưa bật OCR (OCR_SPACE_API_KEY)"
        else:
            status, source = "downloading", None
        cur = conn.execute(
            "INSERT OR IGNORE INTO zalo_images(message_id, url, description, status, text, source, note, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)", (mid, url, desc, status, text, source, reason, now))
        if cur.rowcount == 0:
            counts["duplicate"] += 1
            continue
        iid = cur.lastrowid
        if status == "downloading":
            fetch.append((iid, url))  # đếm sau khi tải (queued_ocr / not_downloaded)
            continue
        if reason:
            to_read.append({"image_id": iid, "message_id": mid, "url": url, "description": desc, "reason": reason})
        counts[{"ok": "read_by_claude", "described": "described"}.get(status, "not_downloaded")] += 1


def _fetch_images(fetch: list[tuple[int, str]], to_read: list[dict], counts: dict[str, int]) -> None:
    """Tải song song các ảnh cần OCR (ngoài giao dịch CSDL), rồi đưa vào hàng đợi OCR."""
    if not fetch:
        return

    def get(item: tuple[int, str]) -> tuple[int, str, bytes | None, str | None]:
        try:
            return item[0], item[1], download_image(item[1]), None
        except ValueError as e:
            return item[0], item[1], None, str(e)

    with ThreadPoolExecutor(max_workers=4) as ex:
        results = list(ex.map(get, fetch))
    now = _iso(_now_dt())
    with connect() as conn:
        for iid, url, data, err in results:
            if data is not None:
                conn.execute("UPDATE zalo_images SET status='ocr_pending', data=?, next_try_at=? WHERE id=?",
                             (data, now, iid))
                counts["queued_ocr"] += 1
            else:
                conn.execute("UPDATE zalo_images SET status='download_failed', note=? WHERE id=?", (err, iid))
                r = conn.execute("SELECT message_id, description FROM zalo_images WHERE id=?", (iid,)).fetchone()
                counts["not_downloaded"] += 1
                if r:
                    to_read.append({"image_id": iid, "message_id": r["message_id"], "url": url,
                                    "description": r["description"], "reason": err})


def save_image_text(image_id: int, text: str, description: str | None = None) -> dict:
    """Claude tự đọc ảnh (máy chủ không tải / OCR được) -> lưu chữ / số liệu đọc được vào ảnh đó."""
    text = _clip(text)
    if not text:
        raise ValueError("text rỗng")
    with connect() as conn:
        r = conn.execute("SELECT message_id, description FROM zalo_images WHERE id=?", (image_id,)).fetchone()
        if not r:
            raise ValueError(f"Không có ảnh image_id={image_id}")
        conn.execute("UPDATE zalo_images SET status='ok', text=?, source='claude', description=?, data=NULL, "
                     "note=NULL WHERE id=?", (text, _clip(description, 500) or r["description"], image_id))
        _index(conn, r["message_id"])
    return {"image_id": image_id, "message_id": r["message_id"], "status": "ok"}


def _images_for(conn: sqlite3.Connection, ids: list[int], text_chars: int | None = None) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    if not ids:
        return out
    q = ",".join("?" * len(ids))
    for i in conn.execute(f"SELECT id, message_id, description, status, text, source, note FROM zalo_images "
                          f"WHERE message_id IN ({q}) ORDER BY id", ids):
        d = dict(i)
        mid = d.pop("message_id")
        if text_chars is not None and d["text"] and len(d["text"]) > text_chars:
            d["text"] = d["text"][:text_chars] + "…"
        out.setdefault(mid, []).append({k: v for k, v in d.items() if v is not None})
    return out
