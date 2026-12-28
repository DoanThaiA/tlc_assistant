"""Kho dữ liệu SQLite (WAL + FTS5, tìm kiếm không dấu). Nơi khác chỉ dùng `db.<hàm>`."""

from ..config import settings  # noqa: F401
from .schema import DEFAULT_CATEGORIES, DEFAULT_RULES, SCHEMA, STATUSES  # noqa: F401
from .text import fts_term, nfc, norm, norm_tags, person_match, tags_list  # noqa: F401
from .core import (  # noqa: F401
    categories, Conflict, connect, filter_rules, get_setting, parse_moment, save_rules, set_setting, single_transaction, today,
    _check_date, _now,
)
from .employees import (  # noqa: F401
    admin_list_employees, create_employee, delete_employee, get_employee, known_employee_emails, list_employees,
    update_employee, upsert_employee, _clean_employee,
)
from .rows import get_report, _index_fts  # noqa: F401
from .reports import (  # noqa: F401
    delete_report, delete_reports, EDITABLE_REPORT_FIELDS, find_by_message_id, insert_report, merge_attachments,
    pending_emails, purge_discarded, refresh_content, review, update_report,
)
from .search import (  # noqa: F401
    attention_items, ATTENTION_KEYWORDS, digest, list_reports, reports_full, search_reports, sender_profile, thread,
    _snippet,
)
from .stats import (  # noqa: F401
    aggregate, checkpoint, list_imports, log_import, overview, sources, stats, submission_status,
)
from .migrate import init_db  # noqa: F401
