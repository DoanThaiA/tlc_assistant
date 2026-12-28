"""Chữ soạn thảo <-> khối nội dung của trang hướng dẫn (admin sửa bằng chữ, trang hiển thị bằng khối).

    ## Tiêu đề nhỏ              1. danh sách có số          - danh sách chấm
    | Cột 1 | Cột 2 |           (bảng: dòng đầu là tiêu đề cột; dấu | trong ô viết là \\|)
    !xanh Tiêu đề: nội dung     (khung ghi chú; !xanh / !vàng / !đỏ; !vàng[admin] = chỉ admin thấy)
    ![chú thích](anh.webp)      {{thong-tin}} = bảng Thông tin truy cập
Dòng khác là đoạn văn, mỗi dòng một đoạn.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Callable

_TONES = {"xanh": "primary", "vàng": "warn", "đỏ": "danger"}
_TONE_NAMES = {v: k for k, v in _TONES.items()}
_INFO = "{{thong-tin}}"
_IMG = re.compile(r"!\[(.*)\]\(([a-z0-9-]+\.webp)\)")
_NOTE = re.compile(r"!(xanh|vàng|đỏ)(\[admin\])?\s+(?:([^:]{1,80}):\s*)?(.*)")
_OL, _UL = re.compile(r"\d{1,3}[.)]\s+(.+)"), re.compile(r"[-•*]\s+(.+)")
_RULE = re.compile(r"\|[\s:|-]+\|?")


def _cells(line: str) -> list[str]:
    inner = line.strip()[1:]
    if inner.endswith("|") and not inner.endswith("\\|"):
        inner = inner[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", inner)]


def parse(text: str, size: Callable[[str], tuple[int, int] | None]) -> list[dict]:
    blocks: list[dict] = []
    prev = ""  # loại của dòng ngay trước; dòng trống = kết thúc danh sách / bảng
    for raw in unicodedata.normalize("NFC", text).splitlines():
        line = raw.strip()
        kind = ""
        if not line:
            pass
        elif line == _INFO:
            blocks.append({"kind": "info"})
        elif line.startswith("## "):
            blocks.append({"kind": "h", "text": line[3:].strip()})
        elif m := _IMG.fullmatch(line):
            wh = size(m[2])
            if wh:
                blocks.append({"kind": "img", "name": m[2], "width": wh[0], "height": wh[1], "caption": m[1]})
            else:
                blocks.append({"kind": "p", "text": f"(Không tìm thấy ảnh {m[2]})"})
        elif m := _NOTE.fullmatch(line):
            blocks.append({"kind": "note", "title": (m[3] or "").strip(), "text": m[4], "tone": _TONES[m[1]],
                           **({"role": "admin"} if m[2] else {})})
        elif line.startswith("|"):
            kind = "table"
            if prev != kind:
                blocks.append({"kind": "table", "head": _cells(line), "rows": []})
            elif not _RULE.fullmatch(line):
                head = blocks[-1]["head"]
                cells = _cells(line)
                blocks[-1]["rows"].append((cells + [""] * len(head))[:max(len(head), len(cells))])
        elif m := _OL.fullmatch(line) or _UL.fullmatch(line):
            kind = "ol" if line[0].isdigit() else "ul"
            if prev != kind:
                blocks.append({"kind": kind, "items": []})
            blocks[-1]["items"].append(m[1])
        else:
            blocks.append({"kind": "p", "text": line})
        prev = kind
    return blocks


def to_text(blocks: list[dict]) -> str:
    def row(cells: list[str]) -> str:
        return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"

    out = []
    for b in blocks:
        k = b["kind"]
        if k == "p":
            out.append(b["text"])
        elif k == "h":
            out.append("## " + b["text"])
        elif k == "ol":
            out.append("\n".join(f"{i}. {t}" for i, t in enumerate(b["items"], 1)))
        elif k == "ul":
            out.append("\n".join("- " + t for t in b["items"]))
        elif k == "table":
            out.append("\n".join([row(b["head"]), *map(row, b["rows"])]))
        elif k == "note":
            only = "[admin]" if b.get("role") == "admin" else ""
            out.append(f"!{_TONE_NAMES[b['tone']]}{only} {b['title']}: {b['text']}")
        elif k == "img":
            out.append(f"![{b['caption']}]({b['name']})")
        elif k == "info":
            out.append(_INFO)
    return "\n\n".join(out)
