"""Kiểm thử thu thập email đầy đủ: thư CHUYỂN TIẾP (giữ cả thư gốc), thư chuyển tiếp dạng tệp đính kèm (.eml / .msg,
cả khi Gmail không liệt kê là file đính kèm), file Word cũ .doc / RTF / OpenDocument / zip, docx có khung chữ /
content control / bảng lồng, Excel định dạng %, file đặt sai đuôi, địa chỉ người gửi có dấu nháy, gửi lại email cũ
để bổ sung nội dung (backfillEmails).

Chạy:  uv run python tests/forward_test.py
"""

from __future__ import annotations

import asyncio
import base64
import io
import os
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from email.message import EmailMessage
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from attachments_test import BASE as _UNUSED  # noqa: F401,E402  (đặt OCR_SPACE_API_KEY="" trước khi import app)
from attachments_test import att, call, check, make_docx, make_pdf, make_xlsx  # noqa: E402

import httpx2 as httpx  # noqa: E402
from fastmcp import Client  # noqa: E402
from fastmcp.client.transports import StreamableHttpTransport  # noqa: E402

PORT = 8773
KEY = "fwd-key"
BASE = f"http://127.0.0.1:{PORT}"


def api(method: str, path: str, body: dict | None = None) -> dict:
    r = httpx.request(method, f"{BASE}{path}", json=body, headers={"Authorization": f"Bearer {KEY}"}, timeout=30)
    r.raise_for_status()
    return r.json()


# ---------------------------------------------------------------------------
# Mẫu thư
# ---------------------------------------------------------------------------
SIGNATURE = """[Image]
Mr. TRẦN QUỐC TOÀN
TỔNG GIÁM ĐỐC
------------------------------------------------------------------
CÔNG TY CỔ PHẦN TẬP ĐOÀN TLC VIỆT NAM"""

# Đúng dạng getPlainBody() của thư Outlook "Fw:" (thư #43 trên hệ thống thật bị cắt mất phần dưới dòng ____)
OUTLOOK_FW = f"""Em nhận thông tin nhé.

{SIGNATURE}
________________________________
From: Phạm Thị Hoa <hoa@tlclighting.vn>
Sent: Monday, December 7, 2026 5:12 PM
To: Trần Quốc Toàn <toantq@tlclighting.vn>
Subject: Yêu cầu làm rõ trong AOP - GẤP

Kính gửi anh Toàn,
Phòng Kế hoạch cần làm rõ 3 điểm trong AOP 2027:
1. Doanh thu kênh dự án tăng 35% dựa trên giả định nào?
2. Chi phí marketing
"""

GMAIL_FWD = """Anh xem báo giá này nhé.

---------- Forwarded message ---------
From: Nguyễn An <an@nhacungcap.vn>
Date: Mon, Dec 7, 2026 at 9:00 AM
Subject: Báo giá đèn LED nhà xưởng
To: <mua.hang@tlclighting.vn>


Kính gửi Quý công ty,
Tổng giá trị báo giá: 120 triệu đồng.

On Sun, Dec 6, 2026 at 8:00 AM Mua Hàng <mua.hang@tlclighting.vn> wrote:
> Nhờ anh báo giá 500 bộ đèn.
"""


def unit_body() -> None:
    print("1. Nội dung thư chuyển tiếp / trả lời")
    from email_report_mcp.ingest import FORWARD_HEADING, clean_body, parse_sender

    b = clean_body(OUTLOOK_FW, "Fw: Yêu cầu làm rõ trong AOP - GẤP")
    check(b.startswith("Em nhận thông tin nhé.") and FORWARD_HEADING in b, "Outlook Fw: giữ lời nhắn + dòng phân cách")
    check("From: Phạm Thị Hoa <hoa@tlclighting.vn>" in b and "Subject: Yêu cầu làm rõ trong AOP" in b
          and "Doanh thu kênh dự án tăng 35%" in b and "Chi phí marketing" in b,
          "Outlook Fw: giữ đủ thư gốc (người gửi gốc, tiêu đề, nội dung)")
    check("Doanh thu kênh" not in clean_body(OUTLOOK_FW, "RE: Yêu cầu làm rõ trong AOP"),
          "thư trả lời (RE:) vẫn bỏ phần thư cũ trích dẫn")
    check("Doanh thu kênh" not in clean_body(OUTLOOK_FW, "RE: Fw: Yêu cầu làm rõ"), "'RE: Fw:' là trả lời")
    old_style = "Chuyển anh.\n\nFrom: Hoa [mailto:hoa@x.vn]\nSent: Monday, December 7, 2026\nTo: Toàn\n" \
                "Subject: AOP\n\nNội dung gốc AOP"
    check("Nội dung gốc AOP" in clean_body(old_style, "FW: AOP"), "Outlook kiểu cũ (không có dòng ____) vẫn giữ thư gốc")
    vn = "Gửi anh.\n\nTừ: Hoa <hoa@x.vn>\nĐã gửi: Thứ Hai, 7 tháng 12, 2026\nĐến: Toàn\nChủ đề: Kế hoạch\n\nNội dung kế hoạch"
    check("Nội dung kế hoạch" in clean_body(vn, "Chuyển tiếp: Kế hoạch"), "Outlook tiếng Việt (Từ: / Đã gửi:)")

    b = clean_body(GMAIL_FWD, "Fwd: Báo giá đèn LED nhà xưởng")
    check(b.startswith("Anh xem báo giá") and "From: Nguyễn An <an@nhacungcap.vn>" in b
          and "120 triệu đồng" in b and "Nhờ anh báo giá 500 bộ đèn" in b,
          "Gmail Fwd: giữ thư gốc, kể cả chuỗi trao đổi cũ bên trong")
    check("120 triệu" in clean_body(GMAIL_FWD, "Báo giá (đã sửa tiêu đề)"), "dòng 'Forwarded message' đủ để nhận ra")
    apple = "Gửi anh\n\nBegin forwarded message:\n\nFrom: A <a@x.vn>\nSubject: Hợp đồng\n\nĐiều khoản thanh toán 30 ngày"
    check("Điều khoản thanh toán" in clean_body(apple, "Fwd: Hợp đồng"), "Apple Mail 'Begin forwarded message'")
    only_fw = "---------- Forwarded message ---------\nFrom: A <a@x.vn>\nSubject: X\n\nChỉ có thư gốc"
    b = clean_body(only_fw, "Fwd: X")
    check(b.startswith(FORWARD_HEADING) and "Chỉ có thư gốc" in b, "chuyển tiếp không kèm lời nhắn")

    html = ("<html><body><div>Anh xem giúp em.</div><hr><div><b>From:</b> Hoa &lt;hoa@x.vn&gt;<br>"
            "<b>Sent:</b> Monday, December 7, 2026<br><b>Subject:</b> AOP</div>"
            "<p>Doanh thu <b>kênh dự án</b>\n tăng mạnh</p><table><tr><td>Q1</td><td>12 tỷ</td></tr></table></body></html>")
    b = clean_body(html, "FW: AOP")
    check("Anh xem giúp em." in b and "From: Hoa <hoa@x.vn>" in b and "Doanh thu kênh dự án tăng mạnh" in b
          and "Q1 | 12 tỷ" in b, "thư HTML: chữ đậm nằm cùng dòng, nhận ra khối From:/Sent:, bảng có ' | '")
    check(clean_body("Ok anh.\n\nOn Mon, Dec 7, 2026 Hoa wrote:\n> cũ", "Re: AOP") == "Ok anh.", "trả lời thường: như cũ")

    check(parse_sender('"toantq@tlclighting.vn" <toantq@tlclighting.vn>') == ("toantq@tlclighting.vn", ""),
          "người gửi '\"a@b\" <a@b>' -> bỏ dấu nháy")
    check(parse_sender("Nguyễn An <AN@CongTy.vn>") == ("an@congty.vn", "Nguyễn An"), "người gửi có tên")
    check(parse_sender("an@congty.vn") == ("an@congty.vn", ""), "chỉ có địa chỉ")


# ---------------------------------------------------------------------------
# File mẫu
# ---------------------------------------------------------------------------
def make_eml() -> bytes:
    """Thư được chuyển tiếp dưới dạng tệp đính kèm: thư gốc có file Word + PDF + 1 thư cũ hơn lồng bên trong."""
    older = EmailMessage()
    older["From"] = "Kho <kho@tlclighting.vn>"
    older["Subject"] = "Tồn kho tháng 11"
    older["Date"] = "Mon, 30 Nov 2026 08:00:00 +0700"
    older.set_content("Tồn kho đèn pha: 1.200 bộ.")
    orig = EmailMessage()
    orig["From"] = "Phạm Thị Hoa <hoa@tlclighting.vn>"
    orig["To"] = "toantq@tlclighting.vn"
    orig["Subject"] = "Yêu cầu làm rõ AOP"
    orig["Date"] = "Mon, 07 Dec 2026 17:12:00 +0700"
    orig.set_content("Kính gửi anh, nhờ anh xem file kế hoạch đính kèm.")
    orig.add_alternative("<p>Kính gửi anh, nhờ anh xem <b>file kế hoạch</b> đính kèm.</p>", subtype="html")
    orig.add_attachment(make_docx(), maintype="application",
                        subtype="vnd.openxmlformats-officedocument.wordprocessingml.document", filename="KH AOP.docx")
    orig.add_attachment(make_pdf("Doanh thu du an 35 ty"), maintype="application", subtype="pdf", filename="AOP.pdf")
    orig.add_attachment(older)
    return bytes(orig)


def make_outer_with_attached(inner: bytes) -> bytes:
    from email import message_from_bytes, policy

    outer = EmailMessage()
    outer["From"] = "Toàn <toantq@tlclighting.vn>"
    outer["To"] = "trolyceo.tlclighting@gmail.com"
    outer["Subject"] = "Fw: Yêu cầu làm rõ AOP"
    outer.set_content("Anh xem thư đính kèm.")
    outer.add_attachment(message_from_bytes(inner, policy=policy.default))
    return bytes(outer)


def make_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("BaoCao/Doanh so.xlsx", make_xlsx())
        z.writestr("BaoCao/ghi-chu.txt", "Ghi chú: giao hàng chậm 2 ngày".encode())
        z.writestr("__MACOSX/._x", b"rac")
        z.writestr("anh.exe", b"MZ")
    return buf.getvalue()


def make_odt() -> bytes:
    content = ('<?xml version="1.0" encoding="UTF-8"?><office:document-content '
               'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
               'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
               'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"><office:body><office:text>'
               '<text:h>Biên bản họp</text:h><text:p>Thống nhất<text:s/>tiến độ <text:span>quý 1</text:span></text:p>'
               '<table:table table:name="T1"><table:table-row><table:table-cell><text:p>Việc</text:p></table:table-cell>'
               '<table:table-cell><text:p>Hạn</text:p></table:table-cell></table:table-row></table:table>'
               '</office:text></office:body></office:document-content>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        z.writestr("content.xml", content)
    return buf.getvalue()


W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' \
       'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'


def make_rich_docx() -> bytes:
    """docx có: bảng lồng trong ô, content control, khung chữ (bản DrawingML + bản VML dự phòng), văn bản đã xoá."""
    import docx
    from lxml import etree

    d = docx.Document()
    d.add_paragraph("Mở đầu")
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text = "Ô ngoài"
    inner = t.cell(0, 1).add_table(rows=1, cols=1)
    inner.cell(0, 0).text = "Ô lồng bên trong"
    body = d.element.body
    extra = [
        f'<w:sdt {W_NS}><w:sdtContent><w:p><w:r><w:t>Trong content control</w:t></w:r></w:p></w:sdtContent></w:sdt>',
        f'<w:p {W_NS}><w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing><w:txbxContent><w:p><w:r>'
        f'<w:t>Chữ trong khung</w:t></w:r></w:p></w:txbxContent></w:drawing></mc:Choice><mc:Fallback><w:pict>'
        f'<w:txbxContent><w:p><w:r><w:t>Chữ trong khung</w:t></w:r></w:p></w:txbxContent></w:pict></mc:Fallback>'
        f'</mc:AlternateContent></w:r></w:p>',
        f'<w:p {W_NS}><w:r><w:t xml:space="preserve">Còn lại </w:t></w:r><w:del><w:r><w:delText>đã xoá</w:delText>'
        f'</w:r></w:del><w:ins><w:r><w:t>mới thêm</w:t></w:r></w:ins></w:p>',
    ]
    sect = body[-1]
    for x in extra:
        sect.addprevious(etree.fromstring(x))
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def make_xlsx_tricky() -> bytes:
    """Excel có ô %, sheet ẩn, và khai báo kích thước sai (A1) như file do phần mềm khác xuất."""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "KPI"
    ws.append(["Chỉ tiêu", "Tỷ lệ"])
    ws.append(["Hoàn thành", 0.875])
    ws["B2"].number_format = "0.0%"
    ws.append(["Doanh thu", 1234567.25])
    h = wb.create_sheet("Ẩn")
    h["A1"] = "Dữ liệu sheet ẩn"
    h.sheet_state = "hidden"
    buf = io.BytesIO()
    wb.save(buf)
    src = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in src.infolist():
            data = src.read(info)
            if info.filename == "xl/worksheets/sheet1.xml":
                data = data.replace(b'<dimension ref="A1:B3"/>', b'<dimension ref="A1"/>')
            z.writestr(info, data)
    return out.getvalue()


class FakeOle:
    """Giả lập olefile.OleFileIO cho file Outlook .msg (olefile không ghi được file OLE)."""

    def __init__(self, streams: dict[str, bytes]):
        self.streams = streams

    def exists(self, path: str) -> bool:
        path = path if isinstance(path, str) else "/".join(path)
        return path in self.streams or any(k.startswith(path + "/") for k in self.streams)

    def openstream(self, path):  # noqa: ANN001
        return io.BytesIO(self.streams[path if isinstance(path, str) else "/".join(path)])

    def listdir(self, streams: bool = True, storages: bool = False) -> list[list[str]]:
        return [k.split("/") for k in self.streams]

    def close(self) -> None:
        pass


def u(s: str) -> bytes:
    return s.encode("utf-16-le")


def make_msg_streams() -> dict[str, bytes]:
    ft = int((1796576400 + 11644473600) * 10_000_000)  # 2026-12-07 10:00 UTC dạng FILETIME
    props = b"\0" * 32 + struct.pack("<IIQ", (0x0039 << 16) | 0x0040, 0, ft)
    emb = "__attach_version1.0_#00000001/__substg1.0_3701000D/"
    return {
        "__properties_version1.0": props,
        "__substg1.0_0037001F": u("Báo cáo tuần 49"),
        "__substg1.0_0C1A001F": u("Lê Minh"),
        "__substg1.0_5D01001F": u("minh@tlclighting.vn"),
        "__substg1.0_0E04001F": u("Trần Quốc Toàn"),
        "__substg1.0_1000001F": u("Tuần 49: hoàn thành lắp đặt nhà máy Châu Sơn."),
        "__attach_version1.0_#00000000/__substg1.0_3707001F": u("Doanh so.xlsx"),
        "__attach_version1.0_#00000000/__substg1.0_37010102": make_xlsx(),
        "__attach_version1.0_#00000002/__substg1.0_3707001F": u("logo.png"),
        "__attach_version1.0_#00000002/__substg1.0_370E001F": u("image/png"),
        "__attach_version1.0_#00000002/__substg1.0_3712001F": u("logo@01"),
        "__attach_version1.0_#00000002/__substg1.0_37010102": b"\x89PNG....",
        emb + "__substg1.0_0037001F": u("Thư cũ về tiến độ"),
        emb + "__substg1.0_1000001F": u("Chậm 3 ngày do mưa."),
    }


def unit_files() -> None:
    print("2. File đính kèm: thư .eml/.msg, zip, Word cũ, RTF, OpenDocument, docx/xlsx khó, file sai đuôi")
    import olefile

    from email_report_mcp import attachments as A

    items = A.process_list([att("Yêu cầu làm rõ AOP.eml", make_eml(), "message/rfc822")])
    names = [a["name"] for a in items]
    top = items[0]
    check(top["status"] == "ok" and "Từ: Phạm Thị Hoa <hoa@tlclighting.vn>" in top["text"]
          and "Tiêu đề: Yêu cầu làm rõ AOP" in top["text"] and "nhờ anh xem file kế hoạch" in top["text"],
          ".eml: người gửi gốc, tiêu đề, nội dung thư gốc")
    by = {n.split(" › ")[-1]: a for n, a in zip(names, items)}
    check("Yêu cầu làm rõ AOP.eml › KH AOP.docx" in names and "Móng nhà xưởng" in by["KH AOP.docx"]["text"],
          ".eml: file Word bên trong thư gốc được đọc, tên '<thư> › <file>'")
    check("Doanh thu du an 35 ty" in by["AOP.pdf"]["text"], ".eml: file PDF bên trong thư gốc được đọc")
    nested = next(a for a in items if a["name"].endswith("Tồn kho tháng 11.eml"))
    check("1.200 bộ" in nested["text"], ".eml: thư cũ hơn lồng bên trong cũng được đọc")
    check(all("_children" not in a for a in items), "không còn khoá tạm _children")

    outer = make_outer_with_attached(make_eml())
    got = A.attached_messages(outer)
    check(got and got[0]["name"].endswith(".eml") and "nhờ anh xem file kế hoạch" in got[0]["text"]
          and any("Móng nhà xưởng" in (a.get("text") or "") for a in got),
          "nguyên bản thư (raw_message): lấy được thư đính kèm + file bên trong")

    real = olefile.OleFileIO
    try:
        olefile.OleFileIO = lambda data: FakeOle(make_msg_streams())  # type: ignore[assignment]
        items = A.process_list([att("Bao cao tuan 49.msg", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 100)])
        top = items[0]
        check(top["status"] == "ok" and "Từ: Lê Minh <minh@tlclighting.vn>" in top["text"]
              and "Tiêu đề: Báo cáo tuần 49" in top["text"] and "Ngày: 07/12/2026" in top["text"]
              and "nhà máy Châu Sơn" in top["text"], ".msg (Outlook): người gửi, ngày, tiêu đề, nội dung")
        names = [a["name"] for a in items]
        check("Bao cao tuan 49.msg › Doanh so.xlsx" in names
              and "Hoà Phát" in items[names.index("Bao cao tuan 49.msg › Doanh so.xlsx")]["text"],
              ".msg: file Excel đính kèm bên trong được đọc")
        check(not any("logo.png" in n for n in names), ".msg: bỏ ảnh nhúng (logo)")
        emb = next(a for a in items if "Thư cũ" in (a.get("text") or ""))
        check("Chậm 3 ngày do mưa" in emb["text"], ".msg: thư Outlook lồng bên trong được đọc")
    finally:
        olefile.OleFileIO = real

    items = A.process_list([att("BaoCao.zip", make_zip())])
    names = [a["name"] for a in items]
    check("Doanh so.xlsx" in items[0]["text"] and "BaoCao.zip › BaoCao/Doanh so.xlsx" in names
          and "Hoà Phát" in items[names.index("BaoCao.zip › BaoCao/Doanh so.xlsx")]["text"]
          and any("giao hàng chậm" in (a.get("text") or "") for a in items), ".zip: đọc từng file bên trong")
    check(not any("__MACOSX" in n or "anh.exe" in n for n in names[1:]), ".zip: bỏ file rác / không đọc được")

    rtf = (rb"{\rtf1\ansi\ansicpg1258\deff0{\fonttbl{\f0 Times;}}{\*\generator x;}\f0 B\u225?o c\u225?o "
           rb"doanh thu\par Th\'e0nh 2\cell 15\cell\row}")
    r = A.extract("bc.rtf", "", rtf)
    check(r["status"] == "ok" and "Báo cáo doanh thu" in r["text"] and "Thành 2 | 15" in r["text"]
          and "Times" not in r["text"], "RTF: chữ Việt (\\u, \\'hh), bảng, bỏ bảng font")
    r = A.extract("bb.odt", "", make_odt())
    check(r["status"] == "ok" and "Biên bản họp" in r["text"] and "Thống nhất tiến độ quý 1" in r["text"]
          and "Việc | Hạn" in r["text"], "OpenDocument .odt: đoạn văn + bảng")

    r = A.extract("kh.docx", "", make_rich_docx())
    t = r["text"]
    check("Ô ngoài | Ô lồng bên trong" in t and "Trong content control" in t, "docx: bảng lồng + content control")
    check(t.count("Chữ trong khung") == 1 and "Còn lại mới thêm" in t and "đã xoá" not in t,
          "docx: khung chữ (1 lần, không lặp bản dự phòng), bỏ chữ đã xoá, giữ chữ thêm mới")
    r = A.extract("baocao", "application/octet-stream", make_docx())
    check(r["status"] == "ok" and "Móng nhà xưởng" in r["text"], "file không có đuôi: nhận ra Word theo nội dung")
    r = A.extract("bc.docm", "", make_docx())
    check(r["status"] == "ok" and "Móng nhà xưởng" in r["text"], ".docm đọc được")

    r = A.extract("kpi.xlsx", "", make_xlsx_tricky())
    t = r["text"]
    check("Hoàn thành | 87.5%" in t and "Doanh thu | 1234567.25" in t, "xlsx: ô % hiển thị 87.5%, số thập phân đủ")
    check("## Sheet: Ẩn (sheet ẩn)" in t and "Dữ liệu sheet ẩn" in t, "xlsx: đọc cả sheet ẩn")
    r = A.extract("bc.xls", "application/vnd.ms-excel",
                  b"<html><body><table><tr><td>Doanh thu</td><td>5 ty</td></tr></table></body></html>")
    check(r["status"] == "ok" and "Doanh thu | 5 ty" in r["text"], ".xls thật ra là HTML (phần mềm kế toán xuất)")
    r = A.extract("scan.bin", "", make_pdf("Hop dong so 12"))
    check(r["status"] == "ok" and "Hop dong so 12" in r["text"], "PDF đặt sai đuôi vẫn đọc")
    check(A.extract("cu.ppt", "", b"\xd0\xcf\x11\xe0" + b"\0" * 50)["status"] in ("unsupported", "error"),
          ".ppt cũ: báo rõ chưa hỗ trợ / lỗi, không làm hỏng lô")


# ---------------------------------------------------------------------------
async def flow(db_path: str) -> None:
    print("3. /ingest: thư chuyển tiếp, người gửi có dấu nháy, raw_message, gửi lại để bổ sung nội dung")
    base = {"message_id": "<fw-1@test>", "sender_email": '"toantq@tlclighting.vn" <toantq@tlclighting.vn>',
            "sender_name": "toantq@tlclighting.vn", "subject": "Fw: Yêu cầu làm rõ trong AOP - GẤP",
            "sent_at": "2026-12-08T09:56:29+07:00"}
    # Bản cũ trên hệ thống: chỉ còn lời nhắn (thư gốc bị cắt)
    res = api("POST", "/ingest", {"source": "gmail", "reports": [{**base, "body": "Em nhận thông tin nhé.\n\n" + SIGNATURE}]})
    rid = res["results"][0]["id"]
    r = api("GET", f"/api/reports/{rid}")
    check(r["sender_email"] == "toantq@tlclighting.vn" and not r["sender_name"], "địa chỉ người gửi không còn dấu nháy")
    res = api("POST", "/ingest", {"source": "gmail", "reports": [{**base, "body": OUTLOOK_FW}]})
    check(res["duplicate"] == 1 and res["body_updated"] == 1, "gửi lại (backfillEmails): bổ sung nội dung thư gốc")
    r = api("GET", f"/api/reports/{rid}")
    check("Doanh thu kênh dự án tăng 35%" in r["body_text"] and "Em nhận thông tin nhé." in r["body_text"],
          "nội dung đã có cả lời nhắn lẫn thư gốc")
    res = api("POST", "/ingest", {"source": "gmail", "reports": [{**base, "body": OUTLOOK_FW}]})
    check(res["body_updated"] == 0, "gửi lại lần nữa: không đổi gì")
    res = api("POST", "/ingest", {"source": "gmail", "reports": [{**base, "body": "ngắn"}]})
    check(res["body_updated"] == 0 and "35%" in api("GET", f"/api/reports/{rid}")["body_text"],
          "bản gửi lại ngắn hơn không ghi đè bản đầy đủ")

    outer = make_outer_with_attached(make_eml())
    res = api("POST", "/ingest", {"source": "gmail", "reports": [{
        "message_id": "<fw-2@test>", "sender_email": "Toàn <toantq@tlclighting.vn>", "subject": "Fw: Yêu cầu làm rõ AOP",
        "body": "Anh xem thư đính kèm.", "sent_at": "2026-12-08T10:00:00+07:00", "attachments": [],
        "raw_message": base64.b64encode(outer).decode()}]})
    rid2 = res["results"][0]["id"]
    atts = api("GET", f"/api/reports/{rid2}")["attachments"]
    check(atts and atts[0]["name"].endswith(".eml") and any(a["name"].endswith("› KH AOP.docx") for a in atts),
          "raw_message: lưu thư đính kèm + file bên trong làm file đính kèm")
    api("POST", "/api/reports/review", {"decisions": [
        {"id": rid, "action": "keep", "category": "khac"}, {"id": rid2, "action": "keep", "category": "khac"}]})
    async with Client(StreamableHttpTransport(f"{BASE}/mcp?key={KEY}")) as c:
        s = await call(c, "search_reports", query="doanh thu kenh du an")
        check(s["count"] >= 1 and s["results"][0]["id"] == rid, "tìm thấy theo nội dung thư gốc được chuyển tiếp")
        s = await call(c, "search_reports", query="mong nha xuong")
        check(any(x["id"] == rid2 for x in s["results"]), "tìm thấy chữ trong file Word nằm trong thư đính kèm")
        s = await call(c, "search_reports", query="toantq", employee="toantq@tlclighting.vn")
        check(s["count"] >= 1, "lọc theo email người gửi khớp (không còn dấu nháy)")

    print("4. Sửa dữ liệu cũ: email người gửi lưu kèm dấu nháy")
    con = sqlite3.connect(db_path)
    con.execute("""INSERT INTO reports(message_id, source, sender_email, sender_name, subject, report_date, sent_at,
                   body_text, attachments, status) VALUES('<old@test>','gmail','"cu@tlclighting.vn"',
                   '"cu@tlclighting.vn"','Báo cáo cũ','2026-12-01','2026-12-01T08:00:00+07:00','x','[]','kept')""")
    con.commit()
    con.close()
    env = {**os.environ, "DB_PATH": db_path, "PYTHONIOENCODING": "utf-8"}
    subprocess.run([sys.executable, "-c", "from email_report_mcp import db; db.init_db()"], env=env, check=True)
    con = sqlite3.connect(db_path)
    row = con.execute("SELECT sender_email, sender_name FROM reports WHERE message_id='<old@test>'").fetchone()
    con.close()
    check(row == ("cu@tlclighting.vn", None), "khởi động server: sửa sender_email, bỏ tên = địa chỉ email")


def main() -> None:
    unit_body()
    unit_files()
    tmp = tempfile.mkdtemp()
    db_path = str(Path(tmp) / "t.db")
    env = {**os.environ, "OCR_SPACE_API_KEY": "", "MCP_API_KEYS": KEY, "MCP_PORT": str(PORT), "MCP_HOST": "127.0.0.1",
           "DB_PATH": db_path, "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen([sys.executable, "-m", "email_report_mcp", "serve"], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        for _ in range(60):
            try:
                if httpx.get(f"{BASE}/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.3)
        asyncio.run(flow(db_path))
        print("\nTẤT CẢ ĐỀU QUA ✅")
    finally:
        proc.terminate()
        try:
            out = proc.communicate(timeout=10)[0].decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            out = ""
        if "Traceback" in out:
            print(out[-3000:])


if __name__ == "__main__":
    main()
