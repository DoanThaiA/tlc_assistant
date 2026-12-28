"""Bộ tool / prompt MCP cho Claude. Import các module con để đăng ký tool vào `mcp`."""

from .app import mcp  # noqa: F401
from . import emails, prompts, work, zalo  # noqa: F401  (đăng ký tool)
