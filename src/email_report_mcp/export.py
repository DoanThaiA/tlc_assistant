"""Xuất Word (.docx) và PDF từ văn bản viết kiểu Markdown đơn giản của trợ lý: ### tiêu đề, **đậm**, "- " danh sách, bảng | |.

Liên kết nguồn như [Huy, 25/12](email:123) chỉ mở được trên web nên in thành chữ (Huy, 25/12).
PDF nhúng phông chữ có tiếng Việt sẵn trên máy: Times New Roman (Windows, macOS) hoặc Liberation Serif (Docker, xem Dockerfile).
"""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

from .db import nfc

MAX_CHARS = 200_000
TYPES = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "pdf": "application/pdf"}
_FONTS = [                                    # thường, đậm, nghiêng, đậm nghiêng
    ("C:/Windows/Fonts", ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf")),
    *((d, tuple(f"LiberationSerif-{s}.ttf" for s in ("Regular", "Bold", "Italic", "BoldItalic"))) for d in (
        "/usr/share/fonts/truetype/liberation", "/usr/share/fonts/truetype/liberation2", "/usr/share/fonts/liberation-serif", "/usr/share/fonts/liberation")),
    ("/System/Library/Fonts/Supplemental", tuple(f"Times New Roman{s}.ttf" for s in ("", " Bold", " Italic", " Bold Italic"))),
]
_ITEM = re.compile(r"^(\s*)([-*•]|\d+[.)])\s+(.*)")
_RULE = re.compile(r"^\s*\|?[\s:|-]*-[\s:|-]*$")
_INLINE = re.compile(r"\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^)\s]+)\)")
_INTERNAL = re.compile(r"^(email|zalo|task|meeting|customer|journal|page):")

Span = tuple[str, str]                        # (chữ, kiểu): "" | "b" | "i"


# --- Đọc văn bản ----------------------------------------------------------------------------------------------------------
def spans(text: str, style: str = "") -> list[Span]:
    out: list[Span] = []
    last = 0
    for m in _INLINE.finditer(text):
        out.append((text[last:m.start()], style))
        if m[1] is not None:
            out += spans(m[1], "b")
        elif m[2] is not None:
            out.append((m[2], style))
        elif m[4].startswith("page:"):
            pass                              # "Mở trang ..." không có nghĩa trên giấy
        elif _INTERNAL.match(m[4]):
            source = m[4].startswith(("email:", "zalo:")) or re.search(r", \d\d/\d\d$", m[3])     # nguồn trích dẫn, không phải tên việc, tên khách
            out.append((f"({m[3]})", "i") if source else (m[3], style))
        else:
            out.append((m[3] if m[3] == m[4] else f"{m[3]} ({m[4]})", style))
        last = m.end()
    out.append((text[last:], style))
    return [(t, s) for t, s in out if t]


def _cells(line: str) -> list[list[Span]]:
    return [spans(c.strip()) for c in re.sub(r"^\||\|$", "", line.strip()).split("|")]


def blocks(text: str) -> list[dict]:
    """[{kind: head|item|table|para, ...}]. Mỗi dòng thường là một đoạn: công văn xuống dòng ở đâu giữ ở đó."""
    lines, out, i = nfc(text).replace("\r", "").split("\n"), [], 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line.strip():
            if out:
                out[-1]["gap"] = True         # dòng trống: cách đoạn
        elif m := re.match(r"^#{1,4}\s+(.*)", line):
            out.append({"kind": "head", "spans": spans(m[1])})
        elif line.strip().startswith("|") and i < len(lines) and "|" in lines[i] and _RULE.match(lines[i]):
            align = ["R" if re.fullmatch(r"-+:", c.strip()) else "L" for c in re.sub(r"^\||\|$", "", lines[i].strip()).split("|")]
            rows = [_cells(line)]
            i += 1
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_cells(lines[i]))
                i += 1
            width = len(rows[0])
            out.append({"kind": "table", "align": (align + ["L"] * width)[:width], "rows": [(r + [[]] * width)[:width] for r in rows]})
        elif m := _ITEM.match(line):
            body = m[3]
            while i < len(lines) and re.match(r"^\s{2,}\S", lines[i]) and not _ITEM.match(lines[i]):
                body += " " + lines[i].strip()
                i += 1
            out.append({"kind": "item", "mark": m[2] if m[2][0].isdigit() else "–", "level": min(len(m[1]) // 2, 2), "spans": spans(body)})
        else:
            out.append({"kind": "para", "spans": spans(line.strip())})
    return out


def _clean(text: str) -> str:
    """Bỏ ký tự điều khiển: Word từ chối mở file có chúng."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]", "", text)


# --- Word ------------------------------------------------------------------------------------------------------------------
def _docx(title: str, body: list[dict]) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH as ALIGN
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    doc = Document()
    page = doc.sections[0]                    # khổ A4, lề theo thể thức văn bản hành chính
    page.page_width, page.page_height = Cm(21), Cm(29.7)
    page.left_margin, page.right_margin, page.top_margin, page.bottom_margin = Cm(3), Cm(1.5), Cm(2), Cm(2)
    for name, size in (("Normal", 13), ("Title", 16), ("Heading 2", 14)):
        st = doc.styles[name]
        st.font.name, st.font.size, st.font.color.rgb = "Times New Roman", Pt(size), RGBColor(0, 0, 0)
        fonts = st.element.get_or_add_rPr().get_or_add_rFonts()
        for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            fonts.set(qn(a), "Times New Roman")
        for a in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
            fonts.attrib.pop(qn(a), None)
        st.font.bold = name != "Normal"
    doc.core_properties.title, doc.core_properties.author = title[:250], ""

    def fill(p: Any, parts: list[Span], bold: bool = False) -> Any:
        for t, s in parts:
            run = p.add_run(t)
            run.bold, run.italic = bold or s == "b" or None, s == "i" or None
        return p

    if title:
        p = doc.add_paragraph(title, style="Title")
        p.alignment, p.paragraph_format.space_after = ALIGN.CENTER, Pt(12)
        for border in p.style.element.findall(".//" + qn("w:pBdr")):       # kiểu Title có sẵn gạch chân màu xanh
            border.getparent().remove(border)
    for b in body:
        if b["kind"] == "table":
            t = doc.add_table(rows=0, cols=len(b["align"]), style="Table Grid")
            for n, row in enumerate(b["rows"]):
                for cell, parts, align in zip(t.add_row().cells, row, b["align"]):
                    p = fill(cell.paragraphs[0], parts, bold=n == 0)
                    p.alignment, p.paragraph_format.space_after = ALIGN.RIGHT if align == "R" else ALIGN.LEFT, Pt(0)
            doc.add_paragraph().paragraph_format.space_after = Pt(0)
            continue
        if b["kind"] == "head":
            p = fill(doc.add_paragraph(style="Heading 2"), b["spans"], bold=True)
            p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(12), Pt(4)
            continue
        p = doc.add_paragraph()
        if b["kind"] == "item":
            left = Cm(0.8 * (b["level"] + 1))
            p.paragraph_format.left_indent, p.paragraph_format.first_line_indent = left, Cm(-0.6)
            p.paragraph_format.tab_stops.add_tab_stop(left)
            p.add_run(b["mark"] + "\t")
        fill(p, b["spans"])
        p.paragraph_format.space_after = Pt(9 if b.get("gap") else 3)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


# --- PDF -------------------------------------------------------------------------------------------------------------------
def fonts() -> list[Path] | None:
    for folder, names in _FONTS:
        found = [Path(folder) / n for n in names]
        if all(p.is_file() for p in found):
            return found
    return None


def _pdf(title: str, body: list[dict]) -> bytes:
    from fpdf import FPDF
    from fpdf.enums import XPos, YPos
    from fpdf.fonts import FontFace

    files = fonts()
    if not files:
        raise ValueError("Máy chủ chưa có phông chữ tiếng Việt để tạo PDF (cần Times New Roman hoặc Liberation Serif). Hãy tải bản Word.")

    class Page(FPDF):
        def footer(self) -> None:
            if self.page_no() > 1:            # trang đầu không đánh số
                self.set_y(-13)
                self.set_font("vn", "", 10)
                self.cell(0, 6, str(self.page_no()), align="C")

    pdf = Page(format="A4")
    for style, path in zip(("", "B", "I", "BI"), files):
        pdf.add_font("vn", style, str(path))
    pdf.set_margins(25, 20, 15)
    pdf.set_auto_page_break(True, 20)
    pdf.set_title(title)
    pdf.add_page()

    def flow(parts: list[Span], size: float, line: float, bold: bool = False) -> None:
        for t, s in parts:
            pdf.set_font("vn", "B" if bold or s == "b" else "I" if s == "i" else "", size)
            pdf.write(line, t)
        pdf.ln(line)

    if title:
        pdf.set_font("vn", "B", 16)
        pdf.multi_cell(0, 8, title, align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(3)
    for b in body:
        if b["kind"] == "head":
            if pdf.will_page_break(20):       # tiêu đề không đứng một mình cuối trang
                pdf.add_page()
            pdf.ln(2.5)
            flow(b["spans"], 14, 7, bold=True)
            pdf.ln(0.5)
        elif b["kind"] == "table":
            size = 12 if len(b["align"]) < 6 else 10
            pdf.set_font("vn", "", size)
            widest = [min(60, max(12.0, *(pdf.get_string_width("".join(t for t, _ in r[i])) + 5 for r in b["rows"]))) for i in range(len(b["align"]))]
            with pdf.table(col_widths=tuple(widest), text_align=tuple("RIGHT" if a == "R" else "LEFT" for a in b["align"]), line_height=size / 2,
                           headings_style=FontFace(emphasis="BOLD"), padding=1, align="LEFT") as table:
                for r in b["rows"]:
                    row = table.row()
                    for parts in r:
                        row.cell("".join(t for t, _ in parts))
            pdf.ln(3)
        else:
            left = 25.0
            if b["kind"] == "item":
                left += 7 * (b["level"] + 1)
                pdf.set_font("vn", "", 13)
                pdf.set_x(left - 6)
                pdf.write(6.5, b["mark"])
                pdf.set_left_margin(left)
                pdf.set_x(left)
            flow(b["spans"], 13, 6.5)
            pdf.set_left_margin(25)
            pdf.set_x(25)
            pdf.ln(3 if b.get("gap") else 1)
    return bytes(pdf.output())


def render(fmt: str, title: str | None, text: str | None) -> tuple[str, str, bytes]:
    """(tên file, loại, nội dung)."""
    if fmt not in TYPES:
        raise ValueError(f"Định dạng phải là một trong: {', '.join(TYPES)}")
    name, text = " ".join(_clean(nfc(str(title or ""))).split())[:200], _clean(str(text or ""))
    if not text.strip():
        raise ValueError("Văn bản đang trống")
    if len(text) > MAX_CHARS:
        raise ValueError(f"Văn bản dài quá {MAX_CHARS:,} ký tự".replace(",", "."))
    # Văn bản tự có tiêu đề riêng (THÔNG BÁO...) thì không in thêm tên file lên đầu
    first = next(x for x in text.splitlines() if x.strip()).strip()
    own = first.isupper() and len(first) < 90
    body = blocks(text)
    if own:
        body = body[1:]
    head = first.strip("*# ") if own else name
    data = (_docx if fmt == "docx" else _pdf)(head, body)
    file = re.sub(r'[\\/:*?"<>|]+', " -", name or head).strip(" .-") or "Van ban"
    return f"{' '.join(file.split())[:120]}.{fmt}", TYPES[fmt], data
