"""Bảng đường dẫn REST: (phương thức, đường dẫn, handler)."""

from __future__ import annotations

from typing import Any

from . import accounts, assistant, ceo, demo, employees, emails, guides, pages, sources, work, zalo

ROUTES = [
    # Trang web
    ("GET", "/", pages.index),
    ("GET", "/assets/{name:path}", pages.asset),
    # Tài khoản
    ("POST", "/api/login", accounts.login),
    ("POST", "/api/logout", accounts.logout),
    ("GET", "/api/me", accounts.me),
    ("POST", "/api/account/password", accounts.account_password),
    ("GET", "/api/users", accounts.users_list),
    ("POST", "/api/users", accounts.user_create),
    ("PUT", "/api/users/{id:int}", accounts.user_update),
    ("DELETE", "/api/users/{id:int}", accounts.user_delete),
    # Hướng dẫn sử dụng
    ("GET", "/api/guide", guides.guide_get),
    ("PUT", "/api/guide", guides.guide_put),
    ("DELETE", "/api/guide", guides.guide_reset),
    ("GET", "/api/guide/edit", guides.guide_edit),
    ("POST", "/api/guide/preview", guides.guide_preview),
    ("POST", "/api/guide/images", guides.guide_image_add),
    ("PUT", "/api/guide/info", guides.guide_info_put),
    ("GET", "/api/guide/images/{name}", guides.guide_image),
    # Email báo cáo
    ("GET", "/api/overview", emails.overview),
    ("GET", "/api/submissions", emails.submissions),
    ("GET", "/api/stats", emails.stats),
    ("GET", "/api/imports", emails.imports),
    ("GET", "/api/reports", emails.reports_list),
    ("POST", "/api/reports", emails.report_create),
    ("POST", "/api/reports/delete", emails.reports_bulk_delete),
    ("POST", "/api/reports/review", emails.reports_review),
    ("POST", "/api/reports/purge-discarded", emails.reports_purge),
    ("GET", "/api/reports/{id:int}/thread", emails.report_thread),
    ("GET", "/api/rules", emails.rules_get),
    ("PUT", "/api/rules", emails.rules_put),
    ("GET", "/api/reports/{id:int}", emails.report_get),
    ("PUT", "/api/reports/{id:int}", emails.report_update),
    ("DELETE", "/api/reports/{id:int}", emails.report_delete),
    # Nhân viên
    ("GET", "/api/employees", employees.employees_list),
    ("POST", "/api/employees", employees.employee_create),
    ("POST", "/api/employees/import", employees.employees_import),
    ("GET", "/api/employees/{id:int}", employees.employee_get),
    ("PUT", "/api/employees/{id:int}", employees.employee_update),
    ("DELETE", "/api/employees/{id:int}", employees.employee_delete),
    # Zalo
    ("GET", "/api/replies", zalo.replies_list),
    ("GET", "/api/replies/stats", zalo.replies_stats),
    ("GET", "/api/replies/{id:int}", zalo.reply_get),
    ("GET", "/api/zalo/conversations", zalo.zalo_conversations),
    ("POST", "/api/zalo/conversations", zalo.zalo_conversation_create),
    ("PUT", "/api/zalo/conversations/{id:int}", zalo.zalo_conversation_update),
    ("DELETE", "/api/zalo/conversations/{id:int}", zalo.zalo_conversation_delete),
    ("GET", "/api/zalo/messages", zalo.zalo_messages_list),
    ("GET", "/api/zalo/messages/stats", zalo.zalo_messages_stats),
    ("POST", "/api/zalo/messages/delete", zalo.zalo_messages_delete),
    ("GET", "/api/zalo/messages/{id:int}", zalo.zalo_message_get),
    ("PUT", "/api/zalo/messages/{id:int}", zalo.zalo_message_update),
    ("GET", "/api/zalo/rules", zalo.zalo_rules_get),
    ("PUT", "/api/zalo/rules", zalo.zalo_rules_put),
    # Công việc, hàng đợi gửi, lịch tự động
    ("GET", "/api/tasks", work.tasks_list),
    ("POST", "/api/tasks", work.task_create),
    ("GET", "/api/tasks/settings", work.task_settings_get),
    ("PUT", "/api/tasks/settings", work.task_settings_put),
    ("GET", "/api/tasks/{id:int}", work.task_get),
    ("PUT", "/api/tasks/{id:int}", work.task_update),
    ("DELETE", "/api/tasks/{id:int}", work.task_delete),
    ("GET", "/api/outbox", work.outbox_list),
    ("POST", "/api/outbox/claim", work.outbox_claim),
    ("POST", "/api/outbox/{id:int}/result", work.outbox_result),
    ("POST", "/api/outbox/{id:int}/cancel", work.outbox_cancel),
    ("POST", "/api/outbox/{id:int}/retry", work.outbox_retry),
    ("GET", "/api/schedules", work.schedules_list),
    ("POST", "/api/schedules", work.schedule_create),
    ("POST", "/api/schedules/claim", work.schedule_claim),
    ("GET", "/api/schedules/runs", work.schedule_runs),
    ("POST", "/api/schedules/runs/{id:int}/fired", work.schedule_run_fired),
    ("GET", "/api/schedules/runs/{id:int}", work.schedule_run_get),
    ("POST", "/api/schedules/runs/{id:int}/close", work.schedule_run_close),
    ("PUT", "/api/schedules/{id:int}", work.schedule_update),
    ("DELETE", "/api/schedules/{id:int}", work.schedule_delete),
    ("POST", "/api/schedules/{id:int}/run", work.schedule_run_now),
]


def register(mcp: Any) -> None:
    for method, path, handler in ROUTES + assistant.ROUTES + ceo.ROUTES + sources.ROUTES + demo.ROUTES:
        mcp.custom_route(path, methods=[method])(handler)
