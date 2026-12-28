"""Tool công việc, ca Hotline, gửi tin, lịch tự động."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from .. import hotline, schedules, tasks, zalo
from .app import ConversationFilter, ConversationName, DateStr, mcp, READ_ONLY
from .prompts import ASSISTANT_JOB_PROMPT_TEMPLATE, SCAN_PROMPT, ZALO_REQUEST_PROMPT_TEMPLATE


TaskType = Literal["giao_viec", "sep_can_lam", "cho_phan_hoi", "tro_ly_lam", "nhac_hen"]


class TaskIn(BaseModel):
    type: TaskType = Field(default="giao_viec", description=(
        "giao_viec = giao cho nhân viên; sep_can_lam = CEO cần làm / duyệt; cho_phan_hoi = đang chờ người khác trả "
        "lời; tro_ly_lam = CEO giao cho trợ lý (tới giờ trợ lý tự làm); nhac_hen = nhắc lịch / hẹn đúng giờ"))
    title: str = Field(description="Việc gì, ngắn gọn (vd 'Gửi báo giá đèn LED cho Hoà Phát')")
    detail: str | None = Field(default=None, description="Nguyên văn câu giao việc / chi tiết cần biết")
    assignee: str | None = Field(default=None, description="Người làm, tên như trên Zalo / email; nhiều người cách "
                                                           "dấu phẩy ('Dũng, Hướng'). tro_ly_lam: để trống")
    assigner: str | None = Field(default=None, description="Người giao việc")
    due_at: str | None = Field(default=None, description="Hạn / giờ hẹn, ISO 8601 đầy đủ (quy đổi theo task_rules). "
                                                         "Không rõ thì để trống")
    due_text: str | None = Field(default=None, description="Nguyên văn hạn ('trước 5h chiều mai')")
    conversation: str | None = Field(default=None, description="Hội thoại Zalo nơi việc được giao (nhắc người làm "
                                                               "trong nhóm này)")
    remind_in: str | None = Field(default=None, description="Nhắc trong hội thoại này thay vì mặc định (vd nhắc lịch "
                                                            "cho Dũng, Hướng trong nhóm Ban lãnh đạo)")
    mentions: list[str] | None = Field(default=None, description="Tên Zalo người được nhắc (mặc định = assignee); tin chỉ ghi tên, không gắn thẻ @")
    remind_at: list[str] | None = Field(default=None, description="Mốc nhắc CEO chỉ định (ISO). Bỏ trống = máy chủ "
                                                                  "tự tính theo chính sách nhắc")
    priority: Literal["normal", "high"] = "normal"
    needs_confirm: bool = Field(default=False, description="Chưa chắc là việc / ai làm / hạn nào: chưa nhắc cho tới "
                                                           "khi CEO xác nhận")
    source_zalo_id: int | None = Field(default=None, description="id tin Zalo nguồn (kết quả save_zalo_messages)")
    source_report_id: int | None = Field(default=None, description="id email nguồn")
    reply_id: int | None = Field(default=None, description="reply_id của câu lệnh (claim_zalo_question) khi CEO ra "
                                                           "lệnh qua Zalo — bắt buộc với tro_ly_lam")


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True})
def save_tasks(
    items: Annotated[list[TaskIn], Field(description="Các việc cần theo dõi (tối đa 50)")],
) -> dict:
    """Ghi nhận VIỆC cần theo dõi / nhắc (từ tin Zalo, email, hoặc lệnh của CEO). Máy chủ chống trùng, khớp tên
    người với danh sách nhân viên để nhận đúng người, tự tính mốc nhắc theo hạn. Trả về created (kèm #id, mốc nhắc),
    duplicates (đã có -> update_task nếu cần), possible_duplicates, warnings (tên trùng -> hỏi lại CEO)."""
    if len(items) > 50:
        raise ValueError("Tối đa 50 việc mỗi lần")
    return tasks.save_tasks([x.model_dump() for x in items])


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True})
def update_task(
    task_id: Annotated[int, Field(description="Mã việc (#id)")],
    status: Annotated[Literal["open", "in_progress", "done", "cancelled"] | None, Field(
        description="done = đã xong, in_progress = đang làm, cancelled = huỷ, open = mở lại")] = None,
    note: Annotated[str | None, Field(description="Bằng chứng / ghi chú: ai báo, ở đâu, lúc nào, nội dung")] = None,
    due_at: Annotated[str | None, Field(description="Hạn mới ISO 8601 ('' = bỏ hạn)")] = None,
    due_text: Annotated[str | None, Field(description="Nguyên văn hạn mới")] = None,
    title: Annotated[str | None, Field(description="Sửa tên việc")] = None,
    assignee: Annotated[str | None, Field(description="Đổi người làm")] = None,
    priority: Annotated[Literal["normal", "high"] | None, Field(description="Mức ưu tiên")] = None,
    needs_confirm: Annotated[bool | None, Field(description="false = CEO đã xác nhận, bắt đầu nhắc")] = None,
    remind_at: Annotated[list[str] | None, Field(description="Đặt lại các mốc nhắc (ISO)")] = None,
    snooze_until: Annotated[str | None, Field(description="Hoãn nhắc tới thời điểm này (ISO)")] = None,
    remind_in: Annotated[str | None, Field(description="Đổi hội thoại nhận nhắc")] = None,
    reply_id: Annotated[int | None, Field(description="Tin CEO nhắn xác nhận (từ claim_zalo_question) — bắt buộc khi "
                                                      "xác nhận việc tro_ly_lam lấy từ tin quét được")] = None,
) -> dict:
    """Cập nhật việc: xong / đang làm / huỷ / mở lại, đổi hạn (tự tính lại mốc nhắc), đổi người, hoãn nhắc, xác
    nhận việc. Dùng khi người làm báo xong trong nhóm, hoặc CEO nhắn 'xong #12', 'dời #12 sang thứ 6', 'huỷ #12'."""
    data = {k: v for k, v in {"status": status, "note": note, "due_text": due_text, "title": title,
                              "assignee": assignee, "priority": priority, "needs_confirm": needs_confirm,
                              "remind_at": remind_at, "snooze_until": snooze_until, "reply_id": reply_id}.items() if v is not None}
    if due_at is not None:
        data["due_at"] = due_at or None
    if remind_in is not None:
        data["remind_in"] = remind_in or None
    return tasks.update_task(task_id, data)


@mcp.tool(annotations=READ_ONLY)
def list_tasks(
    status: Annotated[Literal["active", "overdue", "open", "in_progress", "done", "cancelled", "all"], Field(
        description="active = đang mở (mặc định), overdue = quá hạn")] = "active",
    type: Annotated[str | None, Field(description="Loại việc, nhiều loại cách dấu phẩy")] = None,
    assignee: Annotated[str | None, Field(description="Người làm (một phần tên, không dấu được)")] = None,
    conversation: ConversationFilter = None,
    q: Annotated[str | None, Field(description="Từ khoá trong tên / chi tiết việc (không dấu được)")] = None,
    due_from: DateStr = None,
    due_to: DateStr = None,
    needs_confirm: Annotated[bool | None, Field(description="Chỉ việc cần xác nhận (true) / đã xác nhận")] = None,
    limit: Annotated[int, Field(ge=1, le=200)] = 50,
) -> dict:
    """Tìm việc theo trạng thái / người / nhóm / từ khoá / hạn. Sắp theo hạn gần nhất."""
    return tasks.list_tasks(status, type, assignee, conversation, q, due_from, due_to, needs_confirm, None, limit)


@mcp.tool(annotations=READ_ONLY)
def get_task(task_id: Annotated[int, Field(description="Mã việc (#id)")]) -> dict:
    """Chi tiết một việc: nguồn (tin Zalo / email / lệnh CEO), lịch sử (tạo, nhắc, báo xong...), các tin đã gửi."""
    t = tasks.get_task(task_id)
    if not t:
        raise ValueError(f"Không có việc #{task_id}")
    return t


@mcp.tool(annotations=READ_ONLY)
def get_task_agenda(date: DateStr = None) -> dict:
    """Bảng việc (mặc định hôm nay): quá hạn, đến hạn hôm nay, sắp tới 7 ngày, chưa có hạn, cần xác nhận, xong hôm
    nay. Dùng cho 'hôm nay có việc gì', 'việc nào đang trễ'."""
    return tasks.agenda(date)


class HotlineCaseIn(BaseModel):
    source_zalo_id: int | None = Field(default=None, description="id tin Zalo báo lỗi đầu tiên (máy chủ lấy giờ "
                                                                 "nhận, người báo, nhóm từ tin này; chống trùng)")
    product: str = Field(description="Mã / tên sản phẩm ngắn gọn như trong tin (vd 'Led dây S28', 'Pha điện lưới "
                                     "200w')")
    issue: str = Field(description="Nội dung vấn đề 1 câu, kèm NPP / đại lý nếu có")
    reporter: str | None = Field(default=None, description="Người báo (mặc định = người gửi tin nguồn)")
    received_at: str | None = Field(default=None, description="Giờ nhận ISO (mặc định = giờ tin nguồn)")
    department: str | None = Field(default=None, description="Bộ phận phụ trách: Kỹ thuật | Chất lượng | Đóng gói | "
                                                             "Kho vận | NCC | Sản xuất | Bảo hành. Không rõ: trống")
    cause: str | None = Field(default=None, description="Nguyên nhân (nếu đã nêu)")
    note: str | None = Field(default=None, description="Hướng xử lý / ghi chú (thu hồi về QAC, gửi bù, đổi trả...)")
    response_zalo_id: int | None = Field(default=None, description="id tin phản hồi đầu tiên của nhà máy / QA")


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True})
def save_hotline_cases(
    items: Annotated[list[HotlineCaseIn], Field(description="Các ca mới (tối đa 30)")],
) -> dict:
    """Ghi CA HOTLINE mới (phản ánh lỗi / sự cố sản phẩm trong nhóm Hotline) vào sổ; máy chủ tự đưa sang Google
    Sheet tổng hợp hotline. Trùng tin nguồn -> duplicates; cùng người báo + sản phẩm trong 3 ngày -> possible_duplicates
    (xem lại, ca cũ thì dùng update_hotline_case)."""
    if len(items) > 30:
        raise ValueError("Tối đa 30 ca mỗi lần")
    return hotline.save_cases([x.model_dump() for x in items])


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True})
def update_hotline_case(
    case_id: Annotated[int, Field(description="Mã ca (số trong HL-<số>)")],
    response_zalo_id: Annotated[int | None, Field(description="id tin phản hồi đầu tiên của nhà máy / QA (máy chủ "
                                                              "tự lấy ngày phản hồi, giữ tin sớm nhất)")] = None,
    department: Annotated[str | None, Field(description="Bộ phận phụ trách")] = None,
    cause: Annotated[str | None, Field(description="Nguyên nhân")] = None,
    note: Annotated[str | None, Field(description="Ghi chú / hướng xử lý (ghi ĐẦY ĐỦ: nội dung cũ + ý mới)")] = None,
    product: Annotated[str | None, Field(description="Sửa mã SP")] = None,
    issue: Annotated[str | None, Field(description="Sửa nội dung vấn đề")] = None,
    reporter: Annotated[str | None, Field(description="Sửa người báo")] = None,
    received_at: Annotated[str | None, Field(description="Sửa giờ nhận (ISO)")] = None,
    closed: Annotated[bool | None, Field(description="true = đã xử lý xong cho khách, false = mở lại")] = None,
) -> dict:
    """Cập nhật diễn biến một ca Hotline: phản hồi đầu tiên, nguyên nhân, hướng xử lý, bộ phận, đóng ca. Dòng tương
    ứng trong Google Sheet được cập nhật ở lần đồng bộ sau (ô người dùng đã tự sửa thì giữ nguyên)."""
    return hotline.update_case(case_id, {
        "response_zalo_id": response_zalo_id, "department": department, "cause": cause, "note": note,
        "product": product, "issue": issue, "reporter": reporter, "received_at": received_at, "closed": closed})


@mcp.tool(annotations=READ_ONLY)
def list_hotline_cases(
    status: Annotated[Literal["all", "open", "closed", "unresponded", "unsynced"], Field(
        description="open = đang xử lý, unresponded = chưa có phản hồi, unsynced = chưa ghi vào Sheet")] = "all",
    q: Annotated[str | None, Field(description="Từ khoá: sản phẩm, vấn đề, nguyên nhân... (không dấu được)")] = None,
    reporter: Annotated[str | None, Field(description="Người báo (một phần tên)")] = None,
    since: Annotated[str | None, Field(description="Từ mốc: '7d', 'hom nay', 'YYYY-MM-DD'")] = None,
    until: Annotated[str | None, Field(description="Tới mốc")] = None,
    limit: Annotated[int, Field(ge=1, le=500)] = 50,
) -> dict:
    """Sổ ca Hotline (mới nhất trước): mã HL-, ngày nhận, người báo, sản phẩm, vấn đề, bộ phận, nguyên nhân, ghi chú,
    đã phản hồi chưa / sau mấy ngày, đã đóng chưa, đã ghi vào Sheet chưa."""
    return hotline.list_cases(status, q, since, until, reporter, limit)


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "openWorldHint": True})
def send_zalo_message(
    conversation: ConversationName,
    text: Annotated[str, Field(description="Nội dung gửi, không markdown, trình bày TỪNG DÒNG (mỗi ý một dòng '- ', "
                                       "các phần cách một dòng trống; đoạn quá dài viết liền sẽ được máy chủ tự ngắt dòng). "
                                       "Người được nhắc chỉ ghi TÊN, KHÔNG dùng @ (máy chủ tự bỏ @)")],
    reply_id: Annotated[int | None, Field(
        description="reply_id của câu hỏi / lệnh (claim_zalo_question). Cùng hội thoại = trả lời; hội thoại khác = "
                    "nhắn hộ (chỉ khi người ra lệnh là CEO / commanders)")] = None,
    task_id: Annotated[int | None, Field(description="Việc CEO giao cho trợ lý (tro_ly_lam) mà tin này là kết quả")]
    = None,
    mentions: Annotated[list[str] | None, Field(description="Không dùng nữa (tin không gắn thẻ @), bỏ trống")] = None,
    send_after: Annotated[str | None, Field(description="Hẹn giờ gửi (ISO 8601), bỏ trống = gửi ngay")] = None,
    run_id: Annotated[int | None, Field(description="Lượt chạy lịch tự động ([SỰ KIỆN: lich_dinh_ky] run_id) mà tin "
                                                    "này là báo cáo — chỉ gửi vào hội thoại của lịch")] = None,
) -> dict:
    """GỬI TIN LÊN ZALO qua hàng đợi của máy chủ (Chrome extension gửi; outbox_sender='claude' thì Claude tự gửi bằng
    get_zalo_outbox). Máy chủ kiểm tra: hội thoại đang theo dõi + bật notify; trả lời phải có câu hỏi đã claim; nhắn hộ
    sang hội thoại khác chỉ khi người ra lệnh là CEO; báo cáo định kỳ (run_id) chỉ vào hội thoại của lịch; giới hạn số
    tin mỗi giờ. Tin trả lời gửi xong máy chủ tự ghi vào nhật ký trả lời."""
    return tasks.request_send(conversation, text, reply_id, task_id, mentions, send_after, run_id)


@mcp.tool(annotations={"readOnlyHint": True})
def get_instructions(
    event: Annotated[Literal["tin_zalo", "viec_tro_ly", "quet_viec", "lich_dinh_ky", "routine"], Field(
        description="tin_zalo = tin @ trợ lý / nhắn riêng do extension chuyển tới; viec_tro_ly = tới giờ làm việc "
                    "CEO giao (kèm task_id); quet_viec = quét việc trong tin Zalo / email mới; lich_dinh_ky = lịch "
                    "báo cáo định kỳ cho CEO (kèm run_id); routine = hướng dẫn chung cho routine")],
    task_id: Annotated[int | None, Field(description="Với viec_tro_ly")] = None,
    run_id: Annotated[int | None, Field(description="Với lich_dinh_ky")] = None,
) -> dict:
    """GỌI ĐẦU TIÊN trong routine chạy theo sự kiện: trả các bước phải làm cho sự kiện này (do máy chủ quản lý, luôn
    là bản mới nhất) kèm giờ hiện tại và người được ra lệnh."""
    p = tasks.policy()
    base = {"now": tasks._iso(tasks._now()), "commanders": tasks.commanders(), "outbox_sender": p["outbox_sender"]}
    if event == "lich_dinh_ky":
        if not run_id:
            raise ValueError("lich_dinh_ky cần run_id")
        return base | schedules.instructions(run_id)
    if event == "tin_zalo":
        steps = ZALO_REQUEST_PROMPT_TEMPLATE.format(conversation="(trong tin)", sender="(trong tin)",
                                                    sent_at="(trong tin)", text="(trong tin)")
        return base | {"steps": steps, "task_rules": tasks.task_rules(), "zalo_rules": zalo.rules()}
    if event == "viec_tro_ly":
        if not task_id:
            raise ValueError("viec_tro_ly cần task_id")
        return base | {"steps": ASSISTANT_JOB_PROMPT_TEMPLATE.format(task_id=task_id)}
    if event == "quet_viec":
        return base | {"steps": SCAN_PROMPT, "task_rules": tasks.task_rules(),
                       "importance_rule": tasks.IMPORTANCE_RULE}
    return base | {"steps": tasks.ROUTINE_INSTRUCTIONS}


@mcp.tool(annotations={"readOnlyHint": True})
def get_unscanned_messages(
    limit: Annotated[int, Field(ge=1, le=200)] = 80,
) -> dict:
    """Tin Zalo đã lưu nhưng CHƯA quét việc (cũ trước), kèm việc đang mở, quy tắc nhận diện việc, số email chờ lọc,
    và hotline (nhóm Hotline, quy tắc ghi ca, các ca đang mở). Quét xong lô thì gọi mark_messages_scanned(upto_id)."""
    res = tasks.unscanned_messages(limit)
    res["hotline"] = hotline.scan_context(res["messages"])
    return res


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True})
def mark_messages_scanned(
    upto_id: Annotated[int, Field(description="upto_id từ get_unscanned_messages")],
) -> dict:
    """Đánh dấu đã quét việc tới tin upto_id (lần sau không đưa lại)."""
    return tasks.mark_scanned(upto_id)


SchedulePreset = Literal["diem_tin_sang", "canh_bao_quan_trong", "viec_can_xu_ly", "nhac_nop_bao_cao", "tong_hop_ngay",
                         "thong_ke_tuan", "custom"]


@mcp.tool(annotations=READ_ONLY)
def list_schedules() -> dict:
    """Các lịch báo cáo tự động gửi CEO: tên, loại (preset), giờ chạy, ngày trong tuần, gửi vào đâu, bật / tắt, lần
    chạy tới (next_run), lần chạy gần nhất (kết quả). Kèm danh sách loại lịch (presets) để tạo mới. Dùng cho 'lịch nào
    đang chạy', 'mấy giờ trợ lý gửi điểm tin'."""
    res = schedules.list_schedules()
    res["recent_runs"] = schedules.list_runs(limit=10)["runs"]
    return res


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True})
def save_schedule(
    schedule_id: Annotated[int | None, Field(description="Sửa lịch có sẵn (#id từ list_schedules); trống = tạo mới")]
    = None,
    preset: Annotated[SchedulePreset | None, Field(description=(
        "Loại lịch: diem_tin_sang (điểm tin sáng), canh_bao_quan_trong (chỉ tin quan trọng mới, không có thì không "
        "gửi), viec_can_xu_ly (việc chờ CEO duyệt / quyết), nhac_nop_bao_cao (ai chưa nộp báo cáo), tong_hop_ngay "
        "(tổng hợp cuối ngày), thong_ke_tuan (tổng kết tuần), custom (tuỳ chỉnh — cần instructions)"))] = None,
    name: Annotated[str | None, Field(description="Tên lịch (mặc định theo loại)")] = None,
    times: Annotated[list[str] | None, Field(description="Giờ chạy HH:MM, vd ['07:45'] hoặc ['10:00','14:00']")]
    = None,
    weekdays: Annotated[list[int] | None, Field(description="Ngày chạy: 1 = Thứ Hai ... 7 = Chủ nhật (mặc định ngày "
                                                            "làm việc)")] = None,
    conversation: Annotated[str | None, Field(description="Gửi vào hội thoại này; trống = chat riêng với CEO. Hội "
                                                          "thoại khác cần lệnh CEO (reply_id)")] = None,
    instructions: Annotated[str | None, Field(description="Yêu cầu thêm cho trợ lý (bắt buộc với custom), vd 'chỉ "
                                                          "nêu khách hàng miền Bắc'")] = None,
    skip_if_empty: Annotated[bool | None, Field(description="true = không có gì mới thì không gửi")] = None,
    enabled: Annotated[bool | None, Field(description="Bật / tắt lịch")] = None,
    reply_id: Annotated[int | None, Field(description="reply_id của lệnh CEO trên Zalo (claim_zalo_question)")]
    = None,
) -> dict:
    """Tạo / sửa / bật / tắt LỊCH BÁO CÁO ĐỊNH KỲ gửi CEO (lặp theo giờ + ngày trong tuần). Máy chủ tới giờ gọi routine
    làm báo cáo rồi gửi qua hàng đợi Zalo. Chỉ CEO / người được ra lệnh (reply_id) hoặc người dùng Claude trực tiếp mới
    tạo / sửa; người khác trong nhóm yêu cầu -> từ chối. Trả về lịch kèm next_run (lần chạy tới)."""
    data: dict[str, Any] = {k: v for k, v in {
        "preset": preset, "name": name, "times": times, "weekdays": weekdays, "instructions": instructions,
        "skip_if_empty": skip_if_empty, "enabled": enabled}.items() if v is not None}
    if conversation is not None:
        data["conversation"] = conversation
    if not schedule_id and not preset:
        raise ValueError("Tạo lịch mới cần preset (loại lịch)")
    return schedules.save_schedule(data, "trợ lý (Claude)", schedule_id, reply_id, via_admin=False)


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True})
def finish_schedule_run(
    run_id: Annotated[int, Field(description="run_id của lượt lịch tự động")],
    status: Annotated[Literal["done", "skipped", "failed"], Field(
        description="done = đã gửi báo cáo; skipped = không có gì mới nên không gửi; failed = không làm được")],
    note: Annotated[str | None, Field(description="1 dòng: đã gửi gì / vì sao bỏ qua / lỗi gì")] = None,
) -> dict:
    """Kết thúc một lượt lịch tự động (gọi cuối cùng, sau send_zalo_message(..., run_id))."""
    return schedules.finish_run(run_id, status, note)


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False})
def get_zalo_outbox(
    limit: Annotated[int, Field(ge=1, le=20)] = 5,
    conversation: ConversationFilter = None,
) -> dict:
    """CHỈ khi outbox_sender='claude' (Claude in Chrome tự gửi): lấy các tin tới giờ gửi (đã khoá 5 phút cho lượt
    này). Gửi từng tin đúng hội thoại rồi gọi mark_zalo_outbox."""
    return tasks.claim_outbox(limit, "claude", conversation)


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True})
def mark_zalo_outbox(
    outbox_id: Annotated[int, Field(description="id tin trong hàng đợi")],
    status: Annotated[Literal["sent", "failed"], Field(description="sent = đã gửi và thấy tin hiện bên phải")],
    error: Annotated[str | None, Field(description="Lỗi khi failed (không tìm thấy hội thoại, không gửi được...)")]
    = None,
) -> dict:
    """Báo kết quả gửi một tin lấy từ get_zalo_outbox. failed: máy chủ tự thử lại (tối đa 3 lần)."""
    return tasks.mark_outbox(outbox_id, status, error, "claude")
