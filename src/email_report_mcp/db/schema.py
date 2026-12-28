"""Lược đồ SQLite và giá trị mặc định (nhóm phân loại, quy tắc lọc)."""

from __future__ import annotations


SCHEMA = """
CREATE TABLE IF NOT EXISTS employees (
    id          INTEGER PRIMARY KEY,
    email       TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL,
    department  TEXT,
    active      INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS reports (
    id            INTEGER PRIMARY KEY,
    message_id    TEXT NOT NULL UNIQUE,
    source        TEXT,                 -- vd: gmail, outlook, manual
    sender_email  TEXT NOT NULL,
    sender_name   TEXT,
    subject       TEXT,
    report_date   TEXT NOT NULL,        -- YYYY-MM-DD (ngày của nội dung email)
    sent_at       TEXT,                 -- ISO 8601 theo múi giờ cấu hình
    body_text     TEXT,
    attachments   TEXT,                 -- JSON [{name, ...}]
    to_addrs      TEXT,
    cc_addrs      TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_reports_date ON reports(report_date);
CREATE INDEX IF NOT EXISTS idx_reports_sender ON reports(sender_email, report_date);

-- Bảng FTS lưu văn bản đã bỏ dấu, rowid = reports.id (chỉ chứa email chờ duyệt / đã giữ)
CREATE VIRTUAL TABLE IF NOT EXISTS reports_fts USING fts5(
    subject, body, sender, tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TABLE IF NOT EXISTS import_log (
    id          INTEGER PRIMARY KEY,
    at          TEXT NOT NULL,
    source      TEXT,
    received    INTEGER DEFAULT 0,
    inserted    INTEGER DEFAULT 0,
    duplicate   INTEGER DEFAULT 0,
    failed      INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS app_settings (
    key    TEXT PRIMARY KEY,
    value  TEXT
);

-- Tài khoản đăng nhập trang web (xem users.py). AUTOINCREMENT: id không dùng lại, phiên của tài khoản đã xoá
-- không thể trùng sang tài khoản mới
CREATE TABLE IF NOT EXISTS users (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    username       TEXT NOT NULL UNIQUE,         -- chữ thường
    name           TEXT NOT NULL,
    role           TEXT NOT NULL DEFAULT 'user', -- admin | user
    password_hash  TEXT,                         -- NULL (chỉ admin) = dùng ADMIN_PASSWORD trong .env
    active         INTEGER NOT NULL DEFAULT 1,
    version        INTEGER NOT NULL DEFAULT 1,   -- tăng = đăng xuất mọi phiên cũ
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    last_login_at  TEXT
);
INSERT OR IGNORE INTO users(username, name, role) VALUES('admin', 'Quản trị viên', 'admin');

-- Ảnh admin tải lên cho trang Hướng dẫn sử dụng (xem guide/)
CREATE TABLE IF NOT EXISTS guide_images (
    name        TEXT PRIMARY KEY,
    width       INTEGER NOT NULL,
    height      INTEGER NOT NULL,
    data        BLOB NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ===== ZALO: nhóm chat theo dõi + thông tin công việc thu thập được (xem zalo.py) =====
CREATE TABLE IF NOT EXISTS zalo_conversations (
    id                    INTEGER PRIMARY KEY,
    name                  TEXT NOT NULL UNIQUE,     -- tên nhóm / người đúng như hiển thị trên Zalo
    name_norm             TEXT NOT NULL UNIQUE,     -- tên không dấu, để tra cứu
    kind                  TEXT NOT NULL DEFAULT 'group',    -- group | direct
    watch                 INTEGER NOT NULL DEFAULT 1,       -- 1 = quét hội thoại này
    reply                 INTEGER NOT NULL DEFAULT 0,       -- 1 = trả lời câu hỏi trên Zalo trong hội thoại này
    allowed_askers        TEXT,                     -- chỉ trả lời những người này (phân tách dấu phẩy); trống = ai cũng được
    note                  TEXT,                     -- nhóm này là gì, gồm ai, theo dõi việc gì
    last_message_key      TEXT,                     -- mốc tin cuối đã đọc
    last_message_at       TEXT,
    last_message_preview  TEXT,
    last_scanned_at       TEXT,
    created_at            TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS zalo_messages (
    id               INTEGER PRIMARY KEY,
    conversation_id  INTEGER NOT NULL REFERENCES zalo_conversations(id) ON DELETE CASCADE,
    msg_key          TEXT NOT NULL UNIQUE,         -- chống lưu trùng
    sender           TEXT,
    sent_at          TEXT NOT NULL,                -- ISO 8601 theo múi giờ cấu hình
    msg_date         TEXT NOT NULL,                -- YYYY-MM-DD
    text             TEXT NOT NULL,                -- nguyên văn (có thể gộp nhiều tin liên tiếp)
    category         TEXT,                         -- dùng chung danh mục với email
    summary          TEXT,                         -- tóm tắt 1 câu do Claude viết
    tags             TEXT,                         -- ",tag-1,tag-2,"
    important        INTEGER NOT NULL DEFAULT 0,   -- vướng mắc / gấp / cần CEO quyết
    created_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_zalo_messages_conv ON zalo_messages(conversation_id, sent_at);
CREATE INDEX IF NOT EXISTS idx_zalo_messages_date ON zalo_messages(msg_date);

CREATE VIRTUAL TABLE IF NOT EXISTS zalo_messages_fts USING fts5(
    body, meta, sender, tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TABLE IF NOT EXISTS zalo_replies (
    id               INTEGER PRIMARY KEY,
    conversation_id  INTEGER NOT NULL REFERENCES zalo_conversations(id) ON DELETE CASCADE,
    msg_key          TEXT NOT NULL UNIQUE,         -- câu hỏi nào (chống trả lời 2 lần)
    asker            TEXT,
    asked_at         TEXT,
    question         TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'claimed',  -- claimed (đang soạn) | sent (đã gửi) | skipped (không trả lời)
    reply_text       TEXT,
    source_report_ids  TEXT,                       -- JSON [id email đã dùng]
    source_zalo_ids    TEXT,                       -- JSON [id tin Zalo đã dùng]
    note             TEXT,                         -- lý do bỏ qua...
    created_at       TEXT NOT NULL,
    replied_at       TEXT
);
CREATE INDEX IF NOT EXISTS idx_zalo_replies_conv ON zalo_replies(conversation_id, created_at);

-- File đính kèm chờ OCR (PDF scan, ảnh). Nội dung file chỉ giữ TẠM ở đây, xoá ngay sau khi OCR xong (xem ocr.py)
CREATE TABLE IF NOT EXISTS ocr_queue (
    id           INTEGER PRIMARY KEY,
    report_id    INTEGER NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
    att_index    INTEGER NOT NULL,
    att_name     TEXT NOT NULL,
    mime_type    TEXT,
    data         BLOB NOT NULL,
    tries        INTEGER NOT NULL DEFAULT 0,
    next_try_at  TEXT NOT NULL,
    last_error   TEXT,
    created_at   TEXT NOT NULL
);

-- Ảnh trong tin Zalo (chụp bảng tính, chứng từ, hoá đơn...): mô tả ngắn của Claude + chữ đọc được (OCR hoặc Claude
-- tự đọc). Ảnh gốc chỉ giữ TẠM ở cột data cho tới khi OCR xong (xem ocr.py)
CREATE TABLE IF NOT EXISTS zalo_images (
    id           INTEGER PRIMARY KEY,
    message_id   INTEGER NOT NULL REFERENCES zalo_messages(id) ON DELETE CASCADE,
    url          TEXT,
    description  TEXT,
    status       TEXT NOT NULL,   -- ocr_pending | ok | no_text | described | download_failed | no_ocr | error
    text         TEXT,
    source       TEXT,            -- ocr | claude
    note         TEXT,
    data         BLOB,
    tries        INTEGER NOT NULL DEFAULT 0,
    next_try_at  TEXT,
    last_error   TEXT,
    created_at   TEXT NOT NULL,
    UNIQUE(message_id, url)
);
CREATE INDEX IF NOT EXISTS idx_zalo_images_msg ON zalo_images(message_id);
CREATE INDEX IF NOT EXISTS idx_zalo_images_queue ON zalo_images(status, next_try_at);

-- ===== CÔNG VIỆC & NHẮC VIỆC (xem tasks.py) =====
-- Việc trợ lý theo dõi: sếp giao cho nhân viên, việc chờ CEO, chờ phản hồi, việc giao cho trợ lý, nhắc hẹn
CREATE TABLE IF NOT EXISTS work_tasks (
    id                    INTEGER PRIMARY KEY,
    type                  TEXT NOT NULL DEFAULT 'giao_viec',  -- giao_viec | sep_can_lam | cho_phan_hoi | tro_ly_lam | nhac_hen
    title                 TEXT NOT NULL,                      -- việc gì (ngắn gọn)
    detail                TEXT,                               -- nguyên văn / chi tiết
    assigner              TEXT,                               -- người giao
    assignee              TEXT,                               -- người làm (nhiều người cách nhau dấu phẩy)
    assignee_employee_id  INTEGER REFERENCES employees(id) ON DELETE SET NULL,
    mentions              TEXT,                               -- JSON [tên Zalo cần @ khi nhắc]
    conversation_id       INTEGER REFERENCES zalo_conversations(id) ON DELETE SET NULL,  -- nơi giao việc
    remind_conversation_id INTEGER REFERENCES zalo_conversations(id) ON DELETE SET NULL, -- nơi nhắc (trống = tự chọn)
    source                TEXT NOT NULL DEFAULT 'zalo',       -- zalo | email | ceo | admin
    source_zalo_id        INTEGER REFERENCES zalo_messages(id) ON DELETE SET NULL,
    source_report_id      INTEGER REFERENCES reports(id) ON DELETE SET NULL,
    source_reply_id       INTEGER REFERENCES zalo_replies(id) ON DELETE SET NULL,
    authorized            INTEGER NOT NULL DEFAULT 0,         -- 1 = do CEO / người được ra lệnh yêu cầu
    dedupe_key            TEXT UNIQUE,
    priority              TEXT NOT NULL DEFAULT 'normal',     -- normal | high
    status                TEXT NOT NULL DEFAULT 'open',       -- open | in_progress | done | cancelled
    needs_confirm         INTEGER NOT NULL DEFAULT 0,         -- 1 = trợ lý chưa chắc (chưa nhắc tới khi xác nhận)
    due_at                TEXT,                               -- hạn, ISO 8601
    due_text              TEXT,                               -- nguyên văn hạn: "trước 5h chiều mai"
    remind_plan           TEXT,                               -- JSON [ISO] các mốc nhắc còn lại
    next_remind_at        TEXT,
    remind_count          INTEGER NOT NULL DEFAULT 0,
    last_reminded_at      TEXT,
    escalated_at          TEXT,                               -- đã báo CEO việc quá hạn
    job_fired_at          TEXT,                               -- việc của trợ lý: đã gọi routine lúc nào
    done_at               TEXT,
    done_note             TEXT,
    created_at            TEXT NOT NULL,
    updated_at            TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_work_tasks_status ON work_tasks(status, due_at);
CREATE INDEX IF NOT EXISTS idx_work_tasks_remind ON work_tasks(status, next_remind_at);

CREATE VIRTUAL TABLE IF NOT EXISTS work_tasks_fts USING fts5(
    title, detail, people, tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TABLE IF NOT EXISTS work_task_events (
    id       INTEGER PRIMARY KEY,
    task_id  INTEGER NOT NULL REFERENCES work_tasks(id) ON DELETE CASCADE,
    at       TEXT NOT NULL,
    type     TEXT NOT NULL,   -- created | updated | reminded | escalated | progress | done | cancelled | reopened | note | job_due
    actor    TEXT,
    detail   TEXT
);
CREATE INDEX IF NOT EXISTS idx_work_task_events_task ON work_task_events(task_id, id);

-- Hàng đợi tin trợ lý GỬI lên Zalo (trả lời, nhắn hộ, nhắc việc, điểm việc). Chrome extension (hoặc Claude in
-- Chrome) lấy tin -> gửi đúng hội thoại -> báo kết quả.
CREATE TABLE IF NOT EXISTS zalo_outbox (
    id               INTEGER PRIMARY KEY,
    conversation_id  INTEGER NOT NULL REFERENCES zalo_conversations(id) ON DELETE CASCADE,
    kind             TEXT NOT NULL,              -- reply | relay | reminder | overdue | digest | job
    text             TEXT NOT NULL,
    mentions         TEXT,                       -- JSON [tên Zalo cần @]
    task_ids         TEXT,                       -- JSON [id việc liên quan]
    reply_id         INTEGER REFERENCES zalo_replies(id) ON DELETE SET NULL,
    requested_by     TEXT,                       -- ai yêu cầu (nhắn hộ) / "trợ lý" (tự động)
    dedupe_key       TEXT UNIQUE,
    status           TEXT NOT NULL DEFAULT 'queued',  -- queued | sending | sent | failed | cancelled | expired
    send_after       TEXT NOT NULL,
    expires_at       TEXT,
    attempts         INTEGER NOT NULL DEFAULT 0,
    locked_until     TEXT,
    locked_by        TEXT,
    error            TEXT,
    created_at       TEXT NOT NULL,
    sent_at          TEXT
);
CREATE INDEX IF NOT EXISTS idx_zalo_outbox_status ON zalo_outbox(status, send_after);
CREATE INDEX IF NOT EXISTS idx_zalo_outbox_conv ON zalo_outbox(conversation_id, sent_at);

-- ===== LỊCH TỰ ĐỘNG: báo cáo định kỳ trợ lý gửi CEO (xem schedules.py) =====
CREATE TABLE IF NOT EXISTS ceo_schedules (
    id               INTEGER PRIMARY KEY,
    name             TEXT NOT NULL,
    preset           TEXT NOT NULL DEFAULT 'custom',  -- diem_tin_sang | canh_bao_quan_trong | viec_can_xu_ly | nhac_nop_bao_cao | tong_hop_ngay | thong_ke_tuan | custom
    instructions     TEXT,                            -- yêu cầu thêm / yêu cầu của lịch tuỳ chỉnh
    times            TEXT NOT NULL,                   -- JSON ["07:45", "14:00"]
    weekdays         TEXT NOT NULL,                   -- JSON [1..7], 1 = Thứ Hai
    conversation_id  INTEGER REFERENCES zalo_conversations(id) ON DELETE SET NULL,  -- NULL = chat riêng với CEO
    skip_if_empty    INTEGER NOT NULL DEFAULT 0,      -- 1 = không có gì mới thì không gửi
    enabled          INTEGER NOT NULL DEFAULT 1,
    active_since     TEXT NOT NULL,                   -- chỉ chạy các giờ sau mốc này (tạo / bật / đổi giờ)
    created_by       TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ceo_schedule_runs (
    id           INTEGER PRIMARY KEY,
    schedule_id  INTEGER NOT NULL REFERENCES ceo_schedules(id) ON DELETE CASCADE,
    slot         TEXT NOT NULL,                   -- giờ chạy theo lịch (ISO)
    source       TEXT NOT NULL DEFAULT 'auto',    -- auto | manual
    status       TEXT NOT NULL DEFAULT 'pending', -- pending | fired | done | skipped | failed | expired
    attempts     INTEGER NOT NULL DEFAULT 0,      -- số lần gọi routine
    next_try_at  TEXT,
    fired_at     TEXT,
    finished_at  TEXT,
    since        TEXT,                            -- dữ liệu từ mốc này (lượt trước / mặc định theo loại lịch)
    error        TEXT,
    note         TEXT,
    outbox_ids   TEXT,                            -- JSON [id tin trong zalo_outbox]
    fired_by     TEXT,                            -- server (ROUTINE_WEBHOOK_URL) | extension (Chrome gọi hộ)
    session_url  TEXT,                            -- link phiên Claude do routine tạo (nếu biết)
    UNIQUE(schedule_id, slot)
);
CREATE INDEX IF NOT EXISTS idx_schedule_runs_status ON ceo_schedule_runs(status, next_try_at);
"""

# Cột thêm sau (tự migrate CSDL cũ). Email cũ mặc định "kept".
_NEW_REPORT_COLUMNS = {
    "status": "TEXT NOT NULL DEFAULT 'kept'",
    "category": "TEXT",
    "tags": "TEXT",          # dạng ",tag-1,tag-2," để lọc bằng LIKE
    "summary": "TEXT",       # tóm tắt 1-3 câu do Claude viết khi duyệt
    "thread_id": "TEXT",     # id luồng hội thoại (Gmail thread)
    "labels": "TEXT",        # nhãn Gmail, phân tách dấu phẩy
    "reviewed_at": "TEXT",
    "review_note": "TEXT",
    "important": "INTEGER NOT NULL DEFAULT 0",  # 1 = email quan trọng (gấp / vướng / cần CEO quyết), đặt khi duyệt
}

STATUSES = ("pending", "kept", "discarded")

DEFAULT_CATEGORIES = [
    {"code": "bao_cao_ngay", "name": "Báo cáo công việc hằng ngày/tuần của nhân viên"},
    {"code": "giao_viec", "name": "Giao việc, chỉ đạo, trao đổi công việc nội bộ"},
    {"code": "khach_hang", "name": "Khách hàng, đối tác: báo giá, hợp đồng, đơn hàng, phản hồi"},
    {"code": "du_an", "name": "Tiến độ, vướng mắc, kế hoạch dự án"},
    {"code": "tai_chinh", "name": "Hoá đơn, thanh toán, công nợ, ngân sách"},
    {"code": "nhan_su", "name": "Nhân sự: tuyển dụng, nghỉ phép, chính sách"},
    {"code": "hop_lich", "name": "Lịch họp, sự kiện, biên bản họp"},
    {"code": "thi_truong", "name": "Tin tức, bản tin, báo cáo thị trường/ngành phục vụ công việc"},
    {"code": "he_thong", "name": "Thông báo hệ thống/công cụ làm việc quan trọng"},
    {"code": "khac", "name": "Liên quan công việc nhưng chưa rõ nhóm"},
]

DEFAULT_RULES = """GIỮ LẠI (liên quan công việc):
- Email từ nhân viên, đồng nghiệp, cấp trên; báo cáo công việc ngày/tuần.
- Trao đổi với khách hàng, đối tác, nhà cung cấp: báo giá, hợp đồng, đơn hàng, khiếu nại, phản hồi.
- Hoá đơn, chứng từ, thanh toán, công nợ của công ty.
- Lịch họp, biên bản, kế hoạch, tiến độ dự án.
- Bản tin / báo cáo thị trường, ngành nghề mà công ty theo dõi.
- Thông báo quan trọng từ hệ thống làm việc (đơn hàng mới, lỗi hệ thống, hạn nộp...).

LOẠI BỎ (không liên quan):
- Quảng cáo, khuyến mãi, marketing, bản tin đăng ký không phục vụ công việc.
- Mạng xã hội, diễn đàn, thông báo ứng dụng cá nhân.
- Mã OTP, cảnh báo đăng nhập, đặt lại mật khẩu, xác minh tài khoản.
- Email cá nhân, gia đình, mua sắm cá nhân.
- Spam, lừa đảo, email tự động không có nội dung công việc.

KHI PHÂN VÂN: giữ lại với nhóm "khac" và ghi lý do vào note."""

# Bảng của thiết kế cũ (lưu việc giao cho trợ lý) — đã bỏ
_DROPPED_TABLES = ("zalo_actions", "task_events", "tasks_fts", "tasks")
