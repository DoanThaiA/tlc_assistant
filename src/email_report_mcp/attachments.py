"""Trích văn bản từ file đính kèm email (Apps Script gửi nội dung file dạng base64).

Hỗ trợ: PDF (có lớp chữ), Word .docx/.docm/.dotx và Word 97-2003 .doc, Excel .xlsx/.xlsm/.xltx/.xls,
PowerPoint .pptx, OpenDocument .odt/.ods/.odp, RTF, CSV/TXT/MD/JSON/XML, HTML,
THƯ ĐÍNH KÈM .eml / .msg (thư được "chuyển tiếp dưới dạng tệp đính kèm": đọc người gửi, ngày, tiêu đề, nội dung
và cả file đính kèm bên trong) và file nén .zip (đọc từng file bên trong).
Nhận dạng theo nội dung file (chữ ký đầu file), không chỉ theo đuôi: file đặt sai đuôi / không có đuôi vẫn đọc được.
PDF scan (không có lớp chữ) và ảnh (jpg/png/gif/bmp/tiff/webp): OCR bằng OCR.space khi có OCR_SPACE_API_KEY —
chạy nền (ocr.py), lúc nhận mail chỉ đánh dấu status = ocr_pending.
Chỉ lưu VĂN BẢN đã trích (không lưu file gốc) vào reports.attachments:
    {name, mime_type, size, status, text, chars, truncated, note}
File nằm BÊN TRONG thư đính kèm / file zip được lưu thành mục riêng, tên "<file cha> › <file con>".
status: ok | ocr_pending (đang chờ OCR) | no_text (vd PDF scan khi chưa bật OCR) | unsupported | too_large | error
        | name_only (client chỉ gửi tên). ocr = true nếu văn bản có được nhờ OCR.
"""

from __future__ import annotations

import base64
import binascii
import csv
import io
import re
import struct
import threading
import zipfile
from datetime import datetime, timedelta, timezone
from typing import Any

MAX_FILE_BYTES = 15 * 1024 * 1024        # file lớn hơn: không đọc
MAX_UNZIPPED_BYTES = 100 * 1024 * 1024   # chống "zip bomb" với docx/xlsx/pptx/zip
MAX_ZIP_RATIO = 100                      # phần giải nén > 5 MB mà nén hơn 100 lần = bất thường
MAX_TEXT_CHARS = 60_000                  # văn bản lưu tối đa mỗi file
MAX_PDF_PAGES = 300
MAX_SHEET_ROWS = 5_000
MAX_CHILDREN = 30                        # số file con tối đa tách ra từ 1 thư đính kèm / file zip
MAX_DEPTH = 3                            # thư trong thư trong thư...
CHILD_SEP = " › "

STATUS_LABEL = {
    "ok": "đã đọc",
    "ocr_pending": "đang chờ OCR (đọc chữ trong ảnh)",
    "no_text": "không có chữ",
    "unsupported": "định dạng chưa hỗ trợ",
    "too_large": "file quá lớn",
    "error": "lỗi đọc file",
    "name_only": "chỉ có tên file",
}

_TEXT_EXT = {"txt", "csv", "tsv", "md", "json", "xml", "log"}
_IMAGE_EXT = {"jpg", "jpeg", "png", "gif", "bmp", "tif", "tiff", "webp"}
_HTML_EXT = {"htm", "html"}
_DOCX_EXT = {"docx", "docm", "dotx", "dotm"}
_XLSX_EXT = {"xlsx", "xlsm", "xltx", "xltm"}
_PPTX_EXT = {"pptx", "pptm", "ppsx", "potx"}
_ODF_EXT = {"odt", "ods", "odp"}
OCR_MIN_TEXT_PER_PAGE = 30  # PDF trung bình ít hơn số ký tự này mỗi trang = coi là bản scan -> OCR
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def _ext(name: str) -> str:
    m = re.search(r"\.([A-Za-z0-9]{1,5})$", name or "")
    return m.group(1).lower() if m else ""


def _decode_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16"):
        try:
            if enc == "utf-16" and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
                continue
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    for enc in ("cp1258", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _check_zip(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            total = sum(i.file_size for i in z.infolist())
            packed = sum(i.compress_size for i in z.infolist())
    except zipfile.BadZipFile as e:
        raise ValueError("file hỏng hoặc không đúng định dạng") from e
    if total > MAX_UNZIPPED_BYTES or (total > 5 * 1024 * 1024 and total > MAX_ZIP_RATIO * max(1, packed)):
        raise ValueError("file giải nén quá lớn")


def _xml(data: bytes) -> Any:
    from lxml import etree

    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True, recover=True)
    return etree.fromstring(data, parser=parser)


# ---------------------------------------------------------------------------
# Bảng tính
# ---------------------------------------------------------------------------
def _num(v: float) -> str:
    if v.is_integer():
        return str(int(v))
    return f"{round(v, 9):.15g}"


def _cell(v: Any, fmt: str | None = None) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        if fmt and "%" in fmt:  # ô định dạng phần trăm: 0.8 -> 80%
            return _num(round(float(v) * 100, 6)) + "%"
        return _num(float(v)) if isinstance(v, float) else str(v)
    if hasattr(v, "strftime"):
        try:
            return v.strftime("%d/%m/%Y") if not getattr(v, "hour", 0) and not getattr(v, "minute", 0) \
                else v.strftime("%d/%m/%Y %H:%M")
        except ValueError:
            return str(v)
    return str(v).strip()


def _rows_text(rows: Any, out: list[str], budget: list[int]) -> None:
    n = 0
    for row in rows:
        cells = [c.strip() if isinstance(c, str) else _cell(c) for c in row]
        while cells and not cells[-1]:
            cells.pop()
        if not any(cells):
            continue
        line = " | ".join(cells)
        out.append(line)
        budget[0] -= len(line) + 1
        n += 1
        if n >= MAX_SHEET_ROWS or budget[0] <= 0:
            out.append("…[còn nữa, đã cắt]")
            break


def _xlsx(data: bytes) -> str:
    from openpyxl import load_workbook

    _check_zip(data)
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    out: list[str] = []
    budget = [MAX_TEXT_CHARS]
    try:
        for ws in wb.worksheets:
            if budget[0] <= 0:
                break
            hidden = " (sheet ẩn)" if getattr(ws, "sheet_state", "visible") != "visible" else ""
            out.append(f"## Sheet: {ws.title}{hidden}")
            if hasattr(ws, "reset_dimensions"):
                ws.reset_dimensions()  # kích thước khai báo sai (file do phần mềm khác xuất) -> đọc thiếu dòng
            rows = ([_cell(getattr(c, "value", None), getattr(c, "number_format", None)) for c in row]
                    for row in ws.iter_rows())
            _rows_text(rows, out, budget)
    finally:
        wb.close()
    return "\n".join(out)


def _xls(data: bytes) -> str:
    import xlrd

    book = xlrd.open_workbook(file_contents=data, on_demand=True, formatting_info=False)
    out: list[str] = []
    budget = [MAX_TEXT_CHARS]
    for sh in book.sheets():
        if budget[0] <= 0:
            break
        out.append(f"## Sheet: {sh.name}")
        rows = []
        for r in range(sh.nrows):
            row = []
            for c in range(sh.ncols):
                cell = sh.cell(r, c)
                if cell.ctype == xlrd.XL_CELL_DATE:
                    try:
                        row.append(xlrd.xldate.xldate_as_datetime(cell.value, book.datemode))
                        continue
                    except Exception:  # noqa: BLE001
                        pass
                row.append(cell.value)
            rows.append(row)
        _rows_text(rows, out, budget)
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Word .docx (đọc thẳng XML: giữ thứ tự đoạn văn / bảng, cả bảng lồng nhau, khung chữ (text box), nội dung trong
# content control, siêu liên kết, phần sửa đổi được theo dõi; bỏ văn bản đã xoá)
# ---------------------------------------------------------------------------
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_W_SKIP = {_W + "pPr", _W + "rPr", _W + "tblPr", _W + "tcPr", _W + "trPr", _W + "sectPr", _W + "moveFrom",
           _W + "del", _W + "instrText", _W + "delText", _MC_FALLBACK}
_W_WRAPPERS = {_W + "sdt", _W + "sdtContent", _W + "customXml", _W + "smartTag", _W + "ins", _W + "moveTo"}


def _w_inline(el: Any, out: list[str]) -> None:
    for ch in el:
        tag = ch.tag
        if not isinstance(tag, str) or tag in _W_SKIP:
            continue
        if tag == _W + "t":
            out.append(ch.text or "")
        elif tag == _W + "tab":
            out.append("\t")
        elif tag in (_W + "br", _W + "cr"):
            out.append("\n")
        elif tag == _W + "noBreakHyphen":
            out.append("-")
        elif tag == _W + "p":  # đoạn văn trong khung chữ
            out.append("\n")
            _w_inline(ch, out)
        elif tag == _W + "tc":
            _w_inline(ch, out)
            out.append(" | ")
        elif tag == _W + "tr":
            _w_inline(ch, out)
            out.append("\n")
        else:
            _w_inline(ch, out)


def _w_find(el: Any, name: str) -> Any:
    """Con trực tiếp tên `name`, nhìn xuyên qua các lớp bọc (content control...)."""
    for ch in el:
        if ch.tag == _W + name:
            yield ch
        elif ch.tag in _W_WRAPPERS:
            yield from _w_find(ch, name)


def _w_blocks(el: Any, out: list[str]) -> None:
    for ch in el:
        tag = ch.tag
        if not isinstance(tag, str) or tag in _W_SKIP:
            continue
        if tag == _W + "p":
            buf: list[str] = []
            _w_inline(ch, buf)
            t = "".join(buf).strip()
            if t:
                out.append(t)
        elif tag == _W + "tbl":
            for tr in _w_find(ch, "tr"):
                cells: list[str] = []
                for tc in _w_find(tr, "tc"):
                    sub: list[str] = []
                    _w_blocks(tc, sub)
                    cells.append(" ".join(s.replace("\n", " ") for s in sub).strip())
                while cells and not cells[-1]:
                    cells.pop()
                if any(cells):
                    out.append(" | ".join(cells))
        else:
            _w_blocks(ch, out)


def _docx_main_part(z: zipfile.ZipFile) -> str:
    try:
        rels = _xml(z.read("_rels/.rels"))
        for r in rels:
            if str(r.get("Type", "")).endswith("/officeDocument"):
                return str(r.get("Target")).lstrip("/")
    except KeyError:
        pass
    return "word/document.xml"


def _docx(data: bytes) -> str:
    _check_zip(data)
    out: list[str] = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        main = _docx_main_part(z)
        root = _xml(z.read(main))
        body = root.find(_W + "body")
        _w_blocks(body if body is not None else root, out)
        # Chú thích cuối trang / cuối tài liệu
        notes: list[str] = []
        for part in ("word/footnotes.xml", "word/endnotes.xml"):
            if part in z.namelist():
                _w_blocks(_xml(z.read(part)), notes)
        if notes:
            out.append("## Chú thích")
            out.extend(notes)
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Word 97-2003 .doc (đọc bảng "piece table" trong luồng WordDocument)
# ---------------------------------------------------------------------------
def _doc_clean(t: str) -> str:
    out: list[str] = []
    stack: list[bool] = []  # mỗi trường (field): True = đang ở phần mã lệnh (ẩn), False = phần kết quả (hiện)
    for ch in t:
        if ch == "\x13":
            stack.append(True)
        elif ch == "\x14":
            if stack:
                stack[-1] = False
        elif ch == "\x15":
            if stack:
                stack.pop()
        elif not any(stack):
            out.append(ch)
    s = "".join(out)
    s = s.replace("\x07\r\x07", "\n").replace("\x07\x07", "\n").replace("\x07", " | ")
    s = s.replace("\r", "\n").replace("\x0b", "\n").replace("\x0c", "\n").replace("\x1e", "-").replace("\x1f", "")
    return re.sub(r"[\x00-\x08\x0e-\x1d]", "", s)


def _doc(data: bytes) -> str:
    import olefile

    ole = olefile.OleFileIO(data)
    try:
        if not ole.exists("WordDocument"):
            raise ValueError("không phải file Word 97-2003")
        wd = ole.openstream("WordDocument").read()
        if len(wd) < 0x1AA or struct.unpack_from("<H", wd, 0)[0] != 0xA5EC:
            raise ValueError("file Word hỏng hoặc định dạng quá cũ")
        flags = struct.unpack_from("<H", wd, 0x0A)[0]
        if flags & 0x0100:
            raise ValueError("file Word có mật khẩu")
        tname = "1Table" if flags & 0x0200 else "0Table"
        if not ole.exists(tname):
            raise ValueError("file Word hỏng (thiếu bảng dữ liệu)")
        tbl = ole.openstream(tname).read()
        ccp = struct.unpack_from("<8i", wd, 0x4C)  # ccpText, ccpFtn, ccpHdd, (dự phòng), ccpAtn, ccpEdn, ccpTxbx, ...
        fc_clx, lcb_clx = struct.unpack_from("<II", wd, 0x01A2)
    finally:
        ole.close()
    clx = tbl[fc_clx:fc_clx + lcb_clx]
    i = 0
    while i < len(clx) and clx[i] == 0x01:  # Prc: bỏ qua
        i += 3 + struct.unpack_from("<H", clx, i + 1)[0]
    if i >= len(clx) or clx[i] != 0x02:
        raise ValueError("không đọc được cấu trúc văn bản Word")
    lcb = struct.unpack_from("<I", clx, i + 1)[0]
    plc = clx[i + 5:i + 5 + lcb]
    n = (lcb - 4) // 12
    cps = struct.unpack_from(f"<{n + 1}I", plc, 0)
    parts: list[str] = []
    for k in range(n):
        fc_raw = struct.unpack_from("<I", plc, (n + 1) * 4 + k * 8 + 2)[0]
        cnt = cps[k + 1] - cps[k]
        if cnt <= 0:
            continue
        if fc_raw & 0x40000000:  # ký tự 1 byte (cp1252)
            fc = (fc_raw & 0x3FFFFFFF) // 2
            parts.append(wd[fc:fc + cnt].decode("cp1252", errors="replace"))
        else:  # UTF-16
            fc = fc_raw & 0x3FFFFFFF
            parts.append(wd[fc:fc + 2 * cnt].decode("utf-16-le", errors="replace"))
    full = "".join(parts)
    main_len, ftn_len = max(ccp[0], 0), max(ccp[1], 0)
    out = [_doc_clean(full[:main_len] if main_len else full)]
    if ftn_len:
        out += ["## Chú thích", _doc_clean(full[main_len:main_len + ftn_len])]
    txbx_start = main_len + ftn_len + sum(max(x, 0) for x in ccp[2:6])
    if ccp[6] > 0:
        out += ["## Khung chữ", _doc_clean(full[txbx_start:txbx_start + ccp[6]])]
    return "\n".join(out)


# ---------------------------------------------------------------------------
# PowerPoint, PDF, CSV, HTML, RTF, OpenDocument
# ---------------------------------------------------------------------------
def _pptx_shapes(shapes: Any, out: list[str]) -> None:
    for shape in shapes:
        if getattr(shape, "shape_type", None) == 6 and hasattr(shape, "shapes"):  # nhóm hình
            _pptx_shapes(shape.shapes, out)
            continue
        if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
            t = shape.text_frame.text.strip()
            if t:
                out.append(t)
        if getattr(shape, "has_table", False) and shape.has_table:
            for row in shape.table.rows:
                out.append(" | ".join(c.text.strip() for c in row.cells))


def _pptx(data: bytes) -> str:
    from pptx import Presentation

    _check_zip(data)
    prs = Presentation(io.BytesIO(data))
    out: list[str] = []
    for i, slide in enumerate(prs.slides, 1):
        out.append(f"## Slide {i}")
        _pptx_shapes(slide.shapes, out)
        if slide.has_notes_slide:
            note = (slide.notes_slide.notes_text_frame.text or "").strip() \
                if slide.notes_slide.notes_text_frame is not None else ""
            if note:
                out.append(f"(Ghi chú: {note})")
    return "\n".join(out)


_pdf_state = threading.local()  # số trang PDF vừa đọc (dùng ngay trong extract, cùng luồng)


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as e:  # noqa: BLE001
            raise ValueError("PDF có mật khẩu") from e
    out: list[str] = []
    total = 0
    _pdf_state.pages = len(reader.pages)
    for i, page in enumerate(reader.pages):
        if i >= MAX_PDF_PAGES or total > MAX_TEXT_CHARS:
            out.append("…[còn nữa, đã cắt]")
            break
        try:
            t = (page.extract_text() or "").strip()
        except Exception:  # noqa: BLE001  (1 trang lỗi không làm mất cả file)
            t = ""
        if t:
            out.append(t)
            total += len(t)
    return "\n\n".join(out)


def _csv(data: bytes) -> str:
    text = _decode_text(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
        rows = csv.reader(io.StringIO(text), dialect)
        out: list[str] = []
        _rows_text(rows, out, [MAX_TEXT_CHARS])
        return "\n".join(out)
    except csv.Error:
        return text


def _html(data: bytes) -> str:
    from .ingest import html_to_text

    return html_to_text(_decode_text(data))


_RTF_TOKEN = re.compile(r"\\([a-z]{1,32})(-?\d{1,10})?[ ]?|\\'([0-9a-f]{2})|\\([^a-z])|([{}])|[\r\n]+|(.)", re.I | re.S)
_RTF_SKIP = set("""aftncn aftnsep aftnsepc annotation atnauthor atndate atnicn atnid atnparent atnref atntime
atrfend atrfstart author background bkmkend bkmkstart blipuid buptim category colorschememapping colortbl comment
company creatim datafield datastore defchp defpap do doccomm docvar dptxbxtext ebcend ebcstart factoidname falt
fchars ffdeftext ffentrymcr ffexitmcr ffformat ffhelptext ffl ffname ffstattext fldinst file filetbl fldtype fname
fontemb fontfile fonttbl footer footerf footerl footerr footnote formfield ftncn ftnsep ftnsepc g generator gridtbl
header headerf headerl headerr hl hlfr hlinkbase hlloc hlsrc hsv htmltag info keycode keywords latentstyles lchars
levelnumbers leveltext lfolevel linkval list listlevel listname listoverride listoverridetable listpicture
liststylename listtable listtext lsdlockedexcept macc maccPr mailmerge manager mmath mmathPr nesttableprops
nextfile nonesttables objalias objclass objdata object objname objsect objtime oldcprops oldpprops oldsprops
oldtprops oleclsid operator panose password passwordhash pgp pgptbl picprop pict pn pnseclvl pntext pntxta pntxtb
printim private propname protend protstart protusertbl pxe result revtbl revtim rsidtbl rxe shp shpgrp shpinst
shppict shprslt sn sp staticval stylesheet subject sv svb tc template themedata title txe ud upr userprops
wgrffmtfilter windowcaption writereservation writereservhash xe xform xmlattrname xmlattrvalue xmlclose xmlname
xmlnstbl xmlopen""".split())
_RTF_CHARS = {"par": "\n", "sect": "\n\n", "page": "\n\n", "line": "\n", "tab": "\t", "emdash": "\u2014",
              "endash": "\u2013", "emspace": "\u2003", "enspace": "\u2002", "qmspace": "\u2005", "bullet": "\u2022",
              "lquote": "\u2018", "rquote": "\u2019", "ldblquote": "\u201c", "rdblquote": "\u201d", "row": "\n",
              "cell": " | ", "nestcell": " | ", "nestrow": "\n"}


def _rtf(data: bytes) -> str:
    text = data.decode("latin-1")
    stack: list[tuple[int, bool]] = []
    ignorable = False
    ucskip, curskip = 1, 0
    codepage = "cp1252"
    out: list[str] = []
    pending = bytearray()  # các byte \'hh liên tiếp (giải mã cùng lúc theo bảng mã của file)

    def flush() -> None:
        if pending:
            out.append(pending.decode(codepage, errors="replace"))
            pending.clear()

    for m in _RTF_TOKEN.finditer(text):
        word, arg, hexv, char, brace, tchar = m.groups()
        if hexv:
            if curskip > 0:
                curskip -= 1
            elif not ignorable:
                pending.append(int(hexv, 16))
            continue
        flush()
        if brace:
            curskip = 0
            if brace == "{":
                stack.append((ucskip, ignorable))
            elif stack:
                ucskip, ignorable = stack.pop()
        elif char:
            curskip = 0
            if char == "~" and not ignorable:
                out.append("\xa0")
            elif char in "{}\\" and not ignorable:
                out.append(char)
            elif char == "*":
                ignorable = True
        elif word:
            curskip = 0
            if word == "ansicpg" and arg:
                try:
                    "".encode(f"cp{int(arg)}")
                    codepage = f"cp{int(arg)}"
                except LookupError:
                    pass
            elif word in _RTF_SKIP:
                ignorable = True
            elif ignorable:
                pass
            elif word in _RTF_CHARS:
                out.append(_RTF_CHARS[word])
            elif word == "uc":
                ucskip = int(arg or 1)
            elif word == "u" and arg:
                c = int(arg)
                out.append(chr(c + 0x10000 if c < 0 else c))
                curskip = ucskip
        elif tchar:
            if curskip > 0:
                curskip -= 1
            elif not ignorable:
                out.append(tchar)
    flush()
    return "".join(out)


_ODF_TEXT = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
_ODF_TABLE = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"


def _odf_inline(el: Any) -> str:
    out: list[str] = [el.text or ""]
    for ch in el:
        tag = ch.tag if isinstance(ch.tag, str) else ""
        if tag == _ODF_TEXT + "s":
            out.append(" " * int(ch.get(_ODF_TEXT + "c", "1") or 1))
        elif tag == _ODF_TEXT + "tab":
            out.append("\t")
        elif tag == _ODF_TEXT + "line-break":
            out.append("\n")
        elif tag != _ODF_TEXT + "note":
            out.append(_odf_inline(ch))
        out.append(ch.tail or "")
    return "".join(out)


def _odf_blocks(el: Any, out: list[str], budget: list[int]) -> None:
    for ch in el:
        tag = ch.tag if isinstance(ch.tag, str) else ""
        if tag in (_ODF_TEXT + "p", _ODF_TEXT + "h"):
            t = _odf_inline(ch).strip()
            if t:
                out.append(t)
        elif tag == _ODF_TABLE + "table":
            out.append(f"## Bảng: {ch.get(_ODF_TABLE + 'name') or ''}")
            rows = []
            for tr in ch.iter(_ODF_TABLE + "table-row"):
                cells = []
                for tc in tr:
                    if not isinstance(tc.tag, str) or not tc.tag.endswith("table-cell"):
                        continue
                    t = " ".join(_odf_inline(p).strip() for p in tc
                                 if p.tag in (_ODF_TEXT + "p", _ODF_TEXT + "h"))
                    rep = int(tc.get(_ODF_TABLE + "number-columns-repeated", "1") or 1)
                    cells.extend([t] * (min(rep, 50) if t else (1 if rep < 1000 else 0)))
                rows.append(cells)
            _rows_text(rows, out, budget)
        else:
            _odf_blocks(ch, out, budget)


def _odf(data: bytes) -> str:
    _check_zip(data)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        root = _xml(z.read("content.xml"))
    out: list[str] = []
    _odf_blocks(root, out, [MAX_TEXT_CHARS])
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Thư đính kèm .eml / .msg (thư được chuyển tiếp dưới dạng tệp đính kèm) và file nén .zip
# Trả về (văn bản, [file con]) — file con: {"name", "mime", "data"} hoặc {"name", "text", "children"} (đã đọc sẵn)
# ---------------------------------------------------------------------------
def _hdr(msg: Any, key: str) -> str:
    try:
        v = msg.get(key)
    except Exception:  # noqa: BLE001  (header hỏng)
        v = None
    return re.sub(r"\s+", " ", str(v)).strip() if v else ""


def _part_text(part: Any) -> str:
    try:
        content = part.get_content()
    except Exception:  # noqa: BLE001  (bảng mã lạ / hỏng)
        content = part.get_payload(decode=True) or b""
    if isinstance(content, bytes):
        content = _decode_text(content)
    if not isinstance(content, str):
        return ""
    if part.get_content_type() == "text/html":
        from .ingest import html_to_text

        content = html_to_text(content)
    return content


def _leaf_parts(part: Any) -> Any:
    if part.get_content_type() == "message/rfc822":
        yield part
    elif part.is_multipart():
        for p in part.get_payload():
            yield from _leaf_parts(p)
    else:
        yield part


def email_message_text(msg: Any, depth: int = 0) -> tuple[str, list[dict]]:
    """Văn bản 1 thư (email.message.EmailMessage): tiêu đề thư + nội dung; file đính kèm -> danh sách file con."""
    lines = []
    for label, key in (("Từ", "From"), ("Ngày", "Date"), ("Tiêu đề", "Subject"), ("Đến", "To"), ("CC", "Cc")):
        v = _hdr(msg, key)
        if v:
            lines.append(f"{label}: {v}")
    try:
        body_part = msg.get_body(preferencelist=("plain", "html"))
    except Exception:  # noqa: BLE001
        body_part = None
    body = _part_text(body_part) if body_part is not None else ""
    children: list[dict] = []
    for part in _leaf_parts(msg):
        if part is body_part:
            continue
        ctype = part.get_content_type()
        try:
            fname = part.get_filename()
        except Exception:  # noqa: BLE001
            fname = None
        disp = part.get_content_disposition()
        if ctype == "message/rfc822":
            payload = part.get_payload()
            inner = payload[0] if isinstance(payload, list) and payload else None
            if inner is None:
                continue
            if depth >= MAX_DEPTH:
                children.append({"name": fname or "thu-dinh-kem.eml", "text": "(thư lồng quá nhiều lớp)"})
                continue
            t, kids = email_message_text(inner, depth + 1)
            name = fname or ((_hdr(inner, "Subject") or "thu-dinh-kem")[:80] + ".eml")
            children.append({"name": name, "text": t, "children": kids})
            continue
        if not fname and disp != "attachment":
            if ctype in ("text/plain", "text/html") and not body.strip():
                body = _part_text(part)
            continue  # phần nội dung phụ / ảnh nhúng không tên
        if ctype.startswith("image/") and part.get("Content-ID") and disp != "attachment":
            continue  # ảnh nhúng trong nội dung (logo, chữ ký)
        try:
            data = part.get_payload(decode=True)
        except Exception:  # noqa: BLE001
            data = None
        if data:
            children.append({"name": fname or "dinh-kem", "mime": ctype, "data": data})
    return ("\n".join(lines) + "\n\n" + body).strip(), children


def _eml(data: bytes) -> tuple[str, list[dict]]:
    from email import policy
    from email.parser import BytesParser

    msg = BytesParser(policy=policy.default).parsebytes(data)
    if not msg.keys():
        raise ValueError("không phải file thư (.eml)")
    return email_message_text(msg)


def _filetime(v: int) -> datetime | None:
    if not v:
        return None
    try:
        return datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=v // 10)
    except OverflowError:
        return None


def _msg_from(ole: Any, prefix: list[str], depth: int) -> tuple[str, list[dict]]:
    def stream(pid: str) -> Any:
        return _ole_read(ole, prefix, pid)

    def as_text(v: Any) -> str:
        return v if isinstance(v, str) else (_decode_text(v) if isinstance(v, bytes) else "")

    # Ngày gửi: thuộc tính PR_CLIENT_SUBMIT_TIME (0x0039) / PR_MESSAGE_DELIVERY_TIME (0x0E06)
    sent: datetime | None = None
    props_path = prefix + ["__properties_version1.0"]
    if ole.exists("/".join(props_path)):
        props = ole.openstream(props_path).read()
        start = 32 if not prefix or depth == 0 else 24
        found: dict[int, int] = {}
        for off in range(start, len(props) - 15, 16):
            tag, _flags, value = struct.unpack_from("<IIQ", props, off)
            if tag & 0xFFFF == 0x0040:
                found[tag >> 16] = value
        sent = _filetime(found.get(0x0039) or found.get(0x0E06) or 0)
    sender_name = as_text(stream("0C1A"))
    sender = as_text(stream("5D01")) or as_text(stream("0C1F")) or as_text(stream("0065"))
    lines = []
    if sender_name or sender:
        lines.append(f"Từ: {sender_name} <{sender}>" if sender and sender_name else f"Từ: {sender_name or sender}")
    if sent:
        lines.append(f"Ngày: {sent.astimezone().strftime('%d/%m/%Y %H:%M')}")
    for label, pid in (("Tiêu đề", "0037"), ("Đến", "0E04"), ("CC", "0E03")):
        v = as_text(stream(pid)).strip()
        if v:
            lines.append(f"{label}: {v}")
    body = as_text(stream("1000"))
    if not body.strip():
        html = stream("1013")
        if html:
            from .ingest import html_to_text

            body = html_to_text(as_text(html))
    children: list[dict] = []
    seen = set()
    for path in ole.listdir(streams=True, storages=True):
        if len(path) <= len(prefix) or path[:len(prefix)] != prefix:
            continue
        sub = path[len(prefix)]
        if not sub.startswith("__attach_version1.0_#") or sub in seen:
            continue
        seen.add(sub)
        ap = prefix + [sub]
        att_name = (as_text(_ole_read(ole, ap, "3707")) or as_text(_ole_read(ole, ap, "3704"))
                    or as_text(_ole_read(ole, ap, "3001")) or "dinh-kem").strip()
        if ole.exists("/".join(ap + ["__substg1.0_3701000D"])):  # thư Outlook lồng trong thư
            if depth >= MAX_DEPTH:
                continue
            t, kids = _msg_from(ole, ap + ["__substg1.0_3701000D"], depth + 1)
            name = att_name if att_name != "dinh-kem" else "thu-dinh-kem"
            children.append({"name": name if _ext(name) else name + ".msg", "text": t, "children": kids})
            continue
        data = _ole_read(ole, ap, "3701", "0102")
        if not isinstance(data, bytes) or not data:
            continue
        mime = as_text(_ole_read(ole, ap, "370E")).strip()
        cid = as_text(_ole_read(ole, ap, "3712")).strip()
        if cid and mime.startswith("image/"):
            continue  # ảnh nhúng trong nội dung
        children.append({"name": att_name, "mime": mime, "data": data})
    return ("\n".join(lines) + "\n\n" + body).strip(), children


def _ole_read(ole: Any, prefix: list[str], pid: str, only: str | None = None) -> Any:
    for typ in ((only,) if only else ("001F", "001E", "0102")):
        path = prefix + [f"__substg1.0_{pid}{typ}"]
        if ole.exists("/".join(path)):
            raw = ole.openstream(path).read()
            if typ == "001F":
                return raw.decode("utf-16-le", errors="replace").rstrip("\x00")
            if typ == "001E":
                return _decode_text(raw).rstrip("\x00")
            return raw
    return None


def _msg(data: bytes) -> tuple[str, list[dict]]:
    import olefile

    ole = olefile.OleFileIO(data)
    try:
        return _msg_from(ole, [], 0)
    finally:
        ole.close()


def _zip_name(info: zipfile.ZipInfo) -> str:
    name = info.filename
    if not info.flag_bits & 0x800:  # tên không đánh dấu UTF-8: zipfile giải mã cp437 -> thử lại UTF-8
        try:
            name = name.encode("cp437").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return name


def _zip(data: bytes) -> tuple[str, list[dict]]:
    _check_zip(data)
    names: list[str] = []
    children: list[dict] = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            name = _zip_name(info)
            base = name.rsplit("/", 1)[-1]
            if info.is_dir() or name.startswith("__MACOSX/") or base.startswith(".") or not base:
                continue
            names.append(name)
            if len(children) >= MAX_CHILDREN or info.file_size > MAX_FILE_BYTES or not supported(base):
                continue
            if info.flag_bits & 0x1:
                children.append({"name": name, "text": "", "error": "file nén có mật khẩu"})
                continue
            try:
                children.append({"name": name, "mime": "", "data": z.read(info)})
            except Exception as e:  # noqa: BLE001
                children.append({"name": name, "text": "", "error": f"không giải nén được: {e}"[:200]})
    text = "File nén gồm:\n" + "\n".join(f"- {n}" for n in names[:300]) if names else "File nén trống"
    return text, children


# ---------------------------------------------------------------------------
# Nhận dạng định dạng
# ---------------------------------------------------------------------------
def _kind(name: str, mime: str) -> str | None:
    ext = _ext(name)
    mime = (mime or "").lower().split(";")[0].strip()
    if ext == "pdf" or mime == "application/pdf":
        return "pdf"
    if ext in _DOCX_EXT or "wordprocessingml" in mime or mime == "application/vnd.ms-word.document.macroenabled.12":
        return "docx"
    if ext in ("doc", "dot") or mime == "application/msword":
        return "doc"
    if ext in _XLSX_EXT or "spreadsheetml" in mime or mime == "application/vnd.ms-excel.sheet.macroenabled.12":
        return "xlsx"
    if ext == "xls" or mime == "application/vnd.ms-excel":
        return "xls"
    if ext in _PPTX_EXT or "presentationml" in mime:
        return "pptx"
    if ext in _ODF_EXT or mime.startswith("application/vnd.oasis.opendocument."):
        return "odf"
    if ext == "rtf" or mime in ("application/rtf", "text/rtf"):
        return "rtf"
    if ext == "eml" or mime == "message/rfc822":
        return "eml"
    if ext == "msg" or mime == "application/vnd.ms-outlook":
        return "msg"
    if ext == "zip" or mime in ("application/zip", "application/x-zip-compressed"):
        return "zip"
    if ext in ("csv", "tsv") or mime in ("text/csv", "text/tab-separated-values"):
        return "csv"
    if ext in _HTML_EXT or mime == "text/html":
        return "html"
    if ext in _TEXT_EXT or mime.startswith("text/") or mime in ("application/json", "application/xml"):
        return "text"
    if ext in _IMAGE_EXT or mime.startswith("image/"):
        return "image"
    return None


def _sniff(data: bytes) -> str | None:
    """Định dạng thật theo nội dung file (file đặt sai đuôi, không có đuôi, Excel thật ra là HTML...)."""
    head = data[:1024]
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = set(z.namelist())
        except zipfile.BadZipFile:
            return None
        if any(n.startswith("word/") for n in names):
            return "docx"
        if any(n.startswith("xl/") for n in names):
            return "xlsx"
        if any(n.startswith("ppt/") for n in names):
            return "pptx"
        if "content.xml" in names and "mimetype" in names:
            return "odf"
        return "zip"
    if head.startswith(_OLE_MAGIC):
        try:
            import olefile

            ole = olefile.OleFileIO(data)
        except Exception:  # noqa: BLE001
            return None
        try:
            if ole.exists("EncryptedPackage"):
                return "encrypted"
            if ole.exists("WordDocument"):
                return "doc"
            if ole.exists("Workbook") or ole.exists("Book"):
                return "xls"
            if ole.exists("PowerPoint Document"):
                return "ppt"
            if any(p and p[0].startswith("__substg1.0_") for p in ole.listdir()):
                return "msg"
        finally:
            ole.close()
        return None
    if head.lstrip().startswith(b"{\\rtf"):
        return "rtf"
    low = head.lstrip(b"\xef\xbb\xbf \r\n\t").lower()
    if low.startswith((b"<!doctype html", b"<html", b"<table")) or (low.startswith(b"<?xml") and b"<html" in low):
        return "html"  # vd "Excel" xuất từ phần mềm kế toán thật ra là bảng HTML
    return None


_EXTRACTORS = {"pdf": _pdf, "docx": _docx, "doc": _doc, "xlsx": _xlsx, "xls": _xls, "pptx": _pptx, "csv": _csv,
               "html": _html, "text": _decode_text, "rtf": _rtf, "odf": _odf, "eml": _eml, "msg": _msg, "zip": _zip}


def supported(name: str, mime: str = "") -> bool:
    return _kind(name, mime) is not None


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = "\n".join(s.rstrip() for s in text.split("\n"))
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    return text.strip()


def _ocr_on() -> bool:
    from .config import settings

    return bool(settings.ocr_api_key)


def extract(name: str, mime: str, data: bytes) -> dict[str, Any]:
    """Trích văn bản 1 file. Không bao giờ ném lỗi: lỗi được ghi vào status/note.
    File cần OCR: trả về status=ocr_pending và khoá "_ocr" = nội dung file (db đưa vào hàng đợi, không lưu JSON).
    Thư đính kèm / file zip: khoá "_children" = các file bên trong (process_list tách thành mục riêng)."""
    from .config import settings

    kind = _kind(name, mime)
    if len(data) > MAX_FILE_BYTES:
        if kind is None:
            return {"status": "unsupported", "note": f"chưa đọc được định dạng .{_ext(name) or '?'}"}
        return {"status": "too_large", "note": f"file {len(data) // 1024 // 1024} MB, giới hạn "
                                                f"{MAX_FILE_BYTES // 1024 // 1024} MB"}
    sniffed = _sniff(data)
    if sniffed and not (sniffed == "zip" and kind in ("docx", "xlsx", "pptx", "odf")) \
            and not (sniffed == "html" and kind in ("text", "eml")):
        kind = sniffed
    if kind is None:
        return {"status": "unsupported", "note": f"chưa đọc được định dạng .{_ext(name) or '?'}"}
    if kind == "encrypted":
        return {"status": "error", "note": "file có mật khẩu (đã mã hoá) — không đọc được"}
    if kind == "ppt":
        return {"status": "unsupported", "note": "PowerPoint 97-2003 (.ppt) chưa hỗ trợ — lưu lại dạng .pptx"}
    if kind == "image":
        if not _ocr_on():
            return {"status": "unsupported", "note": "ảnh — chưa bật OCR (OCR_SPACE_API_KEY)"}
        if len(data) < settings.ocr_min_image_bytes:
            return {"status": "unsupported", "note": "ảnh nhỏ (logo / chữ ký) — bỏ qua OCR"}
        return {"status": "ocr_pending", "note": "đang chờ OCR", "_ocr": data}
    children: list[dict] = []
    try:
        _pdf_state.pages = 0
        res = _EXTRACTORS[kind](data)
        if isinstance(res, tuple):
            res, children = res
        text = _clean(res)
    except Exception as e:  # noqa: BLE001
        msg = str(e) or e.__class__.__name__
        return {"status": "error", "note": msg[:200]}
    pages = getattr(_pdf_state, "pages", 0)
    # PDF scan: không có (hoặc gần như không có) lớp chữ -> OCR
    if kind == "pdf" and _ocr_on() and len(text) < OCR_MIN_TEXT_PER_PAGE * max(1, pages):
        out: dict[str, Any] = {"status": "ocr_pending", "note": "PDF dạng ảnh scan — đang chờ OCR", "_ocr": data}
        if text:
            out.update(text=text, chars=len(text), truncated=False)
        return out
    if not text:
        note = "PDF không có lớp chữ (ảnh scan) — cần OCR" if kind == "pdf" else "file không có nội dung chữ"
        out = {"status": "no_text", "note": note}
    else:
        truncated = len(text) > MAX_TEXT_CHARS
        if truncated:
            text = text[:MAX_TEXT_CHARS] + "\n…[đã cắt bớt]"
        out = {"status": "ok", "text": text, "chars": len(text), "truncated": truncated}
    if children:
        out["_children"] = children
    return out


def _child_entry(parent: str, k: dict) -> dict[str, Any]:
    name = f"{parent}{CHILD_SEP}{k.get('name') or 'dinh-kem'}"
    if "data" in k:
        c: dict[str, Any] = {"name": name}
        if k.get("mime"):
            c["mime_type"] = k["mime"]
        c["size"] = len(k["data"])
        c.update(extract(str(k.get("name") or ""), str(k.get("mime") or ""), k["data"]))
        return c
    if k.get("error"):
        return {"name": name, "status": "error", "note": str(k["error"])[:200]}
    text = _clean(str(k.get("text") or ""))
    truncated = len(text) > MAX_TEXT_CHARS
    if truncated:
        text = text[:MAX_TEXT_CHARS] + "\n…[đã cắt bớt]"
    c = {"name": name, "status": "ok", "text": text, "chars": len(text), "truncated": truncated} if text \
        else {"name": name, "status": "no_text", "note": "không có nội dung chữ"}
    if k.get("children"):
        c["_children"] = k["children"]
    return c


def _expand(a: dict[str, Any], out: list[dict], depth: int) -> None:
    kids = a.pop("_children", None) or []
    for k in kids[:MAX_CHILDREN]:
        c = _child_entry(a["name"], k)
        out.append(c)
        if depth < MAX_DEPTH:
            _expand(c, out, depth + 1)
        else:
            c.pop("_children", None)
    if len(kids) > MAX_CHILDREN:
        a["note"] = f"chỉ đọc {MAX_CHILDREN}/{len(kids)} file bên trong"


def process_list(items: list[Any]) -> list[dict[str, Any]]:
    """Chuẩn hoá danh sách đính kèm; file bên trong thư đính kèm (.eml/.msg) / file zip được tách thành mục riêng
    ngay sau file cha."""
    out: list[dict[str, Any]] = []
    for it in items or []:
        a = process(it)
        out.append(a)
        _expand(a, out, 1)
    return out


def process(item: Any) -> dict[str, Any]:
    """Chuẩn hoá 1 phần tử attachments từ client: tên (chuỗi) hoặc object {name, mime_type, size, data, skipped}.
    Kết quả có thể còn khoá "_children" (dùng process_list để tách)."""
    if not isinstance(item, dict):
        return {"name": str(item), "status": "name_only"}
    name = str(item.get("name") or "(không tên)")
    mime = str(item.get("mime_type") or item.get("content_type") or "")
    out: dict[str, Any] = {"name": name}
    if mime:
        out["mime_type"] = mime
    if isinstance(item.get("size"), int):
        out["size"] = item["size"]
    data_b64 = item.get("data")
    if data_b64:
        try:
            data = base64.b64decode(str(data_b64), validate=False)
        except (binascii.Error, ValueError):
            out.update(status="error", note="dữ liệu base64 không hợp lệ")
            return out
        out.setdefault("size", len(data))
        out.update(extract(name, mime, data))
        return out
    if item.get("text"):  # client đã tự trích văn bản
        text = _clean(str(item["text"]))[:MAX_TEXT_CHARS]
        out.update(status="ok", text=text, chars=len(text), truncated=False)
        return out
    skipped = str(item.get("skipped") or "")
    if skipped == "unsupported" and _kind(name, mime) == "image" and not _ocr_on():
        out.update(status="unsupported", note="ảnh — chưa bật OCR (OCR_SPACE_API_KEY)")
        return out
    if skipped == "too_large":
        out.update(status="too_large", note="file quá lớn, Apps Script không gửi nội dung")
    elif skipped == "unsupported" or (skipped == "" and not supported(name, mime)):
        out.update(status="unsupported", note=f"chưa đọc được định dạng .{_ext(name) or '?'}")
    elif skipped:
        out.update(status="error", note=skipped[:200])
    else:
        out["status"] = "name_only"
    return out


def attached_messages(raw: bytes) -> list[dict[str, Any]]:
    """Từ NGUYÊN BẢN thư (raw RFC 822, Apps Script gửi khi Gmail không liệt kê thư đính kèm trong getAttachments):
    lấy riêng các thư được đính kèm (message/rfc822) -> mục đính kèm đã đọc (kèm file con)."""
    from email import policy
    from email.parser import BytesParser

    msg = BytesParser(policy=policy.default).parsebytes(raw)
    out: list[dict[str, Any]] = []
    for part in _leaf_parts(msg):
        if part.get_content_type() != "message/rfc822" or part is msg:
            continue
        payload = part.get_payload()
        inner = payload[0] if isinstance(payload, list) and payload else None
        if inner is None:
            continue
        text, kids = email_message_text(inner, 1)
        try:
            fname = part.get_filename()
        except Exception:  # noqa: BLE001
            fname = None
        name = fname or ((_hdr(inner, "Subject") or "thu-dinh-kem")[:80] + ".eml")
        a = _child_entry("", {"name": name, "text": text, "children": kids})
        a["name"] = name
        a["mime_type"] = "message/rfc822"
        out.append(a)
        _expand(a, out, 1)
    return out


def has_text(att: dict) -> bool:
    return bool(att.get("text"))


def describe(att: dict) -> str:
    st = att.get("status") or ("ok" if att.get("text") else "name_only")
    label = STATUS_LABEL.get(st, st) + (" bằng OCR" if st == "ok" and att.get("ocr") else "")
    return label + (f" — {att['note']}" if att.get("note") and st != "ok" else "")
