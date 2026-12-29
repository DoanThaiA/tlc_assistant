"""Phần riêng của CEO trong công ty mẫu: khách hàng, lịch họp, sổ quyết định, dòng tiền, việc đã xong. Số khớp với story.py."""

from __future__ import annotations

import base64
import io
from datetime import timedelta

from openpyxl import Workbook

from .. import clock, metrics, tasks
from ..ceo import cash, customers, files, journal, meetings
from . import company as co, more
from .timeline import Timeline

TR, TY = 1e6, 1e9


def _customers(t: Timeline) -> None:
    trung = next(m for m in metrics.summary()["metrics"] if m["code"] == "doanh_thu")
    trung = next(d["value"] for d in trung["by_dim"] if d["dim"] == "Miền Trung") / metrics.PERIOD * 30
    owner = lambda key: co.PEOPLE[key][0]  # noqa: E731

    def npp(name: str, region: str, who: str, sales: int, limit: int, contact: str, note: str, owed: int = 0, days: int | None = None) -> dict:
        return {"name": f"NPP {name}", "aliases": [name], "kind": "npp", "region": region, "owner": owner(who), "contact": contact, "note": note,
                "monthly_sales": sales * TR, "credit_limit": limit * TR, "debt_overdue": owed * TR, "debt_days": days}

    rows = [
        {"name": "NPP Thành Công", "aliases": ["Thành Công"], "kind": "npp", "region": "Miền Trung", "owner": owner("long"), "contact": "Anh Tài, chủ NPP",
         "monthly_sales": round(trung * 0.28, -6), "debt_overdue": 1270 * TR, "debt_days": 63, "credit_limit": 1 * TY,
         "note": "Khách lớn nhất miền Trung, chiếm 28% doanh số vùng. Đã xin gia hạn hai lần."},
        {"name": "Đại Phúc Riverside", "aliases": ["Đại Phúc"], "kind": "du_an", "region": "Miền Nam", "owner": owner("dung"),
         "contact": "Trần Bình An, phụ trách mua hàng", "note": "Hợp đồng chiếu sáng 4,86 tỷ đang chốt giá, giao làm 2 đợt."},
        {"name": "Chuỗi điện máy Sao Mai", "aliases": ["Sao Mai"], "kind": "chuoi", "region": "Miền Nam", "owner": owner("mai"),
         "contact": "Giám đốc ngành hàng gia dụng", "monthly_sales": 700 * TR, "note": "62 cửa hàng. Đơn đầu 2,1 tỷ, đã tạm ứng 630 triệu."},
        {"name": "NPP Hải Đăng", "aliases": ["Hải Đăng"], "kind": "npp", "region": "Miền Bắc", "owner": owner("ha"), "contact": "Chị Thoa, quản lý mua hàng",
         "monthly_sales": 920 * TR, "credit_limit": 1.2 * TY, "debt_overdue": 0},
        {"name": "NPP Phú Khánh", "aliases": ["Phú Khánh"], "kind": "npp", "region": "Miền Trung", "owner": owner("long"), "contact": "Chị Loan", "monthly_sales": 780 * TR,
         "debt_overdue": 640 * TR, "debt_days": 21, "credit_limit": 900 * TR},
        {"name": "NPP Tây Đô", "aliases": ["Tây Đô"], "kind": "npp", "region": "Miền Nam", "owner": owner("mai"), "contact": "Anh Khải, chủ NPP", "monthly_sales": 860 * TR,
         "debt_overdue": 415 * TR, "debt_days": 12, "credit_limit": 1 * TY},
        {"name": "NPP Vĩnh Hưng", "aliases": ["Vĩnh Hưng"], "kind": "npp", "region": "Miền Bắc", "owner": owner("ha"), "contact": "Anh Lộc",
         "monthly_sales": 540 * TR, "credit_limit": 600 * TR, "debt_overdue": 0, "note": "Từng nhập đều mỗi tháng hai đơn."},
        npp("Gia Định", "Miền Nam", "mai", 2100, 2500, "Chị Hạnh, giám đốc", "Khách lớn nhất cả nước, đơn mới 1,35 tỷ giao hai đợt."),
        npp("Đồng Khởi", "Miền Nam", "mai", 1450, 1800, "Anh Trường, chủ NPP", "Vừa đổi kế toán nên chuyển tiền chậm.", 230, 6),
        npp("Bình An", "Miền Nam", "mai", 1200, 1500, "Anh Phước", "Mạnh ở kênh cửa hàng điện nước Bình Dương.", 120, 4),
        npp("Cửu Long", "Miền Nam", "mai", 940, 1200, "Chị Diễm, quản lý kho", "Vừa nhận 12 kệ trưng bày."),
        npp("An Khánh", "Miền Bắc", "ha", 1350, 1500, "Anh Đạt, giám đốc", "Trả đúng hẹn suốt 12 tháng, xin nâng hạn mức lên 2 tỷ."),
        npp("Kinh Bắc", "Miền Bắc", "ha", 1100, 1300, "Chị Nhung", "Trúng gói thay đèn 14 trường học.", 80, 3),
        npp("Tràng An", "Miền Bắc", "ha", 620, 800, "Anh Hiếu", "Bán chậm lại sau khi đổi địa điểm cửa hàng."),
        npp("Ban Mê", "Miền Trung", "long", 830, 1000, "Anh Cường", "Quan tâm đèn đường năng lượng mặt trời."),
        npp("Hương Giang", "Miền Trung", "long", 690, 900, "Chị Thảo", "Xin đổi bảng hiệu cửa hàng, chờ catalogue SunRoad."),
        npp("Quảng Thịnh", "Miền Trung", "long", 460, 700, "Anh Hoà, chủ NPP", "Đang lấy thử hàng Hoàng Quang.", 185, 8),
        {"name": "Khách sạn Biển Ngọc", "aliases": ["Biển Ngọc"], "kind": "du_an", "region": "Miền Trung", "owner": owner("dung"),
         "contact": "Anh Vỹ, trưởng ban quản lý dự án", "note": "Đã nghiệm thu sảnh và hành lang, giữ lại 5% bảo hành."},
        {"name": "Khu dân cư Phú Hoà", "aliases": ["Phú Hoà"], "kind": "du_an", "region": "Miền Nam", "owner": owner("mai"),
         "contact": "Anh Tiến, ban quản lý", "note": "Hỏi thêm 80 đèn đường cho giai đoạn 2."},
        {"name": "Chuỗi Nhà Xanh", "aliases": ["Nhà Xanh"], "kind": "chuoi", "region": "Miền Nam", "owner": owner("mai"),
         "contact": "Chị Vy, phụ trách ngành hàng", "note": "Đang báo giá, muốn thử 5 cửa hàng đầu."},
        {"name": "Nhôm Đông Sơn", "aliases": ["Đông Sơn"], "kind": "ncc", "owner": owner("son"), "note": "Nhôm đùn thân đèn. Báo tăng 4%, giữ giá cũ cho 60 tấn."},
        {"name": "Bao bì Thuận Phát", "aliases": ["Thuận Phát"], "kind": "ncc", "owner": owner("son"), "note": "Thùng carton, hộp giấy. Đang đàm phán hợp đồng khung."},
        {"name": "Minh Phát", "kind": "ncc", "owner": owner("son"), "note": "Cung cấp tụ nguồn. Lô L2211 lỗi, đồng ý bồi hoàn 60% (chưa có văn bản)."},
        {"name": "Quang Việt", "kind": "ncc", "owner": owner("son"), "note": "Cung cấp chip LED chính. Đang trễ 6 ngày."},
        {"name": "Tân Thịnh", "kind": "ncc", "owner": owner("son"), "note": "Chip LED dự phòng, giá cao hơn nhưng có sẵn hàng."},
    ]
    for r in rows:
        customers.save(r | {"finance_day": t.work_day(-1).isoformat()} if "monthly_sales" in r else r)


def debt_sheet(t: Timeline) -> bytes:
    """Bảng đối chiếu công nợ NPP Thành Công, tổng khớp số nợ quá hạn trong story.py (1,27 tỷ)."""
    book = Workbook()
    owed, plan = book.active, book.create_sheet("Lịch trả đề xuất")
    owed.title = "Đối chiếu"
    for r in [("Hoá đơn", "Số tiền (đồng)", "Quá hạn (ngày)"), ("Đơn đèn trang trí", 520_000_000, 63), ("Đơn tuýp LED", 410_000_000, 48),
              ("Đơn downlight", 340_000_000, 35), ("Tổng NPP Thành Công còn nợ", 1_270_000_000, "")]:
        owed.append(r)
    for r in [("Đợt", "Ngày trả", "Số tiền (đồng)", "Ghi chú"), ("Lịch trả đợt 1", t.dm(2), 400_000_000, "Hứa miệng, chưa có văn bản"),
              ("Lịch trả đợt 2", t.dm(12), 435_000_000, "Chưa ký"), ("Lịch trả đợt 3", t.dm(22), 435_000_000, "Chưa ký"),
              ("Điều kiện khách xin: vẫn giao hàng đơn 180 triệu đang chờ, chưa đồng ý trả tiền trước",)]:
        plan.append(r)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _meetings(t: Timeline) -> None:
    people = lambda *keys: [co.PEOPLE[k][0] for k in keys]  # noqa: E731
    room = "Phòng họp tầng 3"
    rows = [
        (0, "10:00", 45, "Chốt phương án chip cho đơn Đại Phúc", "Phòng họp xưởng 2", people("thang", "son", "huong"),
         "Mua bù 15.000 chip Tân Thịnh hay chờ Quang Việt. Tân Thịnh chỉ giữ hàng tới 15h."),
        (0, "14:00", 60, "Phương án thu hồi SunEye 22W", room, people("huy", "han", "nam"),
         "Có thu hồi 1.200 bộ không, ai báo NPP, văn bản bồi hoàn của Minh Phát."),
        (0, "16:00", 45, "Phỏng vấn tổ trưởng chuyền 2", "Phòng nhân sự", people("bich", "thang"), None),
        (1, "08:30", 90, "Họp giao ban", room, people("dung", "ha", "long", "mai", "thang", "huy", "lananh", "nam", "son"),
         "Miền Trung giảm: chốt cách giữ khách. Lịch thu hồi SunEye. Tiền tuần này."),
        (1, "14:00", 60, "Gặp ngân hàng về gia hạn hạn mức 15 tỷ", "Chi nhánh ngân hàng", people("lananh"), "Giữ nguyên hạn mức 15 tỷ, xin giảm lãi suất."),
        (2, "09:00", 60, "Làm việc với NPP Thành Công về công nợ", room, people("long", "phuong"),
         "Lịch trả 1,27 tỷ bằng văn bản. Từ giờ chỉ giao hàng khi trả tiền trước."),
        (2, "09:30", 45, "Duyệt mẫu đèn đường SunRoad", "Phòng R&D", people("tung", "linh"), "Chốt mẫu đem đi triển lãm."),
        (3, "14:00", 90, "Gặp giám đốc chuỗi Sao Mai", "Trụ sở Sao Mai", people("mai", "dung"), "Hợp đồng khung cả năm: sản lượng, giá, lịch thanh toán."),
        (6, "09:00", 60, "Rà kế hoạch kinh doanh năm tới", room, people("dung", "lananh"), "Mục tiêu từng vùng và ngân sách bán hàng."),
    ]
    for day, hm, minutes, title, place, who, goal in rows:
        with clock.at(t.at(-3, "15:00")):
            m = meetings.save({"title": title, "start_at": t.due(day, hm).isoformat(), "minutes": minutes, "place": place, "attendees": who, "goal": goal}, co.CEO)
            if "Thành Công" in title:
                files.add(m["id"], {"name": "Doi-chieu-cong-no-Thanh-Cong.xlsx", "data": base64.b64encode(debt_sheet(t)).decode()}, co.CEO)
    past = [
        (-5, "08:30", 90, "Họp giao ban", people("dung", "ha", "long", "mai", "thang", "huy", "lananh"),
         "- Miền Trung giảm vì Hoàng Quang tăng chiết khấu: Dũng gửi phân tích trong tuần.\n- SunEye 22W: Huy kiểm tra lô L2211, có kết luận trước thứ Sáu.\n"
         "- Lan Anh lập kế hoạch dòng tiền 4 tuần.\nCòn mở: có giảm giá theo đối thủ hay không."),
        (-9, "15:00", 60, "Rà công nợ miền Trung với NPP Thành Công", people("long", "phuong"),
         "- Anh Tài xin trả làm 3 đợt, chưa ký văn bản.\n- Thống nhất không tăng thêm hạn mức.\n- Long theo sát lịch trả đợt 1."),
        (-29, "10:00", 90, "Thăm NPP Vĩnh Hưng", people("ha"), "- Anh Lộc muốn thêm kệ trưng bày SunRoad.\n- Hẹn gửi mẫu trong tháng, chưa thấy ai xác nhận đã gửi."),
    ]
    for day, hm, minutes, title, who, note in past:
        with clock.at(t.due(day, hm)):
            m = meetings.save({"title": title, "start_at": t.due(day, hm).isoformat(), "minutes": minutes, "place": room, "attendees": who}, co.CEO)
            meetings.finish(m["id"], note)


def _journal(t: Timeline) -> None:
    day = lambda n: t.work_day(n).isoformat()  # noqa: E731
    rows = [
        {"kind": "decision", "title": "Dùng thêm Minh Phát làm nguồn tụ thứ hai", "detail": "Giảm phụ thuộc một nhà cung cấp, giá rẻ hơn 8%.",
         "expected": "Tỷ lệ lỗi không tăng, tiết kiệm khoảng 40 triệu mỗi tháng.", "decided_at": day(-45), "review_at": day(-3), "rating": "bad",
         "outcome": "Lô L2211 lỗi tụ, phải tính chuyện thu hồi 1.200 bộ. Lần sau thử lô nhỏ trước khi nhập lớn."},
        {"kind": "decision", "title": "Nâng hạn mức công nợ NPP Thành Công lên 1 tỷ", "detail": "Dũng đề xuất để đẩy hàng cuối năm.",
         "expected": "Doanh số NPP tăng 15% và vẫn trả đúng hạn.", "decided_at": day(-24), "review_at": day(-1)},
        {"kind": "decision", "title": "Giữ giá, không giảm theo chiết khấu 38% của Hoàng Quang", "detail": "Giảm theo thì biên gộp miền Trung xuống dưới 15%.",
         "expected": "Giữ biên gộp, số đơn miền Trung không giảm quá 10%.", "decided_at": day(-14), "review_at": day(0)},
        {"kind": "decision", "title": "Nhận đơn Sao Mai với điều kiện tạm ứng 30%", "expected": "Tiền tạm ứng về trước khi vào sản xuất.", "decided_at": day(-6),
         "review_at": day(-2), "rating": "good", "outcome": "630 triệu đã về, xưởng vào hàng đúng lịch."},
        {"kind": "decision", "title": "Dừng khuyến mại đèn trang trí, dồn ngân sách cho SunRoad", "detail": "Đèn trang trí tồn cao dù đã giảm giá hai đợt.",
         "expected": "Có 5 dự án hỏi mua SunRoad trong quý tới.", "decided_at": day(-5), "review_at": day(12)},
        {"kind": "decision", "title": "Mọi khoản chi trên 200 triệu phải kèm hai phương án", "decided_at": day(-4), "review_at": day(20)},
        {"kind": "note", "title": "Ý tưởng: bán kèm gói bảo trì 3 năm cho dự án đèn đường", "detail": "Hỏi Tùng về chi phí bảo trì thật mỗi trụ.", "decided_at": day(-7)},
        {"kind": "note", "title": "Tìm người kế nhiệm tổ trưởng chuyền 2 từ trong xưởng trước khi tuyển ngoài", "decided_at": day(-1)},
        {"kind": "remember", "title": "Số tiền luôn ghi theo triệu hoặc tỷ, không ghi lẻ tới đồng", "decided_at": day(-20)},
        {"kind": "remember", "title": "Không đặt họp trước 8h và sau 17h30", "decided_at": day(-20)},
        {"kind": "remember", "title": "Khi trình phương án chi tiền, luôn nêu tác động tới số dư cuối tuần", "decided_at": day(-4)},
    ]
    for r in rows:
        with clock.at(t.at(-3, "18:00")):
            journal.save(r, co.CEO)


def _cash(t: Timeline, report_id: int | None) -> None:
    cash.set_position(6.4 * TY, t.work_day(-1).isoformat(), 3 * TY)
    rows = [   # 4 ngày làm việc đầu: thu 6,1 tỷ, chi 10 tỷ -> còn 2,5 tỷ, đúng email kế toán trưởng và lịch thu của kế toán công nợ
        (1, "in", "NPP Gia Định trả tiền đợt 1", 1150, 1), (1, "in", "NPP Cửu Long trả theo lịch", 550, 1), (1, "out", "Bao bì Thuận Phát, thùng carton", 350, 1),
        (2, "in", "NPP An Khánh trả theo lịch", 800, 1), (2, "in", "NPP Thành Công hứa trả đợt 1", 400, 0), (2, "out", "Quang Việt, tiền chip LED", 1600, 1),
        (3, "in", "NPP Đồng Khởi trả gộp hai kỳ", 900, 1), (3, "in", "NPP Kinh Bắc trả theo lịch", 700, 1), (3, "out", "Lương và thưởng", 2300, 1),
        (3, "out", "Thuế GTGT", 800, 1), (4, "in", "NPP Ban Mê trả theo lịch", 520, 1), (4, "in", "Khách sạn Biển Ngọc thanh toán đợt 2", 480, 1),
        (4, "in", "Các đại lý khác", 600, 1), (4, "out", "Minh Phát, tiền tụ nguồn", 700, 1), (4, "out", "Nhôm Đông Sơn, nhôm đùn", 1900, 1),
        (4, "out", "Driver, linh kiện và vật tư khác", 2350, 1),
        (6, "in", "NPP Hải Đăng, đơn 420 triệu", 420, 1), (6, "in", "NPP Bình An trả theo lịch", 720, 1), (6, "in", "Các đại lý khác", 1900, 1),
        (7, "out", "Vật tư sản xuất tuần 2", 2400, 1), (8, "in", "Đại Phúc tạm ứng 30% khi ký hợp đồng", 1458, 0), (9, "in", "NPP miền Nam trả theo lịch", 1600, 1),
        (9, "out", "Mua chip cho đơn Đại Phúc", 900, 1), (10, "in", "Sao Mai thanh toán đợt 1", 700, 1), (10, "in", "NPP miền Bắc trả theo lịch", 1400, 1),
        (10, "out", "Vật tư sản xuất tuần 3", 2600, 1), (11, "out", "Thu hồi SunEye 22W, phần công ty chịu", 75, 1), (11, "out", "Vận chuyển ba miền", 420, 1),
        (12, "in", "NPP ba miền trả theo lịch", 3100, 1), (13, "out", "Vật tư sản xuất tuần 4", 3200, 1), (15, "in", "NPP miền Trung và khách dự án", 1900, 1),
        (15, "out", "Tiền điện nhà máy, thuê kho", 1060, 1), (17, "in", "NPP ba miền trả theo lịch, đợt ba", 2800, 1),
        (17, "out", "Vật tư và gia công ngoài", 2700, 1), (18, "out", "Trả lãi vay và phí ngân hàng", 210, 1)]
    for day, kind, label, amount, certain in rows:
        cash.save({"day": t.work_day(day).isoformat(), "kind": kind, "label": label, "amount": amount * TR, "certain": bool(certain), "source_report_id": report_id})


# Việc đã xong trong 4 tuần: (người, việc, ngày giao, hạn, ngày xong). Để trang tải việc có tỷ lệ đúng hạn thật.
_DONE = [
    ("dung", "Rà chính sách chiết khấu NPP quý tới", -16, -12, -12), ("dung", "Chốt danh sách khách dự án cần thăm", -11, -8, -9),
    ("dung", "Gửi dự báo doanh số tháng", -9, -6, -6), ("ha", "Gửi báo giá khu công nghiệp Yên Phong", -15, -12, -13),
    ("ha", "Thu hồi mẫu trưng bày cũ ở Hà Nội", -10, -6, -6), ("ha", "Tập huấn sản phẩm mới cho 4 NPP", -14, -8, -8),
    ("long", "Lập danh sách đại lý giảm nhập hàng", -15, -12, -9), ("long", "Gửi kế hoạch thu nợ tháng", -12, -9, -7),
    ("long", "Báo cáo giá đối thủ tại Đà Nẵng", -8, -6, -6), ("mai", "Hoàn tất hồ sơ mở mã Sao Mai", -12, -8, -9),
    ("mai", "Chốt lịch trưng bày Cần Thơ", -9, -6, -6), ("thang", "Bảo trì máy hàn chuyền 1", -13, -9, -9), ("thang", "Rà định mức vật tư xưởng 2", -11, -7, -5),
    ("huong", "Cập nhật kế hoạch sản xuất tuần", -8, -6, -6), ("huy", "Kiểm định lô đèn pha 100W", -14, -11, -11),
    ("huy", "Tổng hợp lỗi khách phản ánh trong tháng", -12, -9, -8), ("han", "Gọi khảo sát 40 khách sau mua", -11, -7, -7), ("lananh", "Đối chiếu công nợ nhà cung cấp", -13, -8, -8),
    ("lananh", "Nộp hồ sơ thuế tháng", -12, -7, -8), ("phuong", "Gửi thư nhắc nợ 6 NPP", -10, -8, -8), ("nam", "Kiểm kê kho Bình Dương", -12, -7, -6),
    ("son", "Lấy báo giá chip của ba nhà cung cấp", -11, -8, -7), ("linh", "In catalogue SunRoad", -14, -9, -9),
    ("bich", "Chốt lịch nghỉ Tết các bộ phận", -9, -6, -6), ("tung", "Thử nghiệm pin SunRoad 72 giờ", -13, -8, -6)]
_HUY = [("Kiểm tra 3 lô tụ nguồn còn lại trong kho", 1), ("Lập biên bản làm việc với Minh Phát về lô L2211", 2), ("Kế hoạch đổi hàng SunEye cho từng NPP", 3),
        ("Viết lại tiêu chuẩn kiểm nhập tụ nguồn", 5), ("Đào tạo tổ kiểm hàng đầu vào", 6)]

# Việc đang mở của các trưởng bộ phận: (người làm, người giao, việc, hạn). Nội dung khớp với email và tin nhóm trong story.py.
_OPEN = [
    ("dung", "ceo", "Trình phương án giữ khách miền Trung", 3), ("dung", "ceo", "Chốt chính sách thưởng cho cửa hàng điện nước", 8),
    ("mai", "dung", "Gửi báo giá 5 cửa hàng đầu cho Chuỗi Nhà Xanh", 2), ("mai", "dung", "Chốt lịch giao đợt 2 cho NPP Gia Định", 2),
    ("ha", "dung", "Trình đề nghị nâng hạn mức của NPP An Khánh", 5), ("ha", "dung", "Gọi lại NPP Tràng An hỏi vì sao bán chậm", 3),
    ("thang", "ceo", "Lập danh sách tăng ca 3 tối của xưởng 2", 1), ("thang", "ceo", "Kiểm tra lại máy hàn số 3 sau khi sửa", 4),
    ("huong", "thang", "Đưa đơn Đại Phúc vào lệnh sản xuất ngay khi ký", 4), ("tung", "long", "Báo cấu hình đèn đường năng lượng mặt trời cho NPP Ban Mê", 3),
    ("tung", "ceo", "Nộp hồ sơ hợp quy SunRoad", 9), ("han", "huy", "Soạn câu trả lời mẫu cho khách về SunEye 22W", 1),
    ("son", "ceo", "Lấy thêm hai báo giá nhôm đùn để so với Đông Sơn", 4), ("phuong", "lananh", "Nhắc 9 khách tới hạn trước hẹn một ngày", 1),
    ("linh", "dung", "Gửi catalogue SunRoad cho NPP Hương Giang", 2), ("lananh", "ceo", "So sánh lãi suất ba ngân hàng trước buổi gia hạn hạn mức", 1)]


def _work(t: Timeline) -> None:
    for i, (who, title, made, due, done) in enumerate(_DONE):
        with clock.at(t.at(made, "09:00") + timedelta(minutes=i)):
            res = tasks.save_tasks([{"type": "giao_viec", "title": title, "assignee": co.PEOPLE[who][0], "assigner": co.CEO,
                                     "due_at": t.due(due, "17:00").isoformat(), "source": "admin"}])
        with clock.at(t.at(done, "15:30") + timedelta(minutes=i)):
            tasks.update_task(res["created"][0]["id"], {"status": "done", "note": "Báo xong"}, authorized=True)
    with clock.at(t.at(-1, "14:00")):
        tasks.save_tasks([{"type": "giao_viec", "title": title, "assignee": co.PEOPLE[who][0], "assigner": co.name(by),
                           "due_at": t.due(due, "17:00").isoformat(), "source": "admin"}
                          for who, by, title, due in [("huy", "ceo", *x) for x in _HUY] + _OPEN])


def fill(t: Timeline, subjects: dict[str, int]) -> None:
    _customers(t)
    _work(t)
    _meetings(t)
    more.fill_meetings(t)
    _journal(t)
    _cash(t, next((i for s, i in subjects.items() if "Kế hoạch dòng tiền" in s), None))
