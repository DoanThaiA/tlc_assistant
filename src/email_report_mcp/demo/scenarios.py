"""Kịch bản trình bày demo và tin nhắn mẫu cho Zalo mô phỏng. Nội dung ăn khớp với story.py."""

from __future__ import annotations

from . import company as co

DUNG, HA, LONG, MAI, HAN, HUY = (co.PEOPLE[k][0] for k in ("dung", "ha", "long", "mai", "han", "huy"))

SAMPLES: dict[str, list[tuple[str, str]]] = {
    co.CEO: [(co.CEO, "Hôm nay có gì cần chú ý?"), (co.CEO, "Tình hình Đại Phúc thế nào rồi?"),
             (co.CEO, "Nhắc Hà gửi kế hoạch tháng 1 trước 10h sáng mai")],
    "Trợ lý CEO": [(co.CEO, "Công nợ quá hạn đang thế nào?"), (HA, "SunEye 22W có hướng xử lý chưa?"),
                   (LONG, "Giao Hà làm báo giá mới")],
    "Kinh Doanh Toàn Quốc": [
        (DUNG, "Long gửi kế hoạch chăm sóc đại lý Đà Nẵng trước 17h ngày mai nhé, Mai chuẩn bị báo giá chuỗi Sao Mai trước thứ 5"),
        (LONG, "Em đã gửi kế hoạch chăm sóc đại lý Đà Nẵng cho anh Dũng rồi ạ")],
    "Hotline - Xử lý phản hồi tức thời": [
        (HAN, "Khách ở Đà Nẵng báo đèn pha 100W bị vào nước sau 2 tuần lắp, xin đổi 6 bộ"),
        (HUY, "QA đã nhận, mai cử người xuống kiểm tra và đổi hàng cho khách")],
    "Ban Lãnh Đạo": [(co.CEO, "Huy gửi phương án thu hồi SunEye bản cuối trước 9h sáng mai nhé")],
}


def _ask(label: str, text: str) -> dict:
    return {"kind": "ask", "label": label, "text": text}


def _zalo(label: str, conversation: str, sample: int = 0) -> dict:
    sender, text = SAMPLES[conversation][sample]
    return {"kind": "zalo", "label": label, "conversation": conversation, "sender": sender, "text": text}


SCENARIOS: list[dict] = [
    {"title": "Mở đầu ngày: một phút nắm hết tình hình",
     "point": "Bàn điều hành gom email, Zalo, số liệu và bảng việc, nói thẳng điều gấp nhất trước.",
     "steps": [{"kind": "page", "label": "Mở Bàn điều hành", "page": "home"},
               _ask("Hỏi: hôm nay có gì cần chú ý", "Hôm nay có gì cần chú ý?")]},
    {"title": "Đi từ con số tới nguyên nhân",
     "point": "Một câu hỏi, trợ lý vẽ biểu đồ rồi ghép với email và tin nhóm để giải thích. Bấm vào nguồn là mở được bản gốc.",
     "steps": [_ask("Vì sao miền Trung giảm", "Vì sao doanh số miền Trung giảm?"),
               _ask("SunEye 22W lỗi ra sao", "SunEye 22W lỗi ra sao?"),
               _ask("Công nợ quá hạn", "Công nợ quá hạn đang nằm ở ai?")]},
    {"title": "Vào phòng họp là đã nắm đủ",
     "point": "Hồ sơ một phút trước cuộc gặp: khách nợ bao nhiêu, đã hứa gì, ai đang trễ việc. Họp xong, biên bản tách thành việc.",
     "steps": [_ask("Lịch hôm nay", "Lịch hôm nay của tôi có gì?"),
               _ask("Chuẩn bị gặp Thành Công", "Chuẩn bị cuộc họp với NPP Thành Công"),
               _ask("Dán biên bản họp", "Biên bản họp chip: Sơn đặt 15.000 chip Tân Thịnh trước 15h chiều mai, Hương sắp lại lịch xưởng 2 trước thứ 5")]},
    {"title": "Nhìn trước bốn tuần, thử trước khi quyết",
     "point": "Số dư từng ngày, khoản nào chưa chắc, và thử ngay một giả định trước khi chọn.",
     "steps": [_ask("Dòng tiền bốn tuần", "Dòng tiền 4 tuần tới thế nào?"),
               _ask("Thử giãn khoản Minh Phát", "Nếu giãn khoản Minh Phát 2 tuần thì sao?"),
               _ask("Tháng này có đạt không", "Tháng này có đạt mục tiêu doanh thu không?")]},
    {"title": "Số trong báo cáo có đúng không",
     "point": "Doanh thu, đơn hàng, công nợ lấy từ CRM và kế toán (bản mô phỏng). Báo cáo ghi khác thì trợ lý chỉ ra chỗ lệch và chứng từ gây lệch.",
     "steps": [_ask("Báo cáo có lệch không", "Số liệu trong báo cáo có lệch với CRM, kế toán không?"),
               {"kind": "page", "label": "Giả lập phát sinh, đồng bộ", "page": "sources"}, _ask("Đơn mới hôm nay", "Hôm nay có đơn hàng mới nào?"),
               _ask("Cơ hội sắp chốt", "Cơ hội bán hàng nào sắp chốt?")]},
    {"title": "Biết trước chỗ sắp vỡ",
     "point": "Trợ lý chấm mức rủi ro bằng số liệu, chỉ ra khách cần gọi và người đang quá tải.",
     "steps": [_ask("Rủi ro lớn nhất", "Rủi ro lớn nhất hiện nay là gì?"), _ask("Nếu ngừng bán cho Thành Công", "Nếu ngừng bán cho Thành Công thì ảnh hưởng thế nào?"),
               _ask("Khách lâu chưa liên hệ", "Khách nào lâu rồi chưa liên hệ?"), _ask("Ai đang quá tải", "Ai đang quá tải việc?")]},
    {"title": "Quyết xong là có người nhớ hộ",
     "point": "Mỗi quyết định có lý do, kỳ vọng và ngày nhìn lại. Duyệt việc qua trợ lý thì tự ghi vào sổ.",
     "steps": [_ask("Tuần trước đã quyết gì", "Tuần trước tôi đã quyết định những gì?"), _ask("Quyết định cần nhìn lại", "Quyết định nào tới lúc nhìn lại?"),
               _ask("Ghi một quyết định", "Ghi quyết định: chỉ giao hàng cho NPP Thành Công khi trả tiền trước, vì nợ đã vượt hạn mức")]},
    {"title": "Ra lệnh bằng lời, duyệt rồi mới làm",
     "point": "Trợ lý soạn sẵn việc và tin nhắn; chỉ thực hiện khi người dùng bấm duyệt, và sửa được trước khi gửi.",
     "steps": [_ask("Việc đang chờ quyết", "Việc nào đang chờ tôi quyết định?"),
               _ask("Giao việc cho Long", "Giao Long gửi bảng công nợ miền Trung trước 17h ngày mai, nhắc trong nhóm Kinh doanh"),
               _ask("Nhắn nhóm Kinh doanh", "Nhắn nhóm Kinh doanh: gửi kế hoạch tuần trước 10h sáng mai")]},
    {"title": "Tin nhắn nhóm tự thành việc",
     "point": "Dũng giao việc trong nhóm như thường ngày. Trợ lý tự ghi việc, người làm, hạn; Long báo xong thì việc tự đóng.",
     "steps": [_zalo("Dũng giao hai việc trong nhóm", "Kinh Doanh Toàn Quốc"),
               _zalo("Long báo đã làm xong", "Kinh Doanh Toàn Quốc", 1),
               {"kind": "page", "label": "Xem bảng việc", "page": "tasks"}]},
    {"title": "CEO hỏi ngay trên Zalo",
     "point": "Trên đường vẫn hỏi được. Trợ lý chỉ trả lời ở hội thoại được phép; người khác ra lệnh thay CEO sẽ bị từ chối.",
     "steps": [_zalo("CEO nhắn riêng cho trợ lý", co.CEO), _zalo("Long thử ra lệnh thay CEO", "Trợ lý CEO", 2)]},
    {"title": "Khách báo lỗi, không ca nào bị quên",
     "point": "Lỗi sản phẩm trong nhóm Hotline được ghi thành ca, theo dõi tới khi có người phản hồi.",
     "steps": [_zalo("CSKH báo lỗi mới", "Hotline - Xử lý phản hồi tức thời"),
               _zalo("QA nhận xử lý", "Hotline - Xử lý phản hồi tức thời", 1),
               _ask("Hỏi các ca Hotline", "Ca Hotline nào chưa ai phản hồi?")]},
    {"title": "Báo cáo tự chạy, tự gửi",
     "point": "Điểm tin sáng, việc chờ quyết, tổng hợp cuối ngày tới giờ tự soạn và gửi CEO qua Zalo.",
     "steps": [{"kind": "schedule", "label": "Chạy ngay Điểm tin buổi sáng", "preset": "diem_tin_sang", "conversation": co.CEO},
               _ask("Đặt thêm lịch bằng lời", "Mỗi sáng 7h gửi anh điểm tin công nợ")]},
    {"title": "Lọc hộp thư và soạn trả lời",
     "point": "Email rác bị loại, email quan trọng được tóm tắt; thư trả lời có sẵn bản nháp.",
     "steps": [_ask("Lọc email đang chờ", "Lọc email đang chờ"),
               _ask("Soạn thư cho Huy", "Soạn email trả lời Huy về thu hồi SunEye")]},
]


def listing() -> dict:
    return {"company": co.COMPANY, "ceo": co.CEO, "scenarios": SCENARIOS}
