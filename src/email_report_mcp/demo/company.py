"""Công ty mẫu (hư cấu) dùng cho demo: con người, nhóm Zalo. Không lấy từ dữ liệu thật."""

from __future__ import annotations

COMPANY = "Công ty CP Chiếu sáng Ánh Dương"
DOMAIN = "anhduong.example"   # .example: tên miền dành riêng, không gửi được thư thật
CEO = "Nguyễn Minh Khang"

# khoá -> (họ tên, phòng ban, chức danh)
PEOPLE: dict[str, tuple[str, str, str]] = {
    "dung": ("Trần Quốc Dũng", "Kinh doanh", "Giám đốc kinh doanh"),
    "ha": ("Lê Thị Thu Hà", "Kinh doanh", "Trưởng kinh doanh miền Bắc"),
    "long": ("Phạm Văn Long", "Kinh doanh", "Trưởng kinh doanh miền Trung"),
    "mai": ("Huỳnh Ngọc Mai", "Kinh doanh", "Trưởng kinh doanh miền Nam"),
    "thang": ("Vũ Đức Thắng", "Sản xuất", "Quản đốc nhà máy"),
    "huong": ("Đặng Thị Hương", "Sản xuất", "Kế hoạch sản xuất"),
    "huy": ("Ngô Quang Huy", "Chất lượng", "Trưởng phòng QA"),
    "tung": ("Bùi Thanh Tùng", "Kỹ thuật", "Trưởng nhóm R&D"),
    "lananh": ("Nguyễn Thị Lan Anh", "Tài chính kế toán", "Kế toán trưởng"),
    "phuong": ("Đỗ Minh Phương", "Tài chính kế toán", "Kế toán công nợ"),
    "nam": ("Hoàng Văn Nam", "Kho vận", "Trưởng kho vận"),
    "linh": ("Trịnh Thuỳ Linh", "Marketing", "Trưởng phòng Marketing"),
    "bich": ("Phan Thị Ngọc Bích", "Hành chính nhân sự", "Trưởng phòng nhân sự"),
    "son": ("Cao Văn Sơn", "Mua hàng", "Trưởng phòng mua hàng"),
    "han": ("Lý Gia Hân", "Chăm sóc khách hàng", "Trưởng nhóm CSKH"),
}

REGIONS = {"ha": "Miền Bắc", "long": "Miền Trung", "mai": "Miền Nam"}
WORKSHOPS = ("Xưởng 1 - Đèn dân dụng", "Xưởng 2 - Đèn công nghiệp")

GROUP_BLD = "Ban Lãnh Đạo"
GROUP_KD = "Kinh Doanh Toàn Quốc"
GROUP_SX = "Sản Xuất - Nhà Máy"
GROUP_HOTLINE = "Hotline - Xử lý phản hồi tức thời"
GROUP_KT = "Kế Toán - Công Nợ"
GROUP_ASSISTANT = "Trợ lý CEO"
ASSISTANT_NAME = "Trợ lý AI"

CONVERSATIONS = [
    {"name": CEO, "kind": "direct", "reply": True, "allowed_askers": [CEO],
     "note": "Nhắn riêng giữa CEO và trợ lý. CEO hỏi gì trả lời nấy, nhận báo cáo định kỳ và nhắc việc."},
    {"name": GROUP_ASSISTANT, "kind": "group", "reply": True,
     "note": "Nhóm hỏi đáp với trợ lý, gồm CEO và các trưởng bộ phận."},
    {"name": GROUP_BLD, "kind": "group", "note": "CEO + trưởng các bộ phận: chỉ đạo, xin ý kiến, việc quan trọng."},
    {"name": GROUP_KD, "kind": "group", "note": "Kinh doanh 3 miền: đơn hàng, khách hàng, đối thủ."},
    {"name": GROUP_SX, "kind": "group", "note": "Nhà máy, kế hoạch, QA, kho, mua hàng: tiến độ và vật tư."},
    {"name": GROUP_HOTLINE, "kind": "group", "note": "CSKH và QA: phản ánh lỗi sản phẩm từ khách / NPP."},
    {"name": GROUP_KT, "kind": "group", "note": "Kế toán và kinh doanh: thu tiền, công nợ, thanh toán."},
]


def email(key: str) -> str:
    from ..db import norm

    words = norm(PEOPLE[key][0]).split()
    return f"{words[-1]}.{''.join(w[0] for w in words[:-1])}@{DOMAIN}"


def name(key: str) -> str:
    return CEO if key == "ceo" else PEOPLE[key][0]
