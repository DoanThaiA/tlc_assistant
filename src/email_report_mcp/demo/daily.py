"""Báo cáo ngày của nhân viên + số liệu kinh doanh 75 ngày: sinh tự động, cố định theo hạt giống nên lần nào nạp lại
cũng ra cùng một công ty."""

from __future__ import annotations

import random
import re
from datetime import date, timedelta

from .company import REGIONS, WORKSHOPS
from .timeline import Timeline, is_work_day

DAYS = 75
TARGETS = {"doanh_thu": 36_000_000_000, "don_hang": 1_050, "thu_tien": 33_000_000_000, "san_luong": 118_000,
           "ty_le_loi": 1.5}

# Doanh thu trung bình một ngày làm việc (triệu đồng), xu hướng tới cuối kỳ, giá trị đơn trung bình (triệu)
_SALES = {"Miền Bắc": (520, 1.03, 34), "Miền Trung": (300, 0.74, 29), "Miền Nam": (560, 1.24, 37)}
_OUTPUT = {WORKSHOPS[0]: (2900, 1.02, 1.1), WORKSHOPS[1]: (1850, 0.97, 0.9)}
# Người hay quên báo cáo: xác suất bỏ một ngày
_SKIP = {"long": 0.16, "tung": 0.13, "linh": 0.08, "son": 0.06, "nam": 0.05}


def _money(million: float) -> str:
    return f"{million / 1000:.2f} tỷ".replace(".", ",") if million >= 1000 else f"{million:.0f} triệu"


class Business:
    """Số liệu theo ngày, dùng chung cho bảng số liệu và nội dung báo cáo ngày để hai nơi khớp nhau."""

    def __init__(self, t: Timeline):
        rnd = random.Random(2211)
        self.days = [t.today - timedelta(days=i) for i in range(DAYS, 0, -1)]
        self.sales: dict[tuple[date, str], tuple[float, int]] = {}
        self.output: dict[tuple[date, str], tuple[int, float]] = {}
        self.cash: dict[date, float] = {}
        self.top_payer: dict[date, tuple[str, int]] = {}                 # khách trả nhiều nhất ngày đó, như báo cáo của kế toán công nợ
        self.cancelled: list[tuple[date, int, str, str]] = []            # đơn đã huỷ trong CRM mà báo cáo vẫn tính
        self.late_receipts: list[tuple[str, int]] = []                   # tiền báo cáo tính hôm trước, kế toán vào sổ hôm nay
        for i, d in enumerate(self.days):
            wd = d.isoweekday()
            off = wd < 6 and not is_work_day(d)                 # nghỉ lễ
            day_factor = 0.0 if off else {5: 1.12, 6: 0.42, 7: 0.0}.get(wd, 1.0)
            progress = max(0.0, (i - 30) / (DAYS - 30))     # xu hướng bắt đầu từ khoảng 6 tuần trước
            total = 0.0
            for region, (base, trend, order) in _SALES.items():
                value = base * day_factor * (1 + (trend - 1) * progress) * rnd.uniform(0.86, 1.15)
                if value:
                    self.sales[d, region] = (round(value), max(1, round(value / order * rnd.uniform(0.9, 1.1))))
                    total += value
            for shop, (base, trend, defect) in _OUTPUT.items():
                if wd < 7 and not off:
                    qty = base * (0.5 if wd == 6 else 1) * (1 + (trend - 1) * progress) * rnd.uniform(0.94, 1.05)
                    rate = defect * rnd.uniform(0.8, 1.2)
                    if shop == WORKSHOPS[0] and i >= DAYS - 9:   # lô tụ nguồn kém của Minh Phát
                        rate = 2.2 + (i - (DAYS - 9)) * 0.16 + rnd.uniform(-0.15, 0.2)
                    self.output[d, shop] = (round(qty), round(rate, 2))
            if wd < 6 and not off:
                self.cash[d] = round(sum(_SALES[r][0] for r in _SALES) * rnd.uniform(0.72, 1.08))

    def drop(self, region: str) -> str:
        """Mức giảm doanh thu 4 tuần gần nhất so với 4 tuần trước đó, vd '19%'."""
        def total(days: list[date]) -> float:
            return sum(self.sales.get((d, region), (0, 0))[0] for d in days)

        return f"{round((1 - total(self.days[-28:]) / total(self.days[-56:-28])) * 100)}%"

    def metrics(self, report_ids: dict[tuple[str, date], int]) -> list[dict]:
        who = {region: key for key, region in REGIONS.items()}
        out: list[dict] = []
        for (d, region), (value, orders) in self.sales.items():
            src = report_ids.get((who[region], d))
            out += [{"day": d.isoformat(), "code": "doanh_thu", "dim": region, "value": value * 1e6,
                     "source_report_id": src},
                    {"day": d.isoformat(), "code": "don_hang", "dim": region, "value": orders, "source_report_id": src}]
        for (d, shop), (qty, rate) in self.output.items():
            src = report_ids.get(("thang", d))
            out += [{"day": d.isoformat(), "code": "san_luong", "dim": shop, "value": qty, "source": "email", "source_report_id": src},
                    {"day": d.isoformat(), "code": "ty_le_loi", "dim": shop, "value": rate, "source": "email", "source_report_id": src}]
        for d, value in self.cash.items():
            out.append({"day": d.isoformat(), "code": "thu_tien", "value": value * 1e6,
                        "source_report_id": report_ids.get(("phuong", d))})
        return out


# Khách mà từng vùng ghé thăm: (tên, ngừng nhắc từ mấy ngày trước). Khách có chuyện riêng trong story.py thì không ghi ở đây.
_VISITS = {
    "ha": [("NPP An Khánh", 0), ("NPP Kinh Bắc", 0), ("NPP Hải Đăng", 0), ("NPP Tràng An", 26)],
    "long": [("NPP Ban Mê", 0), ("NPP Hương Giang", 0), ("NPP Quảng Thịnh", 0), ("Khách sạn Biển Ngọc", 6)],
    "mai": [("NPP Gia Định", 0), ("NPP Đồng Khởi", 0), ("NPP Bình An", 0), ("NPP Cửu Long", 0), ("Khu dân cư Phú Hoà", 0)],
}
# Khách trả tiền đều và doanh số tháng (triệu): khách lớn trả nhiều lần hơn, cộng cả tháng không vượt số họ mua
_PAYERS = {"NPP Gia Định": 2100, "NPP Đồng Khởi": 1450, "NPP An Khánh": 1350, "NPP Bình An": 1200, "NPP Kinh Bắc": 1100, "NPP Cửu Long": 940, "NPP Hải Đăng": 920,
           "NPP Ban Mê": 830, "NPP Hương Giang": 690}
_FOUND = {
    "ha": ["Khách hỏi nhiều về tuýp LED chống loá cho lớp học.", "Downlight 9W hết hàng trưng bày ở 2 điểm, đã xin kho gửi thêm.", "Thợ điện thích mẫu panel viền mỏng.",
           "Đại lý phản ánh hộp đèn móp khi vận chuyển, đã báo kho.", "Hàng giá rẻ không nhãn vẫn nhiều ở chợ đầu mối."],
    "long": ["Đối thủ tăng chiết khấu, đại lý so giá nhiều hơn.", "Thiếu người nên chưa ghé hết tuyến Quảng Ngãi.", "Khách hỏi đèn pha cho sân bóng xã.",
             "Đại lý muốn có kệ trưng bày mới.", "Mưa nhiều, công trình ngoài trời chậm tiến độ."],
    "mai": ["Downlight 9W bán chạy nhất tuần.", "Khách dự án hỏi panel 600x600 số lượng lớn.", "Đại lý khen giao hàng đúng hẹn.", "Cần thêm catalogue cho 6 điểm bán mới.",
            "Cửa hàng điện nước hỏi chính sách thưởng quý."],
}

# {a-b} = một số ngẫu nhiên trong khoảng
_TODO = {
    "dung": (["họp nhanh với 3 trưởng vùng về chỉ tiêu tuần", "gọi lại {4-8} khách dự án đang chờ báo giá", "duyệt chiết khấu cho {3-6} đơn của NPP",
              "làm việc với ban vật tư Đại Phúc về mẫu đèn", "rà chỉ tiêu tháng của từng vùng", "xem lại chính sách thưởng cho cửa hàng điện nước",
              "gửi mẫu panel cho {2-3} đơn vị thiết kế", "đi thị trường cùng nhân viên mới"],
             ["chuẩn bị số liệu giao ban", "gặp khách dự án khu công nghiệp", "chốt danh sách NPP cần thăm", "xem lại báo giá hai dự án trường học"]),
    "huong": (["cập nhật lệnh sản xuất tuần cho hai xưởng", "đối chiếu tồn {18-34} mã vật tư với kho", "sắp lại lịch xưởng 2 theo đơn gấp",
               "tính nhu cầu tụ và driver cho {2-4} tuần tới", "chốt lịch giao {12-22} đơn với kho", "họp với mua hàng về {3-6} mã sắp thiếu"],
              ["chốt kế hoạch tuần tới", "kiểm tra vật tư đơn dự án", "cập nhật ngày giao cho kinh doanh"]),
    "huy": (["kiểm tra {9-16} lô thành phẩm, {0-1} lô phải làm lại", "đo độ rọi {20-40} mẫu downlight", "đánh giá nhà cung cấp driver", "chạy thử nhiệt {8-15} bộ đèn pha",
             "kiểm {4-9} lô vật tư nhập", "soát hướng dẫn kiểm hàng cho ca tối"],
            ["kiểm tra lô nhập mới", "đào tạo 4 nhân viên QC", "xem lại kết quả thử nhiệt"]),
    "tung": (["chạy thử mẫu SunRoad, ghi nhiệt mỗi 2 giờ", "sửa bản vẽ tản nhiệt đèn đường 100W", "chuẩn bị hồ sơ hợp quy", "đo quang thông {5-12} mẫu chip",
              "hỗ trợ xưởng 2 chỉnh đồ gá", "thử keo chống nước cho đèn ngoài trời"],
             ["đo nhiệt mẫu mới", "họp với phòng thử nghiệm", "gửi bản vẽ cho xưởng"]),
    "lananh": (["đối chiếu sổ phụ 3 ngân hàng", "duyệt {9-21} phiếu chi", "rà báo cáo thuế", "xem lại công nợ phải trả của {6-11} nhà cung cấp", "tính giá thành {3-5} mã hàng",
                "làm việc với kiểm toán về hàng tồn"],
               ["chốt số liệu công nợ", "làm việc với ngân hàng", "gửi lịch chi tuần tới"]),
    "nam": (["xuất {17-29} chuyến hàng, {0-2} chuyến giao trễ", "kiểm kê khu B, lệch {0-6} bộ", "sắp lại khu đèn trang trí", "nhập {6-14} pallet vật tư", "gửi hàng Miền Trung qua xe ghép",
             "làm việc với đơn vị vận chuyển về hộp đèn móp"],
            ["giao đơn miền Trung", "kiểm kê khu C", "nhận hàng thùng carton"]),
    "linh": (["đăng {3-6} bài trên trang công ty", "chốt thiết kế catalogue SunRoad", "làm việc với đơn vị thi công gian hàng", "chụp ảnh {8-15} mẫu đèn mới",
              "gửi kệ trưng bày cho {3-7} đại lý", "xem số liệu quảng cáo, {35-90} khách để lại số điện thoại"],
             ["quay video giới thiệu SunRoad", "gửi catalogue cho NPP", "chốt bài cho công trình trường học"]),
    "bich": (["phỏng vấn {3-7} ứng viên công nhân", "làm bảng công hai xưởng", "tổ chức đào tạo an toàn lao động", "làm việc với bếp ăn về suất ca tối", "rà hợp đồng sắp hết hạn của {4-9} người",
              "gặp {2-4} công nhân mới tuần đầu"],
             ["phỏng vấn vòng 2", "chốt bảng lương", "gửi danh sách tăng ca"]),
    "son": (["đàm phán giá nhôm đùn với Đông Sơn", "đặt {2-5} đơn vật tư đóng gói", "đối chiếu công nợ nhà cung cấp", "lấy báo giá driver từ {2-4} nơi", "theo dõi lô chip của Quang Việt",
             "kiểm hàng về trễ: {1-4} đơn"],
            ["chốt hợp đồng khung thùng carton với Thuận Phát", "thăm nhà cung cấp driver", "gửi so sánh giá cho kế toán"]),
    "han": (["xử lý {29-52} cuộc gọi", "gọi lại {8-17} khách bảo hành", "tổng hợp phản ánh gửi QA", "hướng dẫn {4-9} khách lắp đèn cảm biến", "gửi {5-12} bộ đổi bảo hành",
             "khảo sát {15-30} khách sau mua, {88-97}% hài lòng"],
            ["gọi khảo sát khách mới", "cập nhật câu trả lời mẫu", "đối chiếu hàng đổi với kho"]),
}
_ISSUES = ["Không có.", "Không có.", "Không có.", "Không có.", "Chờ phản hồi của phòng liên quan, chưa ảnh hưởng tiến độ.", "Thiếu 1 người, đã sắp xếp hỗ trợ trong nhóm.",
           "Phần mềm kho chậm buổi sáng, đã báo kỹ thuật."]


def _fill(text: str, rnd: random.Random) -> str:
    return re.sub(r"\{(\d+)-(\d+)\}", lambda m: str(rnd.randint(int(m[1]), int(m[2]))), text)


def _up(text: str) -> str:
    return text[0].upper() + text[1:]


def reports(t: Timeline, biz: Business) -> list[dict]:
    """[{who, day: date, hm, subject, body, category, summary, tags}] cho các ngày làm việc đã qua."""
    rnd = random.Random(22)
    last: dict[str, set[str]] = {}
    out: list[dict] = []
    yesterday = t.work_day(-1)
    for d in biz.days:
        if not is_work_day(d):
            continue
        dm = f"{d.day:02d}/{d.month:02d}"
        for who in ("dung", "ha", "long", "mai", "thang", "huong", "huy", "tung", "lananh", "phuong", "nam", "linh",
                    "bich", "son", "han"):
            skip = rnd.random() < _SKIP.get(who, 0.02)
            if (who in ("long", "tung")) if d == yesterday else skip:
                continue
            hm = f"{rnd.randint(16, 18):02d}:{rnd.randint(0, 59):02d}"
            body, summary, tags = _content(who, d, biz, rnd, last, (t.today - d).days)
            out.append({"who": who, "day": d, "hm": hm, "subject": f"Báo cáo ngày {dm}", "body": body,
                        "category": "bao_cao_ngay", "summary": summary, "tags": tags})
    _mismatch(out, biz, t)
    return out


def _mismatch(out: list[dict], biz: Business, t: Timeline) -> None:
    """Hai chỗ báo cáo lệch với phần mềm, để có chuyện mà đối chiếu: đơn đã huỷ vẫn được tính, tiền về cuối giờ chưa vào sổ."""
    def rewrite(r: dict, pairs: list[tuple[str, str]]) -> None:
        for a, b in pairs:
            r["body"], r["summary"] = r["body"].replace(a, b, 1), r["summary"].replace(a, b, 1)

    late = next((r for r in reversed(out) if r["who"] == "long" and r["day"] < t.work_day(-1)), None)
    if late:
        value, orders = biz.sales[late["day"], REGIONS["long"]]
        rewrite(late, [(_money(value), _money(value + 46)), (f"{orders} đơn", f"{orders + 1} đơn")])
        biz.cancelled.append((late["day"], 46, "NPP Hương Giang", "Đèn trang trí"))
    r = out and next((r for r in reversed(out) if r["who"] == "phuong"), None)
    if r:
        value = biz.cash[r["day"]]
        rewrite(r, [(_money(value), _money(value + 60))])
        biz.late_receipts.append(("NPP Kinh Bắc", 60))


def corrections(t: Timeline) -> list[dict]:
    """Thư xưởng gửi lại sáng nay, gõ thừa một số 0: hệ thống phải nghi ngờ thay vì tự ghi."""
    d = t.work_day(-1)
    return [{"who": "thang", "day": 0, "hm": "08:10", "subject": f"Đính chính báo cáo ngày {d:%d/%m}", "category": "bao_cao_ngay", "important": False,
             "body": "Em gửi lại số xưởng 2, bảng hôm trước chưa cộng ca tối.\nXưởng 2 - Đèn công nghiệp: 19.300 bộ, tỷ lệ lỗi 0,91%",
             "summary": "Gửi lại sản lượng xưởng 2.", "tags": ["san-luong"]}]


def _content(who: str, d: date, biz: Business, rnd: random.Random, last: dict[str, set[str]], ago: int) -> tuple[str, str, list[str]]:
    issue = rnd.choice(_ISSUES)
    if who in REGIONS:
        region = REGIONS[who]
        value, orders = biz.sales[d, region]
        tag = {"Miền Bắc": "mien-bac", "Miền Trung": "mien-trung", "Miền Nam": "mien-nam"}[region]
        seen = rnd.sample([n for n, until in _VISITS[who] if ago > until], 2)
        return (f"Doanh thu {region}: {_money(value)}, {orders} đơn hàng.\nĐã thăm {rnd.randint(4, 9)} điểm bán, trong đó có {' và '.join(seen)}; "
                f"{rnd.randint(1, 4)} khách mới.\nGhi nhận: {rnd.choice(_FOUND[who])}\nVướng mắc: {issue}",
                f"{region}: doanh thu {_money(value)}, {orders} đơn.", [tag, "doanh-so"])
    if who == "thang":
        rows = [(shop, *biz.output[d, shop]) for shop in WORKSHOPS]
        body = "\n".join(f"{s}: {q:,} bộ, tỷ lệ lỗi {str(r).replace('.', ',')}%".replace(",", ".", 1)
                         if q >= 1000 else f"{s}: {q} bộ, tỷ lệ lỗi {str(r).replace('.', ',')}%" for s, q, r in rows)
        total = f"{sum(q for _, q, _ in rows):,}".replace(",", ".")
        worst = max(r for *_, r in rows)
        return (f"Sản lượng trong ngày:\n{body}\nVướng mắc: {issue}",
                f"Sản lượng {total} bộ, tỷ lệ lỗi cao nhất {str(worst).replace('.', ',')}%.", ["san-luong"])
    if who == "phuong":
        cash = biz.cash[d]
        payer = rnd.choices(list(_PAYERS), list(_PAYERS.values()))[0]
        paid = round(_PAYERS[payer] * rnd.uniform(.18, .32) / 10) * 10
        biz.top_payer[d] = (payer, paid)
        return (f"Thu tiền khách hàng trong ngày: {_money(cash)}.\nLớn nhất: {payer} {_money(paid)}, còn lại từ {rnd.randint(9, 24)} đại lý.\n"
                f"Đã gọi nhắc nợ {rnd.randint(6, 15)} khách.\n"
                f"Vướng mắc: {issue}", f"Thu {_money(cash)} từ khách hàng.", ["thu-tien", "cong-no"])
    done, plan = _TODO[who]
    picked = rnd.sample([x for x in done if x not in last.get(who, ())], 3 if len(done) > 5 and rnd.random() < 0.4 else 2)   # không lặp việc hôm trước
    last[who] = set(picked)
    items = [_fill(x, rnd) for x in picked]
    return ("Hôm nay:\n" + "\n".join(f"- {_up(x)}" for x in items) + f"\nNgày mai: {rnd.choice(plan)}.\nVướng mắc: {issue}", f"{_up(items[0])}; {items[1]}.", [])


# Cuối tuần, từ tuần gần nhất trở về trước (tỷ đồng): tiền mặt, nợ quá hạn toàn công ty
_CASH_END = (6.4, 7.1, 7.6, 7.4, 8.2, 8.0, 8.7, 8.4)
_DEBT_END = (2.94, 2.71, 2.48, 2.35, 2.12, 2.05, 1.93, 1.96)


def weekly(t: Timeline, biz: Business) -> list[dict]:
    """Báo cáo tuần của giám đốc kinh doanh và kế toán trưởng cho các tuần đã trọn, cộng từ chính số liệu ngày."""
    out: list[dict] = []
    monday = t.today - timedelta(days=t.today.weekday() + 7)
    dm = lambda d: f"{d.day:02d}/{d.month:02d}"  # noqa: E731
    pct = lambda a, b: f"{'tăng' if a >= b else 'giảm'} {abs(a / b - 1) * 100:.1f}%".replace(".", ",") if b else "chưa có số so sánh"  # noqa: E731
    for n, (cash_end, debt) in enumerate(zip(_CASH_END, _DEBT_END)):
        first = monday - timedelta(days=7 * n)
        week, before = ([first + timedelta(days=i - back) for i in range(6)] for back in (0, 7))
        if before[0] < biz.days[0] or not is_work_day(first + timedelta(days=4)):
            continue
        total = lambda days, region: sum(biz.sales.get((d, region), (0, 0))[0] for d in days)  # noqa: E731, B023
        rows = [(r, total(week, r), total(before, r)) for r in _SALES]
        now, old = sum(r[1] for r in rows), sum(r[2] for r in rows)
        orders = sum(v[1] for (d, _), v in biz.sales.items() if d in week)
        span, sent = f"{dm(week[0])} - {dm(week[-1])}", week[-1]
        best = max(rows, key=lambda r: r[1] / r[2] if r[2] else 0)
        out.append({"who": "dung", "day": sent, "hm": "11:20", "subject": f"Báo cáo kinh doanh tuần {span}", "category": "bao_cao_tuan", "important": False,
                    "body": f"Anh Khang,\n\nDoanh thu tuần: {_money(now)}, {orders} đơn, {pct(now, old)} so với tuần trước.\n"
                            + "\n".join(f"- {r}: {_money(v)} ({pct(v, o)})" for r, v, o in rows) + "\n\nTrần Quốc Dũng",
                    "summary": f"Tuần {span}: doanh thu {_money(now)}, {pct(now, old)}; tốt nhất là {best[0]}.", "tags": ["doanh-so", "bao-cao-tuan"]})
        paid = sum(biz.cash.get(d, 0) for d in week)
        out.append({"who": "lananh", "day": sent, "hm": "11:45", "subject": f"Tiền và công nợ tuần {span}", "category": "bao_cao_tuan", "important": False,
                    "body": f"Kính gửi anh Khang,\n\n- Thu từ khách hàng: {_money(paid)}\n- Tiền mặt và tiền gửi cuối tuần: {_money(cash_end * 1000)}\n"
                            f"- Nợ quá hạn của khách: {_money(debt * 1000)}\n\nNguyễn Thị Lan Anh",
                    "summary": f"Tuần {span}: thu {_money(paid)}, tiền cuối tuần {_money(cash_end * 1000)}, nợ quá hạn {_money(debt * 1000)}.",
                    "tags": ["dong-tien", "bao-cao-tuan"]})
    return out
