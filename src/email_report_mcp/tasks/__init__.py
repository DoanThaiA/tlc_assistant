"""Công việc & nhắc việc + hàng đợi tin trợ lý gửi lên Zalo (outbox).

Nguồn việc:
  - Zalo: sếp giao việc trong nhóm, nhân viên xin duyệt / xin ý kiến, hẹn lịch... (Claude trích khi quét nhóm)
  - Email: giao việc, xin duyệt, hạn hợp đồng, thư chờ phản hồi (Claude trích khi lọc email)
  - CEO ra lệnh qua Zalo ("nhắc anh 3h chiều mai họp", "giao Dũng gửi báo giá trước thứ 6", "nhắn nhóm BLĐ...")

Loại việc (TYPES): giao_viec | sep_can_lam | cho_phan_hoi | tro_ly_lam | nhac_hen.

Máy chủ (không phải Claude) quyết định LÚC NÀO nhắc: bộ hẹn giờ chạy nền mỗi ~30 giây (tick) tính mốc nhắc theo
chính sách (remind_policy: trước hạn, sáng ngày đến hạn, giờ không làm phiền, trần số tin), báo CEO việc quá hạn, gửi
điểm việc sáng / tổng kết chiều -> tạo tin trong zalo_outbox. Chrome extension (hoặc Claude in Chrome) lấy tin từ
outbox, gửi đúng hội thoại rồi báo kết quả. Việc giao cho trợ lý (tro_ly_lam) đến giờ thì gọi routine (webhook).

Quyền gửi tin: chỉ vào hội thoại đang theo dõi có notify=1 (mặc định mọi hội thoại đã cấu hình). Trả lời câu hỏi chỉ ở
hội thoại reply. Nhắn hộ sang hội thoại khác chỉ khi người ra lệnh là CEO (allowed_askers của hội thoại nhắn riêng)
hoặc người trong remind_policy.commanders.
"""

from .. import db  # noqa: F401
from ..config import settings  # noqa: F401
from .policy import (  # noqa: F401
    ACTIVE, after_quiet, DEFAULT_POLICY, DEFAULT_TASK_RULES, due_label, IMPORTANCE_RULE, is_quiet, log, policy,
    PRIORITIES, save_policy, save_task_rules, SOURCES, STATUSES, task_rules, TYPES, WEEKDAYS, _at, _hm, _iso, _now,
)
from .people import ceo_conversation, commanders, is_commander, resolve_people, _can_notify  # noqa: F401
from .rows import _outbox_out, _OUTBOX_SELECT  # noqa: F401
from .reminders import plan_reminders  # noqa: F401
from .store import _tokens, agenda, cycle_summary, delete_task, get_task, list_tasks, save_tasks, update_task  # noqa: F401
from .outbox import (  # noqa: F401
    claim_outbox, list_outbox, LOCK_MINUTES, mark_outbox, MAX_ATTEMPTS, MAX_TEXT, OUTBOX_KINDS, OUTBOX_STATUSES,
    queue_message, request_send, retry_outbox, send_from_web,
)
from .routine import (  # noqa: F401
    JOB_MAX_FAILS, mark_scanned, post_routine, routine_headers, ROUTINE_INSTRUCTIONS, routine_ready, set_runner,
    unscanned_messages,
)
from .scheduler import start_scheduler, tick  # noqa: F401
from .overview import admin_save_settings, admin_settings, admin_stats  # noqa: F401
