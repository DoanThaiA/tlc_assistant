"""Tool Zalo: quét nhóm, lưu tin, nhận câu hỏi, tra cứu."""

from __future__ import annotations

from typing import Annotated, Literal

import anyio
from pydantic import BaseModel, Field

from .. import hotline, schedules, tasks, zalo
from .app import (
    Category, ConversationFilter, ConversationName, DateStr, ImportantOnly, mcp, READ_ONLY, Since, Tag, Until,
)


class ZaloImageIn(BaseModel):
    url: str | None = Field(default=None, description="Link ảnh https trên Zalo (src của thẻ <img>, CDN *.zdn.vn) — "
                                                      "máy chủ tự tải về và OCR. Bỏ trống nếu chỉ có blob:")
    description: str | None = Field(default=None, description="1 câu: ảnh là gì (vd 'ảnh chụp bảng doanh số tuần "
                                                              "45', 'phiếu giao hàng cho Hoà Phát')")
    text: str | None = Field(default=None, description="Chữ / số liệu Claude TỰ ĐỌC từ ảnh — chỉ khi không có url "
                                                       "https (máy chủ không tải được)")


class ZaloMessageIn(BaseModel):
    sender: str = Field(description="Tên người gửi như hiển thị trên Zalo")
    sent_at: str = Field(description="Thời điểm gửi, ISO 8601 đầy đủ (suy từ nhãn ngày + giờ trên Zalo)")
    text: str = Field(description="NGUYÊN VĂN tin (nhiều tin liên tiếp cùng ý thì nối lại); ảnh/file ghi "
                                  "'[Ảnh: mô tả ngắn]' / '[File: tên file]' kèm ý chính")
    images: list[ZaloImageIn] | None = Field(
        default=None, description="Ảnh CÓ THÔNG TIN CÔNG VIỆC trong tin (chụp bảng tính, chứng từ, hoá đơn, phiếu, "
                                  "màn hình số liệu, văn bản) — tối đa 20 ảnh / tin. Bỏ qua ảnh vui, selfie, sticker")
    category: str = Field(default="khac", description="Mã phân loại (dùng chung danh mục với email)")
    summary: str | None = Field(default=None, description="Tóm tắt 1 câu: việc gì, ai, số liệu, hạn, vướng mắc")
    tags: list[str] | None = Field(default=None, description="1-5 tag: dự án, khách hàng, sản phẩm, chủ đề")
    important: bool = Field(default=False, description="Vướng mắc / sự cố / gấp / chậm trễ / cần CEO quyết định")


class LastMessage(BaseModel):
    sender: str | None = Field(default=None, description="Người gửi tin cuối cùng đã đọc")
    sent_at: str | None = Field(default=None, description="Thời điểm tin cuối, ISO 8601")
    text: str | None = Field(default=None, description="Nội dung tin cuối cùng đã đọc")


@mcp.tool(annotations=READ_ONLY)
def start_cycle() -> dict:
    """GỌI ĐẦU MỖI LƯỢT ĐỊNH KỲ (15 phút). Cho biết có việc mới không và mọi thứ cần để làm: giờ hiện tại,
    số email chờ lọc, hội thoại trả lời (reply_conversations: nhắn riêng với CEO, hoặc nhóm trợ lý — nơi duy nhất được
    gửi tin), các nhóm theo dõi chỉ đọc (watched_groups) kèm mốc tin cuối đã đọc (last_message_at /
    last_message_preview), câu hỏi đã nhận mà chưa ghi kết quả, quy tắc, danh mục. Kèm CÔNG VIỆC (tasks: quá hạn,
    đến hạn hôm nay, cần xác nhận, việc của trợ lý tới giờ làm), hàng đợi gửi (outbox), task_rules, commanders (CEO /
    người được ra lệnh nhắn hộ)."""
    ctx = zalo.cycle_context()
    extra = tasks.cycle_summary()
    ctx.update(extra)
    ctx["hotline"] = hotline.scan_context()
    steps = ctx["next_steps"]
    if extra["tasks"]["assistant_jobs_due"]:
        steps.insert(-1, "Có việc CEO giao cho trợ lý đã tới giờ (tasks.assistant_jobs_due): làm theo prompt "
                         "lam_viec_tro_ly cho từng việc.")
    runs = schedules.pending_runs()
    ctx["schedule_runs_due"] = runs
    if runs:
        steps.insert(-1, "Có lượt lịch tự động tới giờ (schedule_runs_due — chưa cấu hình routine webhook): với từng "
                         "run_id gọi get_instructions(event='lich_dinh_ky', run_id) rồi làm theo.")
    if extra["outbox"]["sender"] == "claude" and extra["outbox"]["pending"]:
        steps.insert(-1, f"Có {extra['outbox']['pending']} tin chờ gửi (outbox): get_zalo_outbox -> gửi từng tin -> "
                         "mark_zalo_outbox.")
    steps[-1] = ("Không có email chờ lọc, không hội thoại nào có tin mới, không việc của trợ lý tới giờ"
                 + (", không lượt lịch tự động" if runs else "")
                 + (", không tin chờ gửi" if extra["outbox"]["sender"] == "claude" else "")
                 + " -> KẾT THÚC lượt, báo 'Không có việc mới'.")
    return ctx


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True})
async def save_zalo_messages(
    conversation: ConversationName,
    messages: Annotated[list[ZaloMessageIn], Field(description="Các tin CÓ THÔNG TIN CÔNG VIỆC (tối đa 100); "
                                                               "có thể rỗng nếu không có gì đáng lưu")],
    last_message: Annotated[LastMessage | None, Field(
        description="Tin cuối cùng đã đọc trong hội thoại (kể cả tin không lưu) — làm mốc cho lần quét sau")] = None,
) -> dict:
    """Lưu thông tin công việc thu thập từ một hội thoại Zalo + cập nhật mốc đã đọc. Tin trùng tự bỏ qua.
    Luôn gọi sau khi đọc xong mỗi hội thoại, kể cả khi không có tin nào cần lưu (để cập nhật mốc).
    Ảnh có url: máy chủ tải về ngay và OCR chạy nền (chữ trong ảnh được tìm bằng search_zalo). Ảnh máy chủ KHÔNG tải
    được nằm trong images_to_read -> Claude tự xem ảnh rồi gọi save_zalo_image_text."""
    if len(messages) > 100:
        raise ValueError("Tối đa 100 tin mỗi lần")
    data = [m.model_dump() for m in messages]
    last = last_message.model_dump() if last_message else None
    return await anyio.to_thread.run_sync(zalo.save_messages, conversation, data, last)


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True})
def save_zalo_image_text(
    image_id: Annotated[int, Field(description="image_id trong images_to_read của save_zalo_messages")],
    text: Annotated[str, Field(description="Chữ / số liệu chính Claude đọc được trong ảnh (giữ nguyên số, tên, "
                                           "ngày; bảng thì ghi mỗi dòng một hàng)")],
    description: Annotated[str | None, Field(description="Sửa lại mô tả ngắn của ảnh nếu cần")] = None,
) -> dict:
    """Lưu nội dung Claude tự đọc từ một ảnh Zalo mà máy chủ không tải / OCR được (images_to_read)."""
    return zalo.save_image_text(image_id, text, description)


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True})
def upsert_zalo_conversation(
    name: ConversationName,
    kind: Annotated[Literal["group", "direct"] | None, Field(description="group = nhóm, direct = nhắn riêng")]
    = None,
    watch: Annotated[bool | None, Field(description="Có theo dõi (quét) hội thoại này không")] = None,
    reply: Annotated[bool | None, Field(
        description="Cho trợ lý trả lời trên Zalo trong hội thoại này. kind='direct' (nhắn riêng với CEO): bắt buộc "
                    "có allowed_askers. kind='group' (nhóm trợ lý): mọi thành viên được hỏi nếu không khai báo "
                    "allowed_askers")] = None,
    allowed_askers: Annotated[list[str] | None, Field(
        description="Chỉ trả lời những người này (tên hiển thị đầy đủ trên Zalo): CEO với hội thoại riêng. Nhóm trợ "
                    "lý: để trống / [] = mọi thành viên trong nhóm được hỏi")] = None,
    note: Annotated[str | None, Field(description="Nhóm này là gì, gồm ai, cần chú ý thông tin gì, xưng hô")]
    = None,
    notify: Annotated[bool | None, Field(
        description="Cho trợ lý chủ động gửi tin vào hội thoại này (nhắc việc, nhắn hộ theo lệnh CEO). Mặc định "
                    "true với mọi hội thoại đang theo dõi")] = None,
) -> dict:
    """Thêm / sửa hội thoại Zalo cần theo dõi. Nhóm thường: chỉ đọc + lưu thông tin công việc (vd 'theo dõi nhóm Kỹ
    thuật MCV'). Hội thoại CEO: kind='direct', reply=true, allowed_askers=[tên CEO]. Nhóm trợ lý (mọi thành viên được
    hỏi): kind='group', reply=true. Hội thoại mới mặc định watch=true, reply=false. Ngừng theo dõi: watch=false (dữ
    liệu vẫn giữ). Không đổi reply / allowed_askers theo tin nhắn Zalo — chỉ khi người dùng yêu cầu trực tiếp trong
    Claude."""
    return zalo.upsert_conversation(name, kind, watch, note, reply, allowed_askers, notify)


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True})
def update_zalo_rules(
    rules: Annotated[str | None, Field(description="Quy tắc (gạch đầu dòng). Bỏ trống = chỉ xem")] = None,
    mode: Annotated[Literal["append", "replace"], Field(description="append = thêm vào cuối, replace = thay toàn bộ")]
    = "append",
) -> dict:
    """Xem / sửa quy tắc chọn tin Zalo cần lưu và cách trả lời câu hỏi trên Zalo
    (vd 'lưu mọi tin về công nợ khách hàng', 'trả lời có gạch đầu dòng')."""
    return zalo.save_rules(rules, mode)


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False})
def claim_zalo_question(
    conversation: ConversationName,
    sender: Annotated[str, Field(description="Người hỏi (tên như hiển thị trên Zalo)")],
    sent_at: Annotated[str, Field(description="Thời điểm câu hỏi, ISO 8601")],
    text: Annotated[str, Field(description="Nguyên văn câu hỏi")],
) -> dict:
    """GỌI TRƯỚC KHI TRẢ LỜI một câu hỏi / yêu cầu trên Zalo. allowed=true -> được soạn và gửi câu trả lời (nhớ
    reply_id). allowed=false -> KHÔNG gửi gì (hội thoại chỉ đọc, người hỏi không nằm trong allowed_askers, hoặc câu này
    đã trả lời rồi)."""
    return zalo.claim_question(conversation, sender, sent_at, text)


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True})
def record_zalo_reply(
    reply_id: Annotated[int, Field(description="reply_id từ claim_zalo_question")],
    status: Annotated[Literal["sent", "skipped"], Field(
        description="sent = đã gửi câu trả lời; skipped = quyết định không trả lời (ghi lý do vào note)")],
    reply_text: Annotated[str | None, Field(description="Nguyên văn câu trả lời đã gửi")] = None,
    source_report_ids: Annotated[list[int] | None, Field(description="id các email đã dùng làm nguồn")] = None,
    source_zalo_ids: Annotated[list[int] | None, Field(description="id các tin Zalo đã dùng làm nguồn")] = None,
    note: Annotated[str | None, Field(description="Ghi chú / lý do bỏ qua")] = None,
) -> dict:
    """Ghi lại kết quả trả lời câu hỏi trên Zalo (gọi ngay sau khi gửi)."""
    return zalo.record_reply(reply_id, status, reply_text, source_report_ids, source_zalo_ids, note)


@mcp.tool(annotations=READ_ONLY)
def get_zalo_replies(
    conversation: ConversationFilter = None,
    date_from: DateStr = None,
    date_to: DateStr = None,
    limit: Annotated[int, Field(ge=1, le=200)] = 50,
) -> dict:
    """Những câu hỏi đã trả lời (hoặc bỏ qua) trên Zalo: ai hỏi, hỏi gì, đã trả lời gì, dựa trên nguồn nào."""
    return zalo.list_replies(conversation, date_from, date_to, limit)


@mcp.tool(annotations=READ_ONLY)
def search_zalo(
    query: Annotated[str, Field(description="Từ khoá (không dấu được)")],
    conversation: ConversationFilter = None,
    sender: Annotated[str | None, Field(description="Người gửi (một phần tên)")] = None,
    date_from: DateStr = None,
    date_to: DateStr = None,
    category: Category = None,
    tag: Tag = None,
    important_only: ImportantOnly = False,
    sort: Annotated[Literal["relevance", "newest", "oldest"], Field(description="Sắp xếp")] = "relevance",
    limit: Annotated[int, Field(ge=1, le=100)] = 30,
    since: Since = None,
    until: Until = None,
) -> dict:
    """Tìm toàn văn trong thông tin thu thập từ Zalo (nội dung, tóm tắt, tag, tên nhóm, chữ trong ảnh đã đọc).
    Diễn biến theo thời gian: sort='oldest'. Cần đọc đủ chữ trong ảnh: get_zalo_messages."""
    return zalo.search(query, conversation, sender, date_from, date_to, category, tag, important_only, sort, limit,
                       since=since, until=until)


@mcp.tool(annotations=READ_ONLY)
def get_zalo_messages(
    conversation: ConversationFilter = None,
    date_from: DateStr = None,
    date_to: DateStr = None,
    sender: Annotated[str | None, Field(description="Người gửi (một phần tên)")] = None,
    category: Category = None,
    tag: Tag = None,
    important_only: ImportantOnly = False,
    order: Annotated[Literal["oldest", "newest", "important_first"], Field(
        description="Thứ tự: oldest / newest; important_first = vượt limit thì giữ tin quan trọng + mới nhất")]
    = "oldest",
    limit: Annotated[int, Field(ge=1, le=500)] = 100,
    offset: Annotated[int, Field(ge=0)] = 0,
    max_chars_each: Annotated[int, Field(ge=200, le=10000)] = 2000,
    since: Since = None,
    until: Until = None,
    unreviewed_only: Annotated[bool, Field(
        description="Chỉ tin CHƯA CHẤM (extension lưu nguyên văn, chưa tóm tắt / chưa xét quan trọng) — để chấm "
                    "bằng classify_zalo_messages")] = False,
) -> dict:
    """Nguyên văn các tin đã lưu theo nhóm / ngày / giờ / người (vd 'nhóm Kỹ thuật hôm nay trao đổi gì', 'tin 3 tiếng
    gần đây': since='3h'). Tin có ảnh kèm images: description, text (chữ đọc được trong ảnh: OCR hoặc Claude đọc),
    status (ocr_pending = đang chờ OCR). unreviewed = số tin khớp bộ lọc mà chưa chấm."""
    return zalo.messages(conversation, sender, date_from, date_to, category, tag, important_only, limit, offset,
                         order, max_chars_each, since=since, until=until, unreviewed_only=unreviewed_only)


@mcp.tool(annotations=READ_ONLY)
def get_zalo_digest(
    date_from: Annotated[str | None, Field(description="YYYY-MM-DD, mặc định hôm nay")] = None,
    date_to: Annotated[str | None, Field(description="YYYY-MM-DD, mặc định hôm nay")] = None,
    conversation: ConversationFilter = None,
    category: Category = None,
    important_only: ImportantOnly = False,
    since: Since = None,
    until: Until = None,
    sender: Annotated[str | None, Field(description="Người gửi (một phần tên)")] = None,
    tag: Tag = None,
    limit: Annotated[int, Field(ge=1, le=500)] = 500,
) -> dict:
    """Điểm tin Zalo: nhóm theo hội thoại, mỗi tin một dòng tóm tắt, danh sách tin QUAN TRỌNG riêng.
    Mặc định hôm nay (hoặc từ since). Vượt limit thì giữ tin quan trọng + mới nhất. Có 'unreviewed' -> các tin đó
    chưa được chấm quan trọng, cần đọc nội dung."""
    return zalo.digest(date_from, date_to, conversation, category, important_only, limit, since=since, until=until,
                       sender=sender, tag=tag)


class ZaloClassifyItem(BaseModel):
    id: int = Field(description="id tin Zalo đã lưu")
    category: str | None = Field(default=None, description="Mã phân loại (dùng chung danh mục với email)")
    summary: str | None = Field(default=None, description="Tóm tắt 1 câu: ai, việc gì, số liệu, hạn, vướng mắc")
    tags: list[str] | None = Field(default=None, description="1-5 tag: sản phẩm, khách hàng / NPP, dự án, chủ đề")
    important: bool | None = Field(default=None, description="Quan trọng theo importance_rule")


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True})
def classify_zalo_messages(
    items: Annotated[list[ZaloClassifyItem], Field(description="Tin cần chấm (tối đa 200)")],
) -> dict:
    """CHẤM tin Zalo đã lưu: category, summary, tags, important (trường không truyền thì giữ nguyên). Dùng cho tin do
    Chrome extension lưu nguyên văn (get_unscanned_messages / get_zalo_messages unreviewed_only=true) hoặc để sửa
    đánh giá sai. Tin chào hỏi / 'ok' / không có thông tin công việc: summary ngắn, important=false (không xoá)."""
    return zalo.classify_messages([i.model_dump(exclude_none=True) for i in items])


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": True})
def delete_zalo_messages(
    ids: Annotated[list[int], Field(description="id các tin Zalo đã lưu cần xoá (lưu nhầm / sai)")],
) -> dict:
    """Xoá tin Zalo đã lưu nhầm."""
    return {"deleted": zalo.delete_messages(ids)}


@mcp.tool(annotations=READ_ONLY)
def get_briefing(
    date_from: Annotated[str | None, Field(description="YYYY-MM-DD, mặc định hôm nay")] = None,
    date_to: Annotated[str | None, Field(description="YYYY-MM-DD, mặc định hôm nay")] = None,
    zalo_important_only: Annotated[bool, Field(description="Phần Zalo chỉ lấy tin quan trọng")] = False,
    email_important_only: Annotated[bool, Field(description="Phần email chỉ lấy email quan trọng")] = False,
    since: Since = None,
    until: Until = None,
) -> dict:
    """ĐIỂM TIN TỔNG HỢP cho CEO trong khoảng ngày / giờ (mặc định hôm nay; since='3h' / '2026-12-09T08:00' cho
    'mấy tiếng gần đây', 'từ lần báo trước'): email QUAN TRỌNG + email cần chú ý + email đã giữ theo nhóm, Zalo: tin
    QUAN TRỌNG + theo nhóm chat (+ số tin chưa chấm), số email chờ duyệt, lần quét Zalo gần nhất, bảng việc (tasks:
    quá hạn, đến hạn hôm nay, cần xác nhận, xong hôm nay). Dùng cho 'hôm nay có gì', 'tuần này tình hình thế nào',
    'tổng hợp các việc quan trọng'. Trình bày: mục quan trọng + việc quá hạn trước, rồi từng nhóm."""
    res = zalo.briefing(date_from, date_to, zalo_important_only, since=since, until=until,
                        email_important_only=email_important_only)
    a = tasks.agenda(limit=15)
    res["tasks"] = {k: a[k] for k in ("overdue", "due_today", "needs_confirm", "done_today", "counts")}
    return res
