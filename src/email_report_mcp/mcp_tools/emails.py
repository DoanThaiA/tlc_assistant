"""Tool email: lọc, đọc, tìm, thống kê."""

from __future__ import annotations

from datetime import date as _date, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from .. import db, tasks, zalo
from ..config import settings
from .app import Category, DateStr, Domain, Employee, ImportantOnly, mcp, READ_ONLY, Since, Status, Tag, Until


class AttachmentInput(BaseModel):
    name: str = Field(description="Tên file")
    mime_type: str | None = Field(default=None, description="Kiểu file (vd application/pdf)")
    size: int | None = Field(default=None, description="Kích thước (byte)")
    data: str | None = Field(default=None, description="Nội dung file mã hoá base64 — server tự trích văn bản")
    text: str | None = Field(default=None, description="Văn bản đã trích sẵn (nếu client tự đọc file)")
    skipped: str | None = Field(default=None, description="Lý do không gửi nội dung: too_large | unsupported | ...")


class ReportInput(BaseModel):
    sender_email: str = Field(description="Email người gửi")
    sender_name: str | None = Field(default=None, description="Tên hiển thị người gửi")
    subject: str = Field(default="", description="Tiêu đề email")
    body: str = Field(description="Nội dung email (văn bản hoặc HTML) — truyền nguyên văn, không tóm tắt")
    sent_at: str | None = Field(
        default=None, description="Thời điểm gửi, ISO 8601 (vd 2026-11-11T17:30:00+07:00) hoặc header Date"
    )
    message_id: str | None = Field(default=None, description="Message-ID hoặc id email từ hộp thư, dùng chống trùng")
    report_date: str | None = Field(
        default=None, description="Ngày của nội dung YYYY-MM-DD. Bỏ trống để tự suy ra từ tiêu đề hoặc ngày gửi"
    )
    attachments: list[str | AttachmentInput] | None = Field(
        default=None, description="File đính kèm: tên file, hoặc object {name, mime_type, size, data(base64)}")
    raw_message: str | None = Field(
        default=None, description="Nguyên bản thư RFC 822 (base64) — chỉ Apps Script gửi, để lấy thư được chuyển "
                                  "tiếp dạng tệp đính kèm; không cần dùng")
    to: str | None = Field(default=None, description="Người nhận")
    cc: str | None = Field(default=None, description="CC")
    thread_id: str | None = Field(default=None, description="Id luồng hội thoại (Gmail thread id)")
    labels: list[str] | None = Field(default=None, description="Nhãn trong hộp thư")
    category: str | None = Field(default=None, description="Mã phân loại nếu đã biết")
    tags: list[str] | None = Field(default=None, description="Tag")
    summary: str | None = Field(default=None, description="Tóm tắt 1-3 câu")


class ReviewDecision(BaseModel):
    id: int = Field(description="id email (từ get_pending_emails)")
    action: Literal["keep", "discard", "pending"] = Field(
        description="keep = giữ (liên quan công việc), discard = loại bỏ (xoá nội dung), pending = để lại chờ"
    )
    category: str | None = Field(default=None, description="Mã phân loại khi keep (mặc định 'khac')")
    summary: str | None = Field(
        default=None, description="Khi keep: tóm tắt 1-3 câu tiếng Việt — việc gì, ai, số liệu, hạn chót, vướng mắc"
    )
    tags: list[str] | None = Field(
        default=None, description="Khi keep: 1-5 tag ngắn (tên dự án, khách hàng, sản phẩm, chủ đề)"
    )
    report_date: str | None = Field(default=None, description="Sửa ngày của nội dung nếu khác ngày gửi (YYYY-MM-DD)")
    important: bool | None = Field(
        default=None, description="Khi keep: true nếu email QUAN TRỌNG theo importance_rule (sự cố, khiếu nại, gấp, "
                                  "hạn gần, cần CEO duyệt / quyết, rủi ro tiền, số liệu bất thường, chỉ đạo của CEO)")
    note: str | None = Field(default=None, description="Lý do ngắn (nên có khi discard hoặc khi phân vân)")


class CategoryItem(BaseModel):
    code: str = Field(description="Mã không dấu, vd 'khach_hang'")
    name: str = Field(description="Mô tả nhóm")


@mcp.tool(annotations=READ_ONLY)
def get_pending_emails(
    limit: Annotated[int, Field(ge=1, le=50, description="Số email mỗi lô")] = 20,
    max_chars_each: Annotated[int, Field(ge=300, le=10000, description="Cắt bớt nội dung mỗi email")] = 2000,
) -> dict:
    """Lấy lô email CHỜ DUYỆT (cũ nhất trước) kèm quy tắc lọc và danh mục phân loại.
    Mỗi email có is_employee, sender_kept_before / sender_discarded_before (lịch sử duyệt người gửi này),
    attachments (tên file + read_status + đoạn đầu văn bản file — nội dung báo cáo hay nằm trong file đính kèm)
    để hỗ trợ quyết định. Sau khi quyết định, gọi review_emails."""
    data = db.pending_emails(limit, max_chars_each)
    return {
        **data,
        "filter_rules": db.filter_rules(),
        "categories": db.categories(),
        "importance_rule": tasks.IMPORTANCE_RULE,
        "next_step": "Gọi review_emails với quyết định cho từng id. Lặp lại tới khi total_pending = 0."
        if data["total_pending"] else "Không còn email chờ duyệt.",
    }


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True})
def review_emails(
    decisions: Annotated[list[ReviewDecision], Field(description="Quyết định cho từng email (tối đa 100)")],
) -> dict:
    """Áp dụng quyết định duyệt. keep: lưu vào kho hỏi đáp với category/summary/tags. discard: loại bỏ,
    XOÁ nội dung (chỉ giữ dấu vết để không bị nhập lại). Cũng dùng được để phân loại lại email đã giữ (keep)."""
    if len(decisions) > 100:
        raise ValueError("Tối đa 100 quyết định mỗi lần")
    return db.review([d.model_dump() for d in decisions])


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True})
def update_filter_rules(
    rules: Annotated[str | None, Field(description="Nội dung quy tắc (tiếng Việt, dạng gạch đầu dòng)")] = None,
    mode: Annotated[Literal["append", "replace"], Field(description="append = thêm vào cuối, replace = thay toàn bộ")]
    = "append",
    categories: Annotated[list[CategoryItem] | None, Field(description="Thay TOÀN BỘ danh mục phân loại")] = None,
) -> dict:
    """Xem / cập nhật tiêu chí lọc email và danh mục phân loại (vd: 'luôn giữ email từ @doitac.vn', 'bỏ bản tin X').
    Không truyền gì = chỉ xem quy tắc hiện hành."""
    if rules is not None and mode == "append":
        rules = db.filter_rules().rstrip() + "\n" + rules.strip()
    return db.save_rules(rules, [c.model_dump() for c in categories] if categories is not None else None)


@mcp.tool(annotations=READ_ONLY)
def get_overview() -> dict:
    """Bức tranh chung: hôm nay, tổng email đã giữ, khoảng ngày có dữ liệu, số chờ duyệt, các nhóm phân loại
    (mã + số lượng), người gửi nhiều nhất, số nhân viên. Gọi đầu tiên khi chưa rõ dữ liệu có gì."""
    return {"today": db.today(), "timezone": settings.timezone.key,
            "work_days": settings.work_days, **db.overview(), "zalo": zalo.summary()}


@mcp.tool(annotations=READ_ONLY)
def get_report(report_id: Annotated[int, Field(description="id email")]) -> dict:
    """Xem đầy đủ một email: nội dung, người nhận, CC, phân loại, tóm tắt, luồng và FILE ĐÍNH KÈM — mỗi file có
    `text` (văn bản đã trích từ PDF/Word/Excel/PowerPoint/CSV, hoặc OCR từ PDF scan / ảnh) và `read_status` (đã đọc /
    đã đọc bằng OCR / đang chờ OCR / chưa hỗ trợ...). File 'đang chờ OCR' thường có văn bản sau vài phút.
    Khi trả lời dựa trên file đính kèm, nêu rõ tên file."""
    r = db.get_report(report_id)
    if not r:
        raise ValueError(f"Không tìm thấy email id={report_id}")
    return r


@mcp.tool(annotations=READ_ONLY)
def get_reports_content(
    date_from: DateStr = None,
    date_to: DateStr = None,
    employee: Employee = None,
    category: Category = None,
    tag: Tag = None,
    sender_domain: Domain = None,
    query: Annotated[str | None, Field(description="Chỉ lấy email chứa các từ này (không dấu được)")] = None,
    max_chars_each: Annotated[int, Field(ge=200, le=20000, description="Cắt bớt mỗi email")] = 4000,
    limit: Annotated[int, Field(ge=1, le=100)] = 40,
    important_only: ImportantOnly = False,
    since: Since = None,
    until: Until = None,
) -> dict:
    """NỘI DUNG ĐẦY ĐỦ các email để đọc kỹ/tổng hợp/so sánh (mặc định: hôm nay), kèm văn bản file đính kèm.
    Vd: báo cáo hôm nay của cả nhóm (category=bao_cao_ngay), mọi trao đổi với khách X tuần này, email quan trọng
    3 ngày qua (important_only=true, since='3d'). Vượt limit thì giữ email quan trọng + mới nhất."""
    if not date_from and not date_to and not query and not tag and not since and not until and not important_only:
        date_from = date_to = db.today()
    res = db.reports_full(date_from, date_to, employee, max_chars_each, limit, category=category, tag=tag,
                          q=query, sender_domain=sender_domain, important_only=important_only, since=since,
                          until=until)
    return {"date_from": date_from, "date_to": date_to, "since": db.parse_moment(since), "until":
            db.parse_moment(until, "until"), "count": len(res["reports"]), "total_matching": res["total_matching"],
            "truncated_list": res["total_matching"] > len(res["reports"]), "reports": res["reports"]}


@mcp.tool(annotations=READ_ONLY)
def get_digest(
    date_from: DateStr = None,
    date_to: DateStr = None,
    employee: Employee = None,
    category: Category = None,
    tag: Tag = None,
    sender_domain: Domain = None,
    query: Annotated[str | None, Field(description="Chỉ lấy email chứa các từ này")] = None,
    limit: Annotated[int, Field(ge=1, le=1000)] = 300,
    important_only: ImportantOnly = False,
    since: Since = None,
    until: Until = None,
) -> dict:
    """Điểm tin GỌN cho khoảng thời gian dài/nhiều email: mỗi email 1 dòng (tóm tắt), nhóm theo phân loại, kèm
    danh sách email QUAN TRỌNG (important). Dùng cho câu hỏi tổng quát: 'tuần này có gì nổi bật', 'tháng 10 làm việc
    với khách hàng nào', 'các vướng mắc gần đây'. Mặc định 7 ngày gần nhất (hoặc từ since)."""
    if not date_from and not date_to and not since:
        t = _date.fromisoformat(db.today())
        date_from, date_to = (t - timedelta(days=6)).isoformat(), t.isoformat()
    return {"date_from": date_from, "date_to": date_to, "since": db.parse_moment(since),
            "until": db.parse_moment(until, "until"),
            **db.digest(date_from, date_to, employee, category, tag, query, sender_domain, limit,
                        important_only=important_only, since=since, until=until)}


@mcp.tool(annotations=READ_ONLY)
def search_reports(
    query: Annotated[str, Field(description="Từ khoá, không cần dấu (vd: 'hop dong ABC', 'trễ tiến độ')")],
    date_from: DateStr = None,
    date_to: DateStr = None,
    employee: Employee = None,
    category: Category = None,
    tag: Tag = None,
    sender_domain: Domain = None,
    status: Status = "kept",
    sort: Annotated[Literal["relevance", "newest", "oldest"], Field(
        description="relevance = khớp nhất; oldest = theo dòng thời gian (xem diễn biến)")] = "relevance",
    limit: Annotated[int, Field(ge=1, le=100)] = 20,
    important_only: ImportantOnly = False,
    since: Since = None,
    until: Until = None,
) -> dict:
    """Tìm kiếm toàn văn (tiêu đề, nội dung, tóm tắt, tag, tên + VĂN BẢN file đính kèm, người gửi), không phân biệt dấu.
    Ưu tiên khớp tất cả từ, nếu không có thì khớp bất kỳ từ nào."""
    return db.search_reports(query, date_from, date_to, employee, limit, status=status, category=category,
                             tag=tag, sender_domain=sender_domain, sort=sort, important_only=important_only,
                             since=since, until=until)


@mcp.tool(annotations=READ_ONLY)
def count_emails(
    group_by: Annotated[
        Literal["day", "week", "month", "weekday", "sender", "domain", "department", "category", "tag", "source",
                "status"],
        Field(description="Chiều thống kê"),
    ],
    date_from: DateStr = None,
    date_to: DateStr = None,
    employee: Employee = None,
    category: Category = None,
    tag: Tag = None,
    sender_domain: Domain = None,
    query: Annotated[str | None, Field(description="Chỉ đếm email chứa các từ này")] = None,
    status: Status = "kept",
    limit: Annotated[int, Field(ge=1, le=500)] = 100,
    important_only: ImportantOnly = False,
    since: Since = None,
    until: Until = None,
) -> dict:
    """Đếm / thống kê / xếp hạng email theo một chiều, có lọc. Vd: số email theo tháng, ai gửi nhiều nhất,
    khách hàng (domain) nào trao đổi nhiều, tag nào nổi bật, bao nhiêu email nhắc tới 'hợp đồng' mỗi tuần."""
    return db.aggregate(group_by, date_from=date_from, date_to=date_to, employee=employee, category=category,
                        tag=tag, sender_domain=sender_domain, q=query, status=status, limit=limit,
                        important_only=important_only, since=since, until=until)


@mcp.tool(annotations=READ_ONLY)
def get_thread(
    report_id: Annotated[int | None, Field(description="id một email trong luồng")] = None,
    thread_id: Annotated[str | None, Field(description="Hoặc thread_id")] = None,
    max_chars_each: Annotated[int, Field(ge=200, le=20000)] = 3000,
) -> dict:
    """Toàn bộ email trong cùng cuộc trao đổi, theo thứ tự thời gian (diễn biến, ai trả lời gì)."""
    return db.thread(thread_id, report_id, max_chars_each)


@mcp.tool(annotations=READ_ONLY)
def find_attention_items(
    date_from: DateStr = None,
    date_to: DateStr = None,
    employee: Employee = None,
    category: Category = None,
    sender_domain: Domain = None,
    keywords: Annotated[list[str] | None, Field(
        description="Thêm cụm từ cần dò (vd ['chậm giao hàng', 'đổi trả']), không cần dấu")] = None,
    only_keywords: Annotated[bool, Field(
        description="true = chỉ dò các cụm trong keywords, bỏ danh sách mặc định")] = False,
    limit: Annotated[int, Field(ge=1, le=200)] = 50,
    since: Since = None,
    until: Until = None,
) -> dict:
    """Dò email cần CHÚ Ý / XỬ LÝ: email đã đánh dấu QUAN TRỌNG (xếp trước) + email nhắc tới vướng mắc, khó khăn,
    chậm/trễ tiến độ, quá hạn, gấp, sự cố, khiếu nại, rủi ro, xin ý kiến/chỉ đạo, đề xuất, công nợ... (mặc định 7 ngày
    gần nhất, mới nhất trước). Mỗi kết quả có 'important', 'matched' (cụm từ khớp) và snippet. Dùng cho: 'có vấn đề
    gì cần tôi xử lý', 'tuần này nhóm gặp vướng mắc gì', 'khách nào đang phàn nàn'."""
    if not date_from and not date_to and not since:
        t = _date.fromisoformat(db.today())
        date_from, date_to = (t - timedelta(days=6)).isoformat(), t.isoformat()
    return {"date_from": date_from, "date_to": date_to, "since": db.parse_moment(since),
            **db.attention_items(date_from, date_to, employee, category, sender_domain, keywords, only_keywords,
                                 limit, since=since, until=until)}


@mcp.tool(annotations=READ_ONLY)
def get_sender_profile(
    sender: Annotated[str, Field(description="Email người gửi, tên miền ('khachhang.vn' / '@khachhang.vn'), "
                                             "tên (không dấu được) hoặc phòng ban")],
    date_from: DateStr = None,
    date_to: DateStr = None,
    recent: Annotated[int, Field(ge=1, le=50, description="Số email gần nhất trả về")] = 10,
) -> dict:
    """Hồ sơ trao đổi với một người / khách hàng (tên miền) / phòng ban: tổng số email, lần đầu - lần cuối,
    các người gửi, phân bố theo nhóm, tag nổi bật, các email gần nhất kèm tóm tắt.
    Dùng cho: 'tình hình làm việc với khách hàng X', 'anh An gần đây gửi gì', 'phòng Kỹ thuật báo cáo những gì'."""
    return db.sender_profile(sender, date_from, date_to, recent)


@mcp.tool(annotations=READ_ONLY)
def check_submissions(date: DateStr = None) -> dict:
    """Ai đã nộp / chưa nộp báo cáo ngày (mặc định hôm nay), dựa trên danh sách nhân viên."""
    return db.submission_status(date or db.today())


@mcp.tool(annotations=READ_ONLY)
def report_stats(
    date_from: Annotated[str, Field(description="YYYY-MM-DD")],
    date_to: Annotated[str, Field(description="YYYY-MM-DD")],
) -> dict:
    """Mức độ nộp báo cáo ngày trong khoảng ngày: số báo cáo theo người & theo ngày, ngày làm việc chưa nộp."""
    return db.stats(date_from, date_to)


@mcp.tool(annotations=READ_ONLY)
def list_employees(include_inactive: bool = False) -> list[dict]:
    """Danh sách nhân viên (email, tên, phòng ban)."""
    return db.list_employees(include_inactive)
