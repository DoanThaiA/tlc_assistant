"""Số liệu lấy từ phần mềm khác (CRM, kế toán): đồng bộ một chiều vào CSDL, rồi đối chiếu với số ghi trong email báo cáo.

connectors.py  giao diện một nguồn và danh sách nguồn đang nối (bản demo: CRM, kế toán mô phỏng trong demo/external.py)
sync.py        lấy bản ghi mới / đã đổi, ghi vào bảng, tính lại số liệu theo ngày
reports.py     đọc số ghi trong email báo cáo của nhân viên bằng luật cố định
checks.py      so số trong báo cáo với phần mềm; số chưa có phần mềm nào giữ (xưởng) thì chờ CEO duyệt
"""

from .connectors import Batch, Connector, connected, owner, set_connectors  # noqa: F401
