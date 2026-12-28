"""Một nguồn dữ liệu ngoài. Nối phần mềm thật = viết một lớp có fetch() rồi đăng ký bằng set_connectors()."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

KINDS = {"crm": "CRM", "accounting": "Phần mềm kế toán"}
GIVES = {"crm": "Khách hàng, đơn hàng, doanh thu theo vùng, cơ hội bán hàng",
         "accounting": "Tiền thu về, công nợ, số dư, khoản sắp thu chi"}
# Số nào do phần mềm nào giữ. Nối phần mềm đó rồi thì số trong email chỉ dùng để đối chiếu.
OWNERS = {"doanh_thu": "crm", "don_hang": "crm", "thu_tien": "accounting"}


@dataclass
class Batch:
    """records: [{"type", "ref", ...dữ liệu}] đã đổi kể từ cursor; cursor: mốc để lần sau lấy tiếp.

    crm:        customer {name, kind, region, owner, contact, monthly_sales, credit_limit, day}
                order    {day, region, customer, amount, status: won | cancelled, owner, items}
                deal     {name, customer, stage, amount, close_day, owner, note}
    accounting: receipt  {day, customer, amount}
                debt     {customer, overdue, days, day}
                balance  {day, amount}
                plan     {day, kind: in | out, label, amount, certain, status, customer}
    """
    records: list[dict] = field(default_factory=list)
    cursor: str = ""


class Connector(Protocol):
    id: str            # crm | accounting
    name: str
    simulated: bool

    def fetch(self, cursor: str) -> Batch:
        """Chỉ đọc. Lỗi kết nối thì ném ngoại lệ, câu lỗi sẽ hiện cho người dùng."""
        ...


_active: dict[str, Connector] = {}


def set_connectors(items: list[Connector]) -> None:
    _active.clear()
    _active.update({c.id: c for c in items})


def connected() -> dict[str, Connector]:
    return dict(_active)


def owner(code: str) -> Connector | None:
    """Phần mềm đang nối giữ số này (None = chưa có, số phải lấy từ báo cáo)."""
    return _active.get(OWNERS.get(code, ""))
