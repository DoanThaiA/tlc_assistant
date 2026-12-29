"""Chuyện thường ngày của công ty mẫu, để trang nào cũng đủ dữ liệu: tin nhóm Zalo, ca Hotline cũ, việc chờ người ngoài, cuộc họp và
tài liệu kèm theo. Không mở thêm chuyện lớn: mọi con số, ngày hẹn lấy từ story.py, ceo_life.py và external.py."""

from __future__ import annotations

import base64
import io
from typing import Any

from openpyxl import Workbook

from .. import clock, export, metrics
from ..ceo import files, meetings
from . import company as co
from .company import CEO, GROUP_ASSISTANT, GROUP_BLD, GROUP_KD, GROUP_KT, GROUP_SX
from .timeline import Timeline

ROOM = "Phòng họp tầng 3"


def zalo(t: Timeline) -> list[dict]:
    """Cùng khuôn với story.zalo. Tin quan trọng đánh dấu bằng "!" trước loại tin."""
    z: list[dict] = []

    def say(conv: str, *rows: tuple) -> None:
        for who, day, hm, text, *more in rows:
            category, tags = (more + ["khac", []][len(more):])[:2]
            z.append({"conv": conv, "who": who, "day": day, "hm": hm, "text": text, "category": category.lstrip("!"), "summary": text[:160],
                      "tags": tags, "important": category.startswith("!"), "key": None})

    say(GROUP_BLD,
        ("ceo", -19, "08:05", "Chào cả nhà. Tháng này mình tập trung ba việc: chốt đơn cuối năm của các NPP, giữ biên gộp và chuẩn bị đưa SunRoad ra thị trường.", "chi_dao", ["chi-dao"]),
        ("dung", -19, "08:12", "Dạ, ba vùng đã nhận chỉ tiêu tháng. Em gửi anh bảng chi tiết trong chiều nay."),
        ("thang", -19, "08:20", "Hai xưởng đủ người đủ máy để chạy theo kế hoạch tháng ạ.", "san_xuat"),
        ("ceo", -14, "17:20", "Về chiết khấu 38% của Hoàng Quang: mình giữ giá, không chạy theo. Ba vùng giữ khách bằng giao hàng nhanh và bảo hành.", "!chi_dao", ["hoang-quang", "chi-dao"]),
        ("dung", -14, "17:26", "Em nhận ạ. Em báo lại ba vùng ngay tối nay."),
        ("long", -14, "17:31", "Miền Trung sẽ khó hơn ạ, em xin thêm kệ trưng bày để giữ điểm bán.", "thi_truong", ["mien-trung", "hoang-quang"]),
        ("dung", -12, "11:05", "Em đã gửi Đại Phúc báo giá 4,86 tỷ. Họ so với 2 nhà cung cấp khác, dự kiến chốt trong 2 tuần.", "khach_hang", ["dai-phuc", "bao-gia"]),
        ("bich", -9, "10:15", f"Các bộ phận gửi em lịch nghỉ Tết dự kiến trước {t.dm(-6)} giúp em nhé.", "nhan_su", ["nghi-tet"]),
        ("bich", -6, "15:40", "Em đã chốt lịch nghỉ Tết của các bộ phận, bản tổng hợp gửi anh Khang rồi ạ.", "nhan_su", ["nghi-tet"]),
        ("son", -6, "09:40", "Nhôm Đông Sơn báo tăng 4% từ tháng sau. Em giữ được giá cũ cho 60 tấn nếu mình trả đúng hẹn kỳ này.", "san_xuat", ["dong-son", "vat-tu"]),
        ("ceo", -6, "17:00", "Đơn Sao Mai: nhận, điều kiện tạm ứng 30%. Tiền về mới vào sản xuất.", "chi_dao", ["sao-mai", "chi-dao"]),
        ("mai", -6, "17:04", "Dạ em báo khách ngay ạ.", "khach_hang", ["sao-mai"]),
        ("ceo", -5, "17:30", "Dừng khuyến mại đèn trang trí từ hôm nay, dồn ngân sách cho SunRoad. Linh làm lại kế hoạch giúp anh.", "chi_dao", ["den-trang-tri", "sunroad"]),
        ("linh", -5, "17:36", "Dạ em nhận, em trình lại kế hoạch trong tuần ạ."),
        ("huy", -4, "11:30", "QA nhận 4 ca SunEye 22W từ Hotline, em lấy 20 mẫu lô L2211 về mổ kiểm tra.", "chat_luong", ["suneye-22w", "lo-l2211"]),
        ("ceo", -4, "17:05", "Từ hôm nay, mọi khoản chi trên 200 triệu phải kèm hai phương án thì anh mới xem.", "chi_dao", ["chi-dao"]),
        ("lananh", -4, "17:12", "Dạ, em báo các bộ phận sửa lại mẫu đề nghị chi."),
        ("ceo", -3, "14:25", "Chúc mừng Mai và đội miền Nam. Giữ nhịp này nhé.", "khac", ["sao-mai"]),
        ("mai", -3, "14:28", "Em cảm ơn anh. Họ muốn bàn tiếp hợp đồng khung cả năm ạ.", "khach_hang", ["sao-mai"]),
        ("linh", -2, "10:20", f"Em gửi đề xuất 420 triệu cho gian hàng triển lãm. Ban tổ chức giữ chỗ đến {t.dm(5)} ạ.", "de_xuat", ["trien-lam"]),
        ("thang", -1, "08:58", "Anh Lâm tổ trưởng chuyền 2 xin nghỉ. Đây là người cứng nhất chuyền, em xin anh tìm cách giữ lại.", "nhan_su", ["nhan-su", "xuong-2"]),
        ("lananh", -1, "11:25", f"Em gửi kế hoạch dòng tiền rồi ạ: tới {t.dm(4)} còn khoảng 2,5 tỷ, dưới mức an toàn 3 tỷ.", "tai_chinh", ["dong-tien"]),
        ("dung", 0, "09:20", "Em chuẩn bị xong số liệu miền Trung cho họp giao ban ngày mai ạ.", "bao_cao_tuan", ["mien-trung", "giao-ban"]))

    say(GROUP_KD,
        ("dung", -18, "09:10", "Chỉ tiêu tháng của ba vùng anh đã gửi mail. Vùng nào thấy chưa hợp lý báo anh trong hôm nay.", "chi_dao"),
        ("ha", -18, "09:25", "Miền Bắc nhận chỉ tiêu ạ."),
        ("ha", -15, "10:05", "Khu công nghiệp Yên Phong xin báo giá đèn nhà xưởng, khoảng 980 triệu. Em gửi trong tuần.", "khach_hang", ["yen-phong", "du-an"]),
        ("long", -14, "10:30", "Bến du thuyền Đà Nẵng 760 triệu, khách đang so mình với Hoàng Quang.", "khach_hang", ["du-an", "hoang-quang"]),
        ("ha", -13, "16:00", "Em đã gửi báo giá Yên Phong, hẹn gọi lại sau một tuần.", "khach_hang", ["yen-phong"]),
        ("mai", -13, "11:20", "Bình An lấy gói đèn nhà xưởng Bình Dương 310 triệu, giao trong tuần sau.", "khach_hang", ["binh-an", "mien-nam"]),
        ("dung", -12, "11:10", "Đại Phúc nhận báo giá rồi. Cả nhà có ảnh công trình khu đô thị nào gửi anh làm hồ sơ nhé.", "khach_hang", ["dai-phuc"]),
        ("ha", -12, "13:40", "Em gửi anh 12 ảnh công trình phía Bắc ạ."),
        ("long", -8, "15:10", "Mất gói bến du thuyền Đà Nẵng rồi ạ, khách chọn Hoàng Quang vì chiết khấu cao hơn.", "!thi_truong", ["hoang-quang", "mien-trung"]),
        ("dung", -8, "15:18", "Long ghi lại lý do và mức giá của họ giúp anh, mình dùng cho các gói sau."),
        ("mai", -6, "10:30", "Gói nhà xưởng Bình Dương đã giao xong, khách ký nhận đủ.", "khach_hang", ["binh-an"]),
        ("long", -6, "17:15", "Quảng Thịnh nhận 40 thùng hàng thử của Hoàng Quang, tháng này chỉ nhập mình 460 triệu.", "thi_truong", ["quang-thinh", "hoang-quang"]),
        ("dung", -6, "17:22", "Hỗ trợ kệ trưng bày cho họ trước, giá giữ nguyên theo ý anh Khang nhé."),
        ("mai", -5, "14:00", "Cửu Long nhận đủ 12 kệ trưng bày, hôm nay lắp xong.", "khach_hang", ["cuu-long"]),
        ("ha", -5, "15:00", "An Khánh mở kho 600m2 ở Gia Lâm, họ xin nâng hạn mức nợ từ 1,5 lên 2 tỷ.", "khach_hang", ["an-khanh", "cong-no"]),
        ("mai", -4, "10:25", "Khu dân cư Phú Hoà hỏi thêm 80 đèn đường cho giai đoạn 2.", "khach_hang", ["phu-hoa", "du-an"]),
        ("ha", -4, "16:45", "Hải Đăng hỏi SunEye 22W nháy là do đâu, em cần câu trả lời cho khách.", "khieu_nai", ["hai-dang", "suneye-22w"]),
        ("han", -4, "16:52", "Em chuyển QA rồi chị ạ. Chị nhờ họ tạm ngừng bán lô L2211 giúp em.", "khieu_nai", ["suneye-22w", "lo-l2211"]),
        ("tung", -3, "10:10", "Cấu hình đèn năng lượng mặt trời cho Ban Mê em đang tính phần pin, xong em gửi anh Long.", "ky_thuat", ["ban-me"]),
        ("mai", -1, "09:40", f"Giám đốc Sao Mai xác nhận gặp anh Khang 14h ngày {t.dm(3)} tại trụ sở bên họ.", "lich_hop", ["sao-mai"]),
        ("ha", -1, "16:12", "Em gửi hồ sơ năng lực cho Đại Phúc trước 10h sáng mai ạ.", "khach_hang", ["dai-phuc"]),
        ("ha", -1, "16:30", "Yên Phong quá hẹn trả lời báo giá 980 triệu, em gọi lại lần nữa sáng mai.", "khach_hang", ["yen-phong"]),
        ("mai", 0, "09:00", f"NPP Gia Định xác nhận nhận hàng đợt 2 ngày {t.dm(3)}, tiền 1,15 tỷ chuyển ngày {t.dm(1)}.", "khach_hang", ["gia-dinh", "thu-tien"]))

    say(GROUP_SX,
        ("huong", -17, "08:05", "Kế hoạch tuần: xưởng 1 ưu tiên tuýp và downlight, xưởng 2 ưu tiên đèn pha 100W.", "san_xuat", ["ke-hoach"]),
        ("thang", -13, "09:30", f"Chuyền 1 bảo trì máy hàn theo lịch, xong trước {t.dm(-9)}.", "san_xuat", ["xuong-1"]),
        ("huy", -11, "14:20", "Lô đèn pha 100W đạt kiểm định, kho nhập được rồi ạ.", "chat_luong", ["den-pha"]),
        ("son", -10, "10:00", f"Quang Việt xác nhận 45.000 chip 5050, hẹn về ngày {t.dm(2)}.", "san_xuat", ["chip-led", "quang-viet"]),
        ("thang", -9, "15:45", "Bảo trì máy hàn chuyền 1 xong, chạy lại bình thường.", "san_xuat", ["xuong-1"]),
        ("nam", -8, "11:20", "Đơn Khách sạn Biển Ngọc thiếu 6 bộ phụ kiện treo trần là do kho đóng thiếu, em gửi bù ngay hôm nay.", "kho_van", ["bien-ngoc"]),
        ("nam", -6, "16:00", "Kiểm kê kho Bình Dương xong, lệch 4 bộ, em gửi biên bản cho chị Lan Anh.", "kho_van", ["kho"]),
        ("huong", -5, "08:30", "Hai thùng downlight lệch màu do trộn hai lô chip. Từ nay mỗi lệnh sản xuất chỉ dùng một bin màu ạ.", "san_xuat", ["downlight"]),
        ("huy", -4, "11:40", "Nhờ kho gửi lên QA 20 bộ SunEye 22W lô L2211 để mổ mẫu.", "chat_luong", ["suneye-22w", "lo-l2211"]),
        ("nam", -4, "11:48", "Kho gửi lên trước 14h."),
        ("son", -2, "09:20", "Tân Thịnh có sẵn 15.000 chip, đắt hơn khoảng 27 triệu, 3 ngày có hàng.", "san_xuat", ["chip-led", "tan-thinh"]),
        ("huy", -2, "10:02", "Cả nhà dừng xuất lô L2211 từ giờ. Nam khoá tồn kho giúp em.", "chat_luong", ["suneye-22w", "lo-l2211"]),
        ("son", -1, "11:05", "Minh Phát nhận bồi hoàn 60% chi phí lô L2211, em đang đòi họ xác nhận bằng văn bản.", "chat_luong", ["minh-phat", "suneye-22w"]),
        ("nam", -1, "14:50", "Hợp đồng thuê kho Bình Dương sắp tới kỳ gia hạn, em rà lại điều khoản rồi trình.", "kho_van", ["kho"]),
        ("huong", -1, "15:35", f"Mua bù chip và tăng ca 3 tối thì kịp {t.dm(11)}, tiền tăng ca khoảng 42 triệu.", "san_xuat", ["dai-phuc", "chip-led"]),
        ("bich", -1, "16:10", "Xưởng 2 thiếu 12 công nhân, em tuyển được 5, dự kiến đủ sau 3 tuần.", "nhan_su", ["xuong-2", "nhan-su"]),
        ("thang", 0, "08:30", "Nếu chốt chip hôm nay thì tối mai xưởng 2 tăng ca, em xin mượn 6 người của xưởng 1.", "san_xuat", ["xuong-2", "dai-phuc"]),
        ("huy", 0, "08:50", "Trong lúc chờ duyệt thu hồi, 950 bộ ở kho vẫn khoá, chưa xuất bộ nào.", "chat_luong", ["suneye-22w", "lo-l2211"]))

    say(GROUP_KT,
        ("phuong", -18, "09:00", "Em gửi bảng công nợ đầu tháng trong mail, ba vùng xem giúp em.", "cong_no", ["cong-no"]),
        ("phuong", -10, "09:15", "Em bắt đầu gửi thư nhắc nợ cho 6 NPP.", "cong_no", ["cong-no"]),
        ("phuong", -9, "16:20", "Họp với anh Tài bên Thành Công xong: họ xin trả làm 3 đợt, chưa ký văn bản. Mình không tăng thêm hạn mức.", "cong_no", ["cong-no", "npp-thanh-cong"]),
        ("phuong", -8, "15:20", "Đã gửi đủ thư nhắc nợ 6 NPP.", "cong_no", ["cong-no"]),
        ("lananh", -8, "17:00", "Hồ sơ thuế tháng đã nộp. Đối chiếu công nợ nhà cung cấp cũng xong, số khớp.", "tai_chinh", ["thue"]),
        ("dung", -7, "11:50", f"Biển Ngọc nghiệm thu rồi, họ thanh toán đợt 2 là 480 triệu ngày {t.dm(4)}.", "cong_no", ["bien-ngoc", "thu-tien"]),
        ("long", -7, "17:40", "Em gửi kế hoạch thu nợ tháng, trễ hai ngày, chị thông cảm giúp em.", "cong_no", ["mien-trung"]),
        ("phuong", -5, "09:50", "Sau Thành Công là Phú Khánh 640 triệu quá 21 ngày, Tây Đô 415 triệu quá 12 ngày.", "cong_no", ["cong-no"]),
        ("mai", -5, "10:05", "Tây Đô để em gọi anh Khải chiều nay.", "cong_no", ["tay-do"]),
        ("phuong", -3, "14:30", "Tiền tạm ứng của Sao Mai 630 triệu đã vào tài khoản.", "cong_no", ["sao-mai", "thu-tien"]),
        ("phuong", -2, "17:30", "Đơn 180 triệu của Thành Công em đang giữ lại, chờ anh Khang quyết.", "cong_no", ["npp-thanh-cong"]),
        ("lananh", -1, "11:40", "Em đề nghị giãn 700 triệu của Minh Phát thêm hai tuần vì đang tranh chấp lô tụ.", "tai_chinh", ["minh-phat", "dong-tien"]),
        ("phuong", 0, "09:05", "Sáng nay em nhắc các khách tới hạn. Ba vùng gọi thêm giúp em nhé.", "cong_no", ["thu-tien"]),
        ("ha", 0, "09:15", "Em gọi An Khánh và Kinh Bắc rồi, hai bên xác nhận chuyển đúng lịch.", "cong_no", ["an-khanh", "kinh-bac", "thu-tien"]))

    for conv, who, day, hm, question, _ in qa(t):
        say(conv, (who, day, hm, question))
    say(CEO, ("ceo", -1, "18:10", "Tình hình SunEye sao rồi?"))      # câu hỏi đã có sẵn trong story.qa
    return z


def qa(t: Timeline) -> list[tuple[str, str, int, str, str, str]]:
    """Câu hỏi trên Zalo và câu trả lời của trợ lý, cùng khuôn với story.qa."""
    return [
        (GROUP_ASSISTANT, "ha", -4, "14:05", "NPP An Khánh đang xin nâng hạn mức lên bao nhiêu?",
         "Dạ An Khánh xin nâng từ 1,5 tỷ lên 2 tỷ vì mở kho mới ở Gia Lâm. 12 tháng qua họ chưa trễ hẹn lần nào.\n\nNguồn: email Lê Thị Thu Hà."),
        (CEO, "ceo", -3, "17:50", "Tiền Sao Mai về chưa?", "Dạ về rồi ạ. 630 triệu tạm ứng (30% của 2,1 tỷ) đã vào tài khoản hôm nay.\n\nNguồn: email Huỳnh Ngọc Mai, nhóm Kế Toán - Công Nợ."),
        (GROUP_ASSISTANT, "huong", -2, "10:40", "Chip Quang Việt trễ tới hôm nào?",
         f"Dạ Quang Việt báo lô 45.000 chip 5050 về ngày {t.dm(8)}, trễ 6 ngày do kẹt thông quan. Anh Sơn đang hỏi mua bù 15.000 con của Tân Thịnh.\n\nNguồn: email Cao Văn Sơn."),
        (CEO, "ceo", -2, "19:05", "Đại Phúc xin giảm bao nhiêu?",
         "Dạ khách xin giảm thêm 3%, khoảng 146 triệu, biên gộp còn khoảng 19,1%.\nAnh Dũng đề xuất giảm 2% và tặng bảo trì năm đầu (khoảng 35 triệu), biên gộp giữ quanh 19,2%."
         "\n\nNguồn: email Trần Quốc Dũng."),
        (GROUP_ASSISTANT, "phuong", -1, "14:20", "Hai ngày tới khách nào hẹn trả tiền?",
         f"Dạ theo lịch thu, ngày {t.dm(1)} có NPP Gia Định 1,15 tỷ và NPP Cửu Long 550 triệu; ngày {t.dm(2)} có NPP An Khánh 800 triệu và NPP Thành Công 400 triệu (chưa chắc)."
         "\n\nNguồn: email Đỗ Minh Phương."),
    ]


def past_reports() -> list[tuple[str, int, str, str]]:
    return [
        ("diem_tin_sang", -5, "07:45", "ĐIỂM TIN SÁNG\n- Nhôm Đông Sơn tăng giá 4% từ tháng sau, giữ được giá cũ cho 60 tấn.\n- NPP Quảng Thịnh giảm nhập còn 460 triệu, đang lấy thử hàng Hoàng Quang.\n"
         "- Hotline: ca SunEye 22W nháy đầu tiên, từ NPP Hải Đăng."),
        ("diem_tin_sang", -4, "07:45", "ĐIỂM TIN SÁNG\n- Nợ quá hạn 2,94 tỷ, riêng NPP Thành Công 1,27 tỷ đã 63 ngày.\n- NPP An Khánh mở kho mới, xin nâng hạn mức lên 2 tỷ.\n"
         "- Hotline: thêm một ca SunEye 22W nháy ở Đà Nẵng."),
        ("tong_hop_ngay", -4, "17:30", "TỔNG HỢP CUỐI NGÀY\n- Hotline đã nhận 4 ca SunEye 22W lô L2211, 32 bộ, QA lấy 20 mẫu kiểm tra.\n- SunRoad chạy thử 30 ngày ổn, chờ hợp quy 3 tuần."),
        ("diem_tin_sang", -3, "07:45", "ĐIỂM TIN SÁNG\n- SunEye 22W: 4 NPP báo lỗi, đều thuộc lô L2211.\n- Khu dân cư Phú Hoà hỏi thêm 80 đèn đường.\n- NPP Đồng Khởi trễ 230 triệu do đổi kế toán."),
        ("tong_hop_ngay", -3, "17:30", "TỔNG HỢP CUỐI NGÀY\n- Miền Nam ký chuỗi Sao Mai 2,1 tỷ, tạm ứng 630 triệu đã về.\n- Đại Phúc xin giảm thêm 3%, chờ anh quyết."),
        ("tong_hop_ngay", -2, "17:30", "TỔNG HỢP CUỐI NGÀY\n- Chip Quang Việt trễ 6 ngày, đề xuất mua bù 15.000 con của Tân Thịnh.\n- Marketing xin 420 triệu làm gian hàng triển lãm.\n"
         "- Long xin gia hạn 10 ngày cho NPP Thành Công."),
    ]


# Cùng khuôn với story.HOTLINE. Đều là ca đã xong, trừ ca cuối đang xử lý.
HOTLINE = [
    ("Lý Gia Hân", "Đèn pha 100W", "Khách ở Hải Dương báo một đèn không sáng sau khi lắp", -12, "10:20", 3, "Dây nguồn lỏng đầu nối", "Sản xuất", True),
    ("Lê Thị Thu Hà", "Tuýp LED 18W", "Trường học ở Bắc Ninh nhận 2 tuýp vỡ chụp", -10, "14:05", 2, "Thùng móp khi vận chuyển", "Kho vận", True),
    ("Lý Gia Hân", "Bulb 12W", "Khách lẻ báo bóng cháy sau 2 tuần, còn bảo hành", -9, "09:30", 5, "Điện áp nhà khách tăng cao", "Kỹ thuật", True),
    ("Huỳnh Ngọc Mai", "Panel 600x600 40W", "NPP Cửu Long báo 3 panel xước viền", -5, "15:40", 4, "Kẹp giữ trong thùng bị lỏng", "Sản xuất", True),
    ("Phạm Văn Long", "Đèn trang trí", "NPP Hương Giang báo một bộ thiếu ốc treo", -3, "11:15", 1, "Đóng gói thiếu", "Kho vận", True),
    ("Lý Gia Hân", "Đèn cảm biến 9W", "Khách ở Thủ Đức báo đèn tự tắt sau 10 giây", -1, "15:10", 1, None, "Kỹ thuật", False),
]


def tasks(t: Timeline) -> list[dict]:
    """Việc đang chờ người ngoài trả lời, lịch nhắc riêng của CEO; cùng khuôn với story.tasks."""
    wait = lambda title, who, due, made, conv, detail: {  # noqa: E731
        "type": "cho_phan_hoi", "title": title, "assignee": co.name(who), "due": (due, "17:00"), "created": made, "conv": conv, "detail": detail}
    remind = lambda title, due, made, detail, **kw: {  # noqa: E731
        "type": "nhac_hen", "title": title, "due": due, "created": made, "detail": detail, **kw}
    return [
        remind("Đọc lại bài phát biểu khai mạc triển lãm", (0, "17:00"), (-1, "18:20"), "Linh gửi bản thảo, cần góp ý trước khi in."),
        remind("Gọi lại cho anh Đạt (NPP An Khánh) về đề nghị nâng hạn mức công nợ", (1, "11:00"), (0, "08:40"),
               "Anh Đạt xin nâng từ 1,5 tỷ lên 2 tỷ, mười hai tháng qua trả đúng hẹn."),
        remind("Gọi giám đốc chuỗi Sao Mai trước buổi gặp", (2, "16:00"), (-1, "18:22"), "Hỏi trước ý kiến về giá trong hợp đồng khung."),
        remind("Khám sức khoẻ định kỳ", (4, "07:30"), (-3, "20:05"), "Nhịn ăn sáng, mang theo kết quả lần trước."),
        remind("Gọi cảm ơn chuỗi Sao Mai đã ký hợp đồng", (-2, "11:00"), (-3, "17:10"), None,
               events=[(-2, "11:20", "done", "Đã gọi")]),
        {"type": "sep_can_lam", "assignee": CEO, "title": "Duyệt cho xưởng 2 tăng ca 3 tối", "assigner": co.name("thang"), "due": (-1, "17:00"),
         "created": (-2, "15:00"), "events": [(-1, "10:15", "done", "Đồng ý, Thắng lập danh sách")]},
        {"type": "tro_ly_lam", "title": "Tổng hợp công nợ quá hạn của các nhà phân phối gửi anh", "assigner": CEO, "due": (1, "16:00"), "created": (-1, "18:25")},
        wait("Quang Việt báo ngày thông quan lô chip 5050", "son", 2, (-2, "09:30"), GROUP_SX, f"Họ hẹn hàng về {t.dm(8)}, cần ngày chắc chắn."),
        wait("Khu công nghiệp Yên Phong trả lời báo giá 980 triệu", "ha", -2, (-13, "16:05"), GROUP_KD, "Đã gửi báo giá, chưa có phản hồi."),
        wait("Sao Mai gửi ý kiến về hợp đồng khung cả năm", "mai", 3, (-1, "09:45"), GROUP_KD, "Cần trước buổi gặp giám đốc Sao Mai."),
        wait("Ngân hàng gửi danh mục hồ sơ gia hạn hạn mức", "lananh", 1, (-1, "11:45"), GROUP_KT, f"Hạn mức 15 tỷ hết hạn {t.dm(9)}."),
    ]


def pending_emails(t: Timeline) -> list[dict]:
    return [
        {"sender": "dat@ankhanh.example", "name": "Anh Đạt (NPP An Khánh)", "day": 0, "hm": "08:05", "subject": "Đề nghị nâng hạn mức công nợ lên 2 tỷ",
         "body": "Kính gửi anh Khang, chị Hà,\n\nTừ tháng sau kho mới ở Gia Lâm hoạt động, chúng tôi dự kiến nhập thêm 15-20%. Kính đề nghị quý công ty nâng hạn mức công nợ từ 1,5 tỷ lên "
                 "2 tỷ. Mười hai tháng qua chúng tôi thanh toán đúng hẹn.\n\nTrân trọng,\nĐạt - Giám đốc NPP An Khánh"},
        {"sender": "bantochuc@trienlamchieusang.example", "name": "Ban tổ chức Triển lãm Chiếu sáng", "day": 0, "hm": "08:45", "subject": "Nhắc xác nhận gian hàng 72m2",
         "body": f"Kính gửi quý công ty,\n\nGian hàng 72m2 đang được giữ chỗ tới hết ngày {t.dm(5)}. Sau hạn này ban tổ chức sẽ chuyển cho đơn vị khác. Đề nghị quý công ty xác nhận và đặt cọc.\n\n"
                 "Ban tổ chức Triển lãm Chiếu sáng"},
        {"sender": "quangcao@phanmemkho.example", "name": "Phần mềm kho 5 sao", "day": 0, "hm": "07:30", "subject": "Khuyến mãi 50% phần mềm quản lý kho",
         "body": "Ưu đãi lớn nhất năm, giảm 50% khi đăng ký trong tuần. Bấm vào liên kết để dùng thử miễn phí."},
    ]


# --- Cuộc họp và tài liệu --------------------------------------------------------------------------------------------------
def _sheet(name: str, **sheets: list[tuple]) -> dict:
    book = Workbook()
    book.remove(book.active)
    for title, rows in sheets.items():
        ws = book.create_sheet(title.replace("_", " "))
        for r in rows:
            ws.append(r)
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(48, 3 + max(len(str(c.value or "")) for c in col))
    out = io.BytesIO()
    book.save(out)
    return {"name": name, "data": base64.b64encode(out.getvalue()).decode()}


def _word(name: str, title: str, text: str) -> dict:
    return {"name": name, "data": base64.b64encode(export.render("docx", title, text)[2]).decode()}


def documents(t: Timeline) -> dict[str, dict]:
    """Tên cuộc họp sắp tới -> tài liệu đính kèm. (File đối chiếu công nợ Thành Công nằm ở ceo_life.debt_sheet.)"""
    sales = next(m for m in metrics.summary()["metrics"] if m["code"] == "doanh_thu")["by_dim"]
    growth = {"Miền Bắc": 10, "Miền Trung": 5, "Miền Nam": 12}
    year = [(d["dim"], round(d["value"] / metrics.PERIOD * 365, -8), f"{growth[d['dim']]}%", round(d["value"] / metrics.PERIOD * 365 * (1 + growth[d["dim"]] / 100), -8)) for d in sales]
    return {
        "Chốt phương án chip cho đơn Đại Phúc": _sheet("So-sanh-phuong-an-chip.xlsx", Phương_án=[
            ("Phương án", "Chip về", "Xong 450 đèn đợt 1", "Chi phí thêm (đồng)", "Ghi chú"),
            ("Chờ chip Quang Việt", t.dm(8), t.dm(16), 0, "Trễ 5 ngày làm việc so với ngày đã hứa khách"),
            ("Mua bù chip Tân Thịnh", t.dm(3), t.dm(11), 69_000_000, "Chênh giá chip 27 triệu, tăng ca 3 tối 42 triệu. Tân Thịnh giữ hàng tới 15h")]),
        "Phương án thu hồi SunEye 22W": _word("Phuong-an-thu-hoi-SunEye-L2211.docx", "Phương án thu hồi SunEye 22W lô L2211", f"""
Người lập: Ngô Quang Huy, phòng QA

### Phạm vi thu hồi
| Nơi giữ hàng | Số bộ |
|---|---:|
| NPP Thành Công | 310 |
| NPP Hải Đăng | 260 |
| NPP Tây Đô | 240 |
| NPP Phú Khánh | 210 |
| Các NPP khác | 180 |
| Tổng thu hồi từ nhà phân phối | 1.200 |

Kho công ty còn 950 bộ, đã khoá.

### Chi phí
- Thu hồi và đổi driver: 186 triệu, Minh Phát bồi hoàn 60% (khoảng 112 triệu), công ty chịu khoảng 75 triệu.
- Không thu hồi: chi phí bảo hành ước tính 310 triệu.

### Việc cần làm nếu duyệt
1. CSKH báo các NPP ngừng bán ngay trong ngày.
2. Kho nhận hàng về trong 7 ngày, trước {t.dm(7)}.
3. Mua hàng lấy văn bản bồi hoàn của Minh Phát trước {t.dm(2)}."""),
        "Họp giao ban": _sheet("Doanh-so-ba-mien-4-tuan.xlsx", Doanh_số=[("Vùng", "4 tuần này (đồng)", "4 tuần trước (đồng)", "Thay đổi (%)")]
                               + [(d["dim"], d["value"], d["previous"], d["change_pct"]) for d in sales],
                               Đề_xuất_miền_Trung=[("Việc", "Chi phí (đồng)", "Ghi chú"), ("Mở 2 NPP cấp 2 ở Quảng Nam, Bình Định", "", "Giảm phụ thuộc NPP Thành Công"),
                                                   ("Thưởng 2% cho đơn trên 100 triệu trong 30 ngày", 90_000_000, "Giữ khách trước chiết khấu 38% của Hoàng Quang")]),
        "Gặp ngân hàng về gia hạn hạn mức 15 tỷ": _word("Tom-tat-ho-so-gia-han-han-muc.docx", "Tóm tắt hồ sơ gia hạn hạn mức tín dụng", f"""
- Hạn mức hiện tại: 15 tỷ, hết hạn ngày {t.dm(9)}.
- Đề nghị: giữ nguyên hạn mức 15 tỷ, xin giảm lãi suất.
- Tiền mặt và tiền gửi hiện có: 6,4 tỷ.
- Hồ sơ cần chữ ký Tổng Giám đốc trước ngày {t.dm(4)}.

### Giấy tờ mang theo
1. Báo cáo tài chính năm gần nhất và số liệu tới hết tháng trước.
2. Kế hoạch dòng tiền bốn tuần.
3. Danh sách công nợ phải thu, trong đó quá hạn 2,94 tỷ.
4. Hợp đồng Sao Mai 2,1 tỷ làm chứng minh đầu ra."""),
        "Duyệt mẫu đèn đường SunRoad": _word("Ket-qua-thu-SunRoad-100W.docx", "Kết quả chạy thử đèn đường SunRoad 100W", """
- Chạy thử 30 ngày, hoạt động ổn định, điều khiển từ xa qua LoRa.
- Tiết kiệm 34% điện so với đèn thường.
- Chứng nhận hợp quy dự kiến có sau 3 tuần.
- Đại Phúc muốn dùng thử 50 bộ ở giai đoạn 2.

### Cần chốt
1. Chọn mẫu đem đi triển lãm: gian hàng 72m2, ngân sách đề xuất 420 triệu.
2. Có trưng bày khi chưa có hợp quy hay không."""),
        "Gặp giám đốc chuỗi Sao Mai": _sheet("Du-kien-hop-dong-khung-Sao-Mai.xlsx",
                                             Sản_lượng=[("Quý", "Giá trị dự kiến (đồng)"), ("Quý 1", 1_800_000_000), ("Quý 2", 2_000_000_000), ("Quý 3", 2_200_000_000),
                                                        ("Quý 4", 2_400_000_000), ("Tổng hợp đồng khung cả năm", 8_400_000_000)],
                                             Điều_khoản=[("Mục", "Đề xuất của mình"), ("Giá", "Giữ giá 6 tháng, sau đó xem lại nếu nhôm tăng quá 5%"),
                                                         ("Lịch thanh toán", "Tạm ứng 30% mỗi đơn, phần còn lại trong 30 ngày"), ("Bảo hành", "24 tháng, đổi mới trong 7 ngày")]),
        "Rà kế hoạch kinh doanh năm tới": _sheet("Muc-tieu-doanh-thu-nam-toi.xlsx", Mục_tiêu=[
            ("Vùng", "Mức hiện tại quy cả năm (đồng)", "Tăng", "Mục tiêu năm tới (đồng)"), *year, ("Toàn công ty", sum(r[1] for r in year), "", sum(r[3] for r in year))]),
    }


def fill_meetings(t: Timeline) -> None:
    """Thêm cuộc họp trước và sau hai tuần, đính tài liệu vào các cuộc sắp tới."""
    who: Any = lambda *keys: [co.PEOPLE[k][0] for k in keys]  # noqa: E731
    ahead = [
        (4, "10:00", 30, "Ký hồ sơ gia hạn hạn mức tín dụng", ROOM, who("lananh"), "Ký hồ sơ hạn mức 15 tỷ. Xem lại số dư cuối tuần."),
        (5, "09:00", 45, "Xét hạn mức công nợ NPP An Khánh", ROOM, who("ha", "phuong"), "Nâng hạn mức NPP An Khánh lên 2 tỷ hay giữ 1,5 tỷ."),
        (7, "14:00", 60, "Rà tiến độ thu hồi SunEye 22W", ROOM, who("huy", "nam", "han"), "Số bộ đã thu về từ từng NPP. Văn bản bồi hoàn của Minh Phát."),
        (8, "15:00", 60, "Xem kế hoạch gian hàng triển lãm", "Phòng Marketing", who("linh", "tung"), "Hai phương án chi phí gian hàng. Mẫu SunRoad trưng bày."),
        (10, "09:00", 60, "Họp với xưởng về tiến độ đơn Đại Phúc", "Phòng họp xưởng 2", who("thang", "huong", "son"), f"Kịp giao đợt 1 ngày {t.dm(11)} hay không."),
    ]
    with clock.at(t.at(-1, "17:30")):
        for day, hm, minutes, title, place, people, goal in ahead:
            meetings.save({"title": title, "start_at": t.due(day, hm).isoformat(), "minutes": minutes, "place": place, "attendees": people, "goal": goal}, CEO)
    past = [
        (-19, "09:00", 90, "Họp đầu tháng", who("dung", "thang", "lananh", "son", "huy"),
         "- Ba việc của tháng: chốt đơn cuối năm, giữ biên gộp, chuẩn bị SunRoad.\n- Sơn lấy báo giá chip của ba nhà cung cấp.\n- Lan Anh đối chiếu công nợ nhà cung cấp trong hai tuần."),
        (-14, "15:30", 75, "Bàn cách ứng phó chiết khấu của Hoàng Quang", who("dung", "ha", "long", "mai"),
         "- Giảm theo thì biên gộp miền Trung xuống dưới 15%.\n- Thống nhất giữ giá, cạnh tranh bằng giao hàng nhanh và bảo hành.\n- Long lập danh sách đại lý giảm nhập."),
        (-13, "14:00", 60, "Duyệt báo giá trước khi gửi Đại Phúc", who("dung", "huong"),
         "- Tổng 4,86 tỷ, biên gộp dự kiến 21,5%.\n- Giao làm 2 đợt.\n- Không tự hứa giảm giá khi chưa báo lại."),
        (-6, "15:30", 45, "Chốt điều kiện đơn Sao Mai", who("mai", "lananh"),
         "- Nhận đơn 2,1 tỷ, giao rải trong 6 tuần.\n- Điều kiện: tạm ứng 30% trước khi vào sản xuất.\n- Mai báo khách ngay trong ngày."),
        (-4, "15:30", 45, "Rà quy trình duyệt chi", who("lananh", "bich"),
         "- Khoản chi trên 200 triệu phải kèm hai phương án.\n- Lan Anh sửa mẫu đề nghị chi, áp dụng từ hôm nay."),
    ]
    for day, hm, minutes, title, people, note in past:
        with clock.at(t.due(day, hm)):
            m = meetings.save({"title": title, "start_at": t.due(day, hm).isoformat(), "minutes": minutes, "place": ROOM, "attendees": people}, CEO)
            meetings.finish(m["id"], note)
    upcoming = {m["title"]: m["id"] for m in reversed(meetings.listing(t.today.isoformat(), t.work_day(12).isoformat()))}
    with clock.at(t.at(-1, "17:40")):
        for title, doc in documents(t).items():
            files.add(upcoming[title], doc, CEO)
