"""Công việc riêng của CEO, ngoài email / Zalo / bảng việc:

- meetings:  lịch họp, hồ sơ chuẩn bị trước giờ họp, biên bản
- goal:      tìm dữ liệu cho từng điều cần chốt trong cuộc họp
- files:     tài liệu đính kèm cuộc họp
- journal:   sổ CEO: quyết định (kỳ vọng, ngày nhìn lại, kết quả), ghi chú, điều trợ lý phải nhớ
- customers: khách hàng và đối tác, hồ sơ gom từ mọi nguồn, chấm mức cần quan tâm
- cash:      dòng tiền theo ngày, thử giả định ("nếu giãn khoản này thì sao")
- insights:  dự báo cuối tháng, tải việc từng người, các rủi ro đang có

Tất cả tính bằng luật trên dữ liệu trong CSDL, không gọi LLM.
"""

from . import cash, customers, files, goal, insights, journal, meetings  # noqa: F401
