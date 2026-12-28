"""Các câu chuyện của công ty mẫu, viết tay: cùng một việc hiện ra ở email, Zalo, việc đang theo dõi và số liệu, có chỗ
mâu thuẫn nhau (kinh doanh hứa ngày giao, nhà máy báo trễ) để trợ lý phải đối chiếu nhiều nguồn.

1. Hợp đồng khu đô thị Đại Phúc 4,86 tỷ: khách xin giảm thêm 3%, hạn ký gần, chip LED về trễ đe doạ ngày giao.
2. Đèn SunEye 22W lô L2211 lỗi nháy: Hotline dồn ca, QA tìm ra tụ nguồn, đề xuất thu hồi.
3. NPP Thành Công nợ quá hạn 1,27 tỷ: kế toán muốn ngừng xuất hàng, kinh doanh xin thêm thời gian.
4. Miền Trung tụt doanh số, miền Nam bù bằng chuỗi Sao Mai.
5. Dòng tiền mấy ngày tới căng, hạn mức ngân hàng sắp hết hạn.
"""

from __future__ import annotations

from .company import CEO, GROUP_BLD, GROUP_KD, GROUP_KT, GROUP_SX
from .timeline import Timeline


def emails(t: Timeline, drop: str) -> list[dict]:
    """drop = mức giảm doanh số miền Trung tính từ bảng số liệu ('19%').

    [{who, day, hm, subject, body, category, summary, tags, important, thread?, attachments?}]"""
    e: list[dict] = []

    def add(who: str, day: int, hm: str, subject: str, body: str, category: str, summary: str, tags: list[str],
            important: bool = False, thread: str | None = None, attachments: list[dict] | None = None) -> None:
        e.append({"who": who, "day": day, "hm": hm, "subject": subject, "body": body.strip(), "category": category,
                  "summary": summary, "tags": tags, "important": important, "thread": thread,
                  "attachments": attachments or []})

    # --- 1. Hợp đồng Đại Phúc -------------------------------------------------------------------------------------
    add("dung", -12, "10:20", "Báo giá chiếu sáng KĐT Đại Phúc Riverside", """
Kính gửi anh Khang,

Em đã gửi báo giá cho Tập đoàn Đại Phúc, gói chiếu sáng khu đô thị Đại Phúc Riverside:
- Đèn đường 100W: 1.400 bộ
- Đèn sân vườn 30W: 480 bộ
- Downlight 9W nhà mẫu và sảnh: 4.800 bộ
- Tủ điều khiển chiếu sáng: trọn gói
- Tổng giá trị: 4,86 tỷ đồng (chưa VAT), biên gộp dự kiến 21,5%.
Khách đang so sánh với 2 nhà cung cấp khác, dự kiến chốt trong 2 tuần.

Trần Quốc Dũng""", "khach_hang",
        "Đã gửi báo giá KĐT Đại Phúc 4,86 tỷ, biên gộp 21,5%, khách so sánh với 2 nhà cung cấp khác.",
        ["dai-phuc", "bao-gia"], False, "daiphuc")
    add("dung", -3, "16:45", "Re: Báo giá chiếu sáng KĐT Đại Phúc Riverside - khách xin giảm thêm 3%", f"""
Anh Khang,

Đại Phúc đã chọn mình ở vòng cuối nhưng xin giảm thêm 3% (khoảng 146 triệu) và muốn ký trước {t.dm(3)}.
- Nếu giảm 3%: giá trị còn 4,71 tỷ, biên gộp từ 21,5% xuống khoảng 19,1%.
- Phương án của em: giảm 2% và tặng gói bảo trì năm đầu (chi phí khoảng 35 triệu), biên gộp giữ quanh 19,2%.
- Khách yêu cầu giao đợt 1 (450 đèn đường và 1.550 downlight) ngày {t.dm(11)}. Em đã nhận lời với khách ngày này.

Xin anh cho ý kiến mức giảm trước 17h ngày {t.dm(1)} để em trả lời khách.

Dũng""", "hop_dong",
        f"Đại Phúc xin giảm thêm 3% (146 triệu), muốn ký trước {t.dm(3)}; Dũng xin CEO duyệt mức giảm trước "
        f"17h {t.dm(1)}. Đã hứa giao đợt 1 ngày {t.dm(11)}.",
        ["dai-phuc", "giam-gia", "can-duyet"], True, "daiphuc",
        [{"name": "Bao-gia-Dai-Phuc-v3.xlsx", "size": 48213, "text":
          "Hạng mục | Số lượng | Đơn giá | Thành tiền\nĐèn đường 100W | 1.400 | 1.850.000 | 2.590.000.000\n"
          "Đèn sân vườn 30W | 480 | 2.450.000 | 1.176.000.000\nDownlight 9W | 4.800 | 165.000 | 792.000.000\n"
          "Tủ điều khiển chiếu sáng | 1 gói | 302.000.000 | 302.000.000\nTổng cộng | | | 4.860.000.000"}])
    add("son", -2, "09:10", "Chip LED Quang Việt giao trễ 6 ngày", f"""
Kính gửi anh Khang, anh Thắng, chị Hương,

Nhà cung cấp Quang Việt vừa báo lô chip LED 5050 (45.000 con, đủ cho 1.400 đèn đường) về trễ 6 ngày do kẹt thông quan: từ {t.dm(2)} lùi sang
{t.dm(8)}.
Ảnh hưởng: kế hoạch đèn đường 100W của xưởng 2, trong đó có đơn Đại Phúc.
Em đang hỏi mua gấp 15.000 con (đủ 450 đèn của đợt 1) từ nhà cung cấp Tân Thịnh, giá cao hơn 8% (chênh khoảng 27 triệu), có hàng sau 3 ngày.
Đề nghị anh duyệt phương án mua bù trước chiều mai.

Cao Văn Sơn - Mua hàng""", "san_xuat",
        f"Chip LED Quang Việt trễ 6 ngày (về {t.dm(8)}), ảnh hưởng đèn đường 100W đơn Đại Phúc; đề xuất mua bù 15.000 "
        "con từ Tân Thịnh, đắt hơn 27 triệu, chờ duyệt.",
        ["chip-led", "quang-viet", "dai-phuc", "can-duyet"], True, "chip")
    add("huong", -1, "15:30", "Re: Chip LED Quang Việt giao trễ 6 ngày - tính lại kế hoạch xưởng 2", f"""
Anh Khang, anh Thắng,

Em tính lại kế hoạch đèn đường 100W cho đơn Đại Phúc:
- Chờ chip Quang Việt: sớm nhất {t.dm(16)} mới xong 450 đèn đường của đợt 1, trễ 5 ngày làm việc so với ngày {t.dm(11)}.
- Mua bù 15.000 chip Tân Thịnh trong 2 ngày tới: kịp {t.dm(11)}, xưởng 2 phải tăng ca 3 tối (khoảng 42 triệu).
Hiện hợp đồng chưa ký nên phòng kế hoạch chưa đưa đơn này vào lệnh sản xuất.

Đặng Thị Hương""", "san_xuat",
        f"Đơn Đại Phúc: chờ chip thì đợt 1 trễ 5 ngày ({t.dm(16)}); mua bù + tăng ca 42 triệu thì kịp {t.dm(11)}.",
        ["dai-phuc", "chip-led", "ke-hoach"], True, "chip")

    # --- 2. SunEye 22W --------------------------------------------------------------------------------------------
    add("han", -4, "11:05", "Hotline: tăng đột biến phản ánh đèn SunEye 22W bị nháy", """
Kính gửi anh Khang, anh Huy,

Trong 3 ngày qua hotline nhận 4 ca đèn tuýp SunEye 22W nháy sau vài giờ sử dụng, tổng 32 bộ, đều thuộc lô L2211, từ 4
nhà phân phối (Hải Đăng, Thành Công, Phú Khánh, Tây Đô). Tháng trước cả dòng này chỉ có 1 ca.
Em đề nghị QA kiểm tra gấp và cho CSKH hướng trả lời khách.

Lý Gia Hân""", "khieu_nai",
        "Hotline nhận 4 ca (32 bộ) đèn SunEye 22W lô L2211 bị nháy trong 3 ngày từ 4 NPP, đề nghị QA kiểm tra gấp.",
        ["suneye-22w", "lo-l2211", "hotline"], True, "suneye")
    add("huy", -1, "10:40", "Kết quả kiểm tra SunEye 22W lô L2211 và đề xuất thu hồi", """
Kính gửi anh Khang,

QA đã mổ 20 mẫu lô L2211:
- Nguyên nhân: tụ nguồn trong driver (nhà cung cấp Minh Phát) không đạt nhiệt độ, 14/20 mẫu hỏng sau 6 giờ chạy ở 60°C.
- Phạm vi: lô 2.800 bộ, đã xuất 1.850 bộ. Khách báo lỗi 38 bộ (2,1%). Dự báo tỷ lệ lỗi có thể lên 12-15% sau 3 tháng.
- Đề xuất: ngừng bán 1.200 bộ còn trong kho nhà phân phối và thu hồi về đổi driver. Chi phí khoảng 186 triệu, trong
  đó Minh Phát đã nhận bồi hoàn 60% (khoảng 112 triệu).
- 950 bộ còn tại kho công ty đã khoá, không xuất.
Nếu không thu hồi, chi phí bảo hành ước tính 310 triệu và ảnh hưởng uy tín dòng SunEye.

Xin anh duyệt thu hồi trong hôm nay hoặc ngày mai.

Ngô Quang Huy - QA""", "chat_luong",
        "SunEye 22W lô L2211 lỗi tụ nguồn Minh Phát; QA xin CEO duyệt thu hồi 1.200 bộ ở NPP, chi phí 186 triệu "
        "(NCC bồi hoàn 60%), không thu hồi thì bảo hành khoảng 310 triệu.",
        ["suneye-22w", "lo-l2211", "thu-hoi", "can-duyet"], True, "suneye",
        [{"name": "Bien-ban-kiem-tra-L2211.pdf", "size": 182340, "text":
          "BIÊN BẢN KIỂM TRA LÔ L2211\nSố mẫu: 20. Điều kiện: 60°C, 6 giờ.\nKết quả: 14 mẫu tụ C5 phồng, đèn nháy. "
          "6 mẫu đạt.\nKết luận: tụ C5 (105°C ghi trên thân) thực tế không đạt. Đề nghị thay driver toàn bộ lô."}])

    # --- 3. Công nợ Thành Công ------------------------------------------------------------------------------------
    add("phuong", -5, "09:30", "Công nợ quá hạn: NPP Thành Công 1,27 tỷ, đã 63 ngày", """
Kính gửi anh Khang, anh Dũng,

Tổng công nợ quá hạn toàn công ty: 2,94 tỷ, trong đó:
- NPP Thành Công (Đà Nẵng): 1,27 tỷ, quá hạn 63 ngày, vượt hạn mức 270 triệu.
- NPP Phú Khánh: 640 triệu, quá hạn 21 ngày.
- NPP Tây Đô: 415 triệu, quá hạn 12 ngày.
- Bốn khách còn lại (Đồng Khởi, Quảng Thịnh, Bình An, Kinh Bắc): 615 triệu, đều dưới 10 ngày.
Theo quy định, quá 60 ngày phải ngừng xuất hàng. Em xin ý kiến anh với NPP Thành Công.

Đỗ Minh Phương""", "cong_no",
        "Công nợ quá hạn 2,94 tỷ; riêng NPP Thành Công 1,27 tỷ quá 63 ngày, vượt hạn mức, xin ý kiến ngừng xuất hàng.",
        ["cong-no", "npp-thanh-cong", "can-duyet"], True, "congno",
        [{"name": "Cong-no-qua-han.xlsx", "size": 22110, "text":
          "Khách | Nợ quá hạn | Số ngày\nNPP Thành Công | 1.270.000.000 | 63\nNPP Phú Khánh | 640.000.000 | 21\n"
          "NPP Tây Đô | 415.000.000 | 12\nNPP Đồng Khởi | 230.000.000 | 6\nNPP Quảng Thịnh | 185.000.000 | 8\n"
          "NPP Bình An | 120.000.000 | 4\nNPP Kinh Bắc | 80.000.000 | 3\nTổng | 2.940.000.000 |"}])
    add("long", -2, "17:20", "Re: Công nợ quá hạn: NPP Thành Công - xin thêm 10 ngày", f"""
Anh Khang, chị Phương,

Em vừa gặp anh Tài (chủ NPP Thành Công). Họ đang kẹt vốn vì tồn kho đèn trang trí, cam kết trả 400 triệu trước
{t.dm(2)} và phần còn lại chia 2 đợt trong tháng tới.
Nếu mình khoá đơn ngay, họ có thể chuyển sang lấy hàng của đối thủ Hoàng Quang (đang chào chiết khấu 38%, cao hơn
mình 5%).
Em xin anh cho xuất đơn đang chờ 180 triệu và gia hạn 10 ngày.

Phạm Văn Long""", "cong_no",
        f"NPP Thành Công hứa trả 400 triệu trước {t.dm(2)}; Long xin vẫn xuất đơn 180 triệu và gia hạn 10 ngày vì sợ "
        "mất khách vào tay Hoàng Quang.",
        ["cong-no", "npp-thanh-cong", "can-duyet"], True, "congno")

    # --- 4. Doanh số vùng -----------------------------------------------------------------------------------------
    add("mai", -3, "14:10", "Đã ký chuỗi điện máy Sao Mai: 62 cửa hàng, 2,1 tỷ", """
Kính gửi anh Khang,

Em báo tin vui: chuỗi điện máy Sao Mai đã ký hợp đồng thay đèn cho 62 cửa hàng miền Nam, giá trị 2,1 tỷ, giao rải
trong 6 tuần, tạm ứng 30% (630 triệu) đã về tài khoản hôm nay.
Họ muốn bàn tiếp hợp đồng khung cả năm, em xin lịch anh gặp giám đốc Sao Mai trong tuần tới.

Huỳnh Ngọc Mai""", "hop_dong",
        "Miền Nam ký hợp đồng 2,1 tỷ với chuỗi Sao Mai (62 cửa hàng), đã nhận tạm ứng 630 triệu; xin lịch CEO gặp bàn "
        "hợp đồng khung.",
        ["sao-mai", "mien-nam", "hop-dong"], True, "saomai")
    add("dung", -1, "17:55", "Phân tích doanh số miền Trung giảm", f"""
Anh Khang,

4 tuần gần đây doanh số miền Trung giảm {drop} so với 4 tuần trước đó. Nguyên nhân em tổng hợp:
1. NPP Thành Công (chiếm 28% doanh số vùng) giảm lấy hàng vì kẹt công nợ.
2. Hoàng Quang tung chiết khấu 38% ở Đà Nẵng và Quảng Nam.
3. Hai nhân viên thị trường nghỉ việc, chưa tuyển bù.
Đề xuất: mở thêm 2 NPP cấp 2 ở Quảng Nam, Bình Định; chương trình thưởng 2% cho đơn trên 100 triệu trong 30 ngày
(ngân sách 90 triệu). Em trình bày chi tiết ở họp giao ban.

Dũng""", "bao_cao_tuan",
        f"Miền Trung giảm {drop} do NPP Thành Công kẹt nợ, đối thủ Hoàng Quang chiết khấu 38%, thiếu 2 nhân viên; đề "
        "xuất mở 2 NPP cấp 2 và thưởng 2% (90 triệu).",
        ["mien-trung", "doanh-so", "hoang-quang"], True, "mientrung")

    # --- 5. Dòng tiền, ngân hàng ----------------------------------------------------------------------------------
    add("lananh", -1, "11:15", "Kế hoạch dòng tiền và hồ sơ gia hạn hạn mức 15 tỷ", f"""
Kính gửi anh Khang,

1. Dòng tiền từ nay tới {t.dm(4)}:
- Tiền mặt và tiền gửi hiện có: 6,4 tỷ
- Dự thu: 6,1 tỷ (trong đó 400 triệu của NPP Thành Công chưa chắc)
- Phải chi: 10 tỷ (nhà cung cấp 6,9 tỷ; lương thưởng 2,3 tỷ; thuế 0,8 tỷ)
- Dự kiến ngày {t.dm(4)} còn 2,5 tỷ, dưới mức an toàn 3 tỷ.
Em đề xuất giãn 700 triệu của Minh Phát thêm hai tuần (đang có tranh chấp chất lượng tụ).
2. Hạn mức tín dụng 15 tỷ tại ngân hàng hết hạn ngày {t.dm(9)}. Hồ sơ gia hạn cần chữ ký anh trước {t.dm(4)}.

Nguyễn Thị Lan Anh""", "tai_chinh",
        f"Tiền mặt dự kiến ngày {t.dm(4)} còn 2,5 tỷ, dưới mức an toàn 3 tỷ; đề xuất giãn 700 triệu cho Minh Phát. Hồ sơ gia "
        f"hạn hạn mức 15 tỷ cần CEO ký trước {t.dm(4)}.",
        ["dong-tien", "ngan-hang", "can-duyet"], True, "dongtien",
        [{"name": "Ke-hoach-dong-tien.xlsx", "size": 31877, "text":
          "Khoản | Số tiền (tỷ)\nĐầu kỳ | 6,4\nThu | 6,1\nNhà cung cấp | -6,9\nLương thưởng | -2,3\nThuế | -0,8\nCuối kỳ | 2,5"}])

    # --- Các việc khác --------------------------------------------------------------------------------------------
    add("linh", -2, "10:05", "Xin duyệt ngân sách gian hàng Triển lãm Chiếu sáng", f"""
Kính gửi anh Khang,

Phòng Marketing xin duyệt 420 triệu cho gian hàng 72m2 tại Triển lãm Chiếu sáng: thuê mặt bằng 210 triệu, thi công 130
triệu, quà và in ấn 45 triệu, nhân sự 35 triệu. Năm ngoái chi 380 triệu, thu về 214 khách hàng tiềm năng và 5 hợp đồng
(1,9 tỷ). Ban tổ chức giữ chỗ đến {t.dm(5)}.

Trịnh Thuỳ Linh""", "de_xuat",
        f"Marketing xin duyệt 420 triệu làm gian hàng triển lãm, giữ chỗ đến {t.dm(5)}; năm ngoái chi 380 triệu, về 5 "
        "hợp đồng 1,9 tỷ.", ["trien-lam", "ngan-sach", "can-duyet"], True)
    add("bich", -1, "08:50", "Nhân sự: tổ trưởng chuyền 2 xin nghỉ, thiếu 12 công nhân", f"""
Kính gửi anh Khang,

- Anh Lâm (tổ trưởng chuyền 2, xưởng 2) nộp đơn nghỉ, ngày làm việc cuối {t.dm(10)}. Lý do: công ty khác trả cao hơn
  15%. Anh Thắng đề nghị giữ lại vì xưởng 2 sắp chạy đơn lớn.
- Xưởng 2 đang thiếu 12 công nhân, đã tuyển được 5, dự kiến đủ sau 3 tuần.
- Đề xuất: tăng phụ cấp tổ trưởng 2 triệu/tháng (áp dụng 6 tổ trưởng, 144 triệu/năm).

Phan Thị Ngọc Bích""", "nhan_su",
        "Tổ trưởng chuyền 2 xưởng 2 xin nghỉ vì lương, xưởng thiếu 12 công nhân; đề xuất tăng phụ cấp tổ trưởng 144 "
        "triệu/năm.", ["nhan-su", "xuong-2", "can-duyet"], True)
    add("tung", -4, "15:40", "Tiến độ đèn đường thông minh SunRoad", """
Anh Khang,

- Mẫu SunRoad 100W (điều khiển qua LoRa) đã chạy thử 30 ngày ổn định, tiết kiệm 34% điện so với đèn thường.
- Đang chờ chứng nhận hợp quy, dự kiến 3 tuần nữa.
- Khách Đại Phúc quan tâm dùng thử 50 bộ ở giai đoạn 2.

Bùi Thanh Tùng""", "ky_thuat",
        "Đèn đường thông minh SunRoad chạy thử 30 ngày ổn, tiết kiệm 34% điện, chờ hợp quy 3 tuần; Đại Phúc muốn thử "
        "50 bộ.", ["sunroad", "rd", "dai-phuc"])
    add("nam", -2, "16:20", "Tồn kho cuối tuần: đèn trang trí tồn cao", """
Kính gửi anh Khang,

- Tồn kho thành phẩm: 38.400 bộ, trị giá 11,2 tỷ (tăng 6% so với tháng trước).
- Đèn trang trí tồn 9.600 bộ (2,8 tỷ), trên 90 ngày. Đề nghị kinh doanh có chương trình xả hàng.
- Kho đã khoá 950 bộ SunEye 22W lô L2211 theo yêu cầu của QA.

Hoàng Văn Nam""", "kho_van",
        "Tồn kho 11,2 tỷ, riêng đèn trang trí 2,8 tỷ tồn trên 90 ngày; đã khoá 950 bộ SunEye lô L2211.",
        ["ton-kho", "den-trang-tri", "suneye-22w"])
    add("thang", 0, "08:25", "Xưởng 2 đề nghị chốt phương án chip trước 15h hôm nay", f"""
Kính gửi anh Khang,

Để kịp giao đợt 1 cho Đại Phúc ngày {t.dm(11)}, em cần chốt mua bù chip Tân Thịnh trước 15h hôm nay để họ xuất kho.
Nếu chốt được, tối mai xưởng 2 bắt đầu tăng ca 3 tối. Nhân lực đang thiếu nên em xin mượn 6 người của xưởng 1.

Vũ Đức Thắng""", "san_xuat",
        "Quản đốc xin chốt mua bù chip Tân Thịnh trước 15h hôm nay để kịp đơn Đại Phúc, xin mượn 6 người của xưởng 1 trong 3 tối.",
        ["dai-phuc", "chip-led", "xuong-2", "can-duyet"], True, "chip")
    add("ha", 0, "09:05", "Miền Bắc: NPP Hải Đăng đặt 420 triệu, hỏi về SunEye", """
Anh Khang, anh Dũng,

- NPP Hải Đăng vừa đặt đơn 420 triệu (downlight và panel), giao trong tuần.
- Họ hỏi hướng xử lý 260 bộ SunEye 22W lô L2211 còn trong kho, khách lẻ đã trả lại 9 bộ. Em cần câu trả lời chính
  thức của công ty trước chiều nay.

Lê Thị Thu Hà""", "khach_hang",
        "NPP Hải Đăng đặt 420 triệu; đang chờ công ty trả lời chính thức về 260 bộ SunEye lô L2211 trong chiều nay.",
        ["hai-dang", "mien-bac", "suneye-22w"], True)
    # --- Khách hàng và nhà cung cấp khác: việc thường ngày --------------------------------------------------------
    add("mai", -10, "15:20", "NPP Gia Định đặt 1,35 tỷ, xin giao hai đợt", f"""
Anh Khang, anh Dũng,

NPP Gia Định chốt đơn 1,35 tỷ: 3.200 downlight 9W, 640 panel 600x600, 850 tuýp LED 18W và ổ cắm, phụ kiện.
- Đợt 1 giao trong tuần này, đợt 2 ngày {t.dm(3)}.
- Khách trả 1,15 tỷ ngày {t.dm(1)}, phần còn lại sau đợt 2 bảy ngày.
Đây là đơn lớn nhất của họ trong quý.

Huỳnh Ngọc Mai""", "khach_hang", f"NPP Gia Định đặt 1,35 tỷ, giao hai đợt, hẹn trả 1,15 tỷ ngày {t.dm(1)}.", ["gia-dinh", "mien-nam", "don-hang"])
    add("ha", -9, "10:50", "NPP Kinh Bắc trúng gói chiếu sáng 14 trường học", """
Anh Dũng, cc anh Khang,

NPP Kinh Bắc vừa trúng gói thay đèn lớp học cho 14 trường ở Bắc Ninh, phần đèn của mình 320 triệu (1.900 tuýp LED chống
loá). Họ cần giấy chứng nhận chất lượng và ảnh công trình tương tự, em đã gửi trong ngày.

Lê Thị Thu Hà""", "khach_hang", "NPP Kinh Bắc trúng gói thay đèn 14 trường học, phần hàng của công ty 320 triệu.", ["kinh-bac", "mien-bac"])
    add("long", -8, "16:35", "Tây Nguyên ổn định, NPP Ban Mê hỏi đèn năng lượng mặt trời", """
Anh Dũng,

- NPP Ban Mê giữ mức nhập khoảng 830 triệu mỗi tháng, trả tiền đúng hẹn.
- Họ hỏi đèn đường năng lượng mặt trời cho các xã ở Đắk Lắk, cần khoảng 200 bộ thử. Em nhờ anh Tùng báo cấu hình.
- NPP Hương Giang ở Huế muốn đổi bảng hiệu cửa hàng, chi phí 18 triệu, em đã báo Marketing.

Phạm Văn Long""", "khach_hang", "NPP Ban Mê nhập đều 830 triệu mỗi tháng, hỏi 200 bộ đèn đường năng lượng mặt trời; Hương Giang xin đổi bảng hiệu.",
        ["ban-me", "huong-giang", "mien-trung"])
    add("dung", -7, "11:40", "Khách sạn Biển Ngọc nghiệm thu, hẹn thanh toán đợt 2", f"""
Anh Khang,

Khách sạn Biển Ngọc (Nha Trang) đã nghiệm thu phần sảnh và hành lang, chỉ nhắc 6 bộ phụ kiện treo trần giao thiếu, kho đã
gửi bù. Họ thanh toán đợt 2 là 480 triệu ngày {t.dm(4)}, còn giữ lại 5% bảo hành.

Trần Quốc Dũng""", "khach_hang", f"Khách sạn Biển Ngọc đã nghiệm thu, thanh toán đợt 2 480 triệu ngày {t.dm(4)}.", ["bien-ngoc", "du-an"])
    add("long", -6, "17:10", "NPP Quảng Thịnh giảm nhập, đã lấy thử hàng Hoàng Quang", """
Anh Dũng, cc anh Khang,

NPP Quảng Thịnh (Quảng Nam) tháng này nhập 460 triệu, tháng trước 640 triệu. Họ nhận 40 thùng hàng thử của Hoàng Quang với
chiết khấu 38% và được tặng kệ trưng bày. Chủ NPP nói vẫn muốn bán hàng mình vì ít bảo hành, nhưng cần giá tốt hơn ở dòng tuýp.
Em đề nghị hỗ trợ kệ trưng bày trước, chưa giảm giá.

Phạm Văn Long""", "thi_truong", "NPP Quảng Thịnh giảm nhập từ 640 xuống 460 triệu vì lấy thử hàng Hoàng Quang; Long đề nghị hỗ trợ kệ, chưa giảm giá.",
        ["quang-thinh", "hoang-quang", "mien-trung"])
    add("son", -6, "09:25", "Nhôm Đông Sơn báo tăng giá 4% từ tháng sau", """
Kính gửi anh Khang,

Nhôm Đông Sơn báo tăng 4% giá nhôm đùn từ đầu tháng sau, làm chi phí tăng khoảng 75 triệu mỗi tháng. Em đã thoả thuận giữ giá
cũ cho 60 tấn nếu mình thanh toán đúng hẹn kỳ này, đủ dùng khoảng 7 tuần. Em lấy thêm hai báo giá khác để so sánh.

Cao Văn Sơn""", "san_xuat", "Nhôm Đông Sơn tăng giá 4% từ tháng sau (thêm 75 triệu mỗi tháng); Sơn giữ được giá cũ cho 60 tấn nếu trả đúng hẹn.",
        ["dong-son", "vat-tu"])
    add("ha", -5, "14:45", "NPP An Khánh mở kho mới ở Hà Nội, xin nâng hạn mức", """
Anh Dũng, chị Phương,

NPP An Khánh mở kho 600m2 ở Gia Lâm, dự kiến nhập thêm 15-20% từ tháng sau và xin nâng hạn mức nợ từ 1,5 tỷ lên 2 tỷ. Họ chưa
trễ hẹn lần nào trong 12 tháng. Em và chị Phương đang rà lại, tuần tới trình anh Khang.

Lê Thị Thu Hà""", "khach_hang", "NPP An Khánh mở kho mới, xin nâng hạn mức nợ từ 1,5 lên 2 tỷ; Hà và Phương đang rà, tuần tới trình CEO.",
        ["an-khanh", "mien-bac", "cong-no"])
    add("mai", -4, "10:15", "Miền Nam: NPP Đồng Khởi và NPP Cửu Long", """
Anh Dũng,

- NPP Đồng Khởi (Đồng Nai) trễ 230 triệu mới 6 ngày do đổi kế toán, hẹn trả cùng kỳ tới.
- NPP Cửu Long (Cần Thơ) nhận 12 kệ trưng bày, doanh số downlight tăng 22% so với tháng trước.
- Khu dân cư Phú Hoà (Bình Dương) đã thay đèn đường bị vào nước, khách hài lòng, hỏi thêm 80 bộ cho giai đoạn 2.

Huỳnh Ngọc Mai""", "khach_hang", "Đồng Khởi trễ 230 triệu 6 ngày do đổi kế toán; Cửu Long tăng 22% downlight; Khu dân cư Phú Hoà hỏi thêm 80 đèn đường.",
        ["dong-khoi", "cuu-long", "phu-hoa", "mien-nam"])
    add("phuong", -3, "15:30", "Lịch thu tiền các khách tới hạn", f"""
Kính gửi anh Khang, anh Dũng,

Lịch thu từ nay tới {t.dm(4)}, tổng 6,1 tỷ:
- {t.dm(1)}: NPP Gia Định 1,15 tỷ; NPP Cửu Long 550 triệu
- {t.dm(2)}: NPP An Khánh 800 triệu; NPP Thành Công 400 triệu (mới hứa miệng, chưa chắc)
- {t.dm(3)}: NPP Đồng Khởi 900 triệu; NPP Kinh Bắc 700 triệu
- {t.dm(4)}: NPP Ban Mê 520 triệu; Khách sạn Biển Ngọc 480 triệu; các đại lý khác 600 triệu

Đỗ Minh Phương""", "cong_no", f"Lịch thu tới {t.dm(4)} tổng 6,1 tỷ từ 9 khách; riêng 400 triệu của NPP Thành Công chưa chắc.",
        ["cong-no", "thu-tien"], False, None,
        [{"name": "Lich-thu-tien.xlsx", "size": 19422, "text":
          "Ngày | Khách | Số tiền\n" + "\n".join(f"{t.dm(d)} | {who} | {amount}" for d, who, amount in (
              (1, "NPP Gia Định", "1.150.000.000"), (1, "NPP Cửu Long", "550.000.000"), (2, "NPP An Khánh", "800.000.000"),
              (2, "NPP Thành Công", "400.000.000"), (3, "NPP Đồng Khởi", "900.000.000"), (3, "NPP Kinh Bắc", "700.000.000"),
              (4, "NPP Ban Mê", "520.000.000"), (4, "Khách sạn Biển Ngọc", "480.000.000"), (4, "Các đại lý khác", "600.000.000")))}])
    return e


def pending_emails(t: Timeline) -> list[dict]:
    """Email mới tới, chưa lọc — để demo AI lọc email."""
    return [
        {"sender": "khuyenmai@vanphongpham.example", "name": "Văn phòng phẩm Hồng Hà Shop", "day": 0, "hm": "07:12",
         "subject": "Giảm 30% giấy in, bút, sổ tay trong tuần này", "body":
         "Kính gửi quý khách hàng, chương trình khuyến mãi lớn nhất năm. Giảm 30% toàn bộ giấy in, bút, sổ tay. "
         "Bấm vào liên kết để đặt hàng."},
        {"sender": "an.tran@daiphuc.example", "name": "Trần Bình An (Đại Phúc)", "day": 0, "hm": "09:35",
         "subject": "Đề nghị xác nhận lịch ký và tiến độ giao đợt 1", "body":
         f"Kính gửi anh Dũng, anh Khang,\n\nBan dự án Đại Phúc Riverside dự kiến ký hợp đồng sáng {t.dm(3)}. Đề nghị quý "
         f"công ty xác nhận: (1) mức giá cuối cùng, (2) cam kết giao đợt 1 (450 đèn đường, 1.550 downlight) ngày {t.dm(11)}, phạt chậm 0,2% giá "
         "trị đợt cho mỗi ngày trễ.\nMong nhận phản hồi trước 17h ngày mai.\n\nTrần Bình An - Trưởng ban vật tư"},
        {"sender": "noreply@hoadondientu.example", "name": "Hoá đơn điện tử", "day": 0, "hm": "06:40",
         "subject": "Thông báo phát hành hoá đơn tiền điện", "body":
         "Hoá đơn tiền điện nhà máy tháng này: 412.560.000 đồng, hạn thanh toán trong 7 ngày."},
    ]


def zalo(t: Timeline) -> list[dict]:
    """[{conv, who, day, hm, text, category, summary, tags, important}] theo thứ tự thời gian trong từng nhóm."""
    z: list[dict] = []

    def say(conv: str, who: str, day: int, hm: str, text: str, category: str = "khac", summary: str | None = None,
            tags: list[str] | None = None, important: bool = False, key: str | None = None) -> None:
        z.append({"conv": conv, "who": who, "day": day, "hm": hm, "text": text, "category": category,
                  "summary": summary or text[:160], "tags": tags or [], "important": important, "key": key})

    say(GROUP_BLD, "ceo", -5, "08:10", "Chào cả nhà. Tuần này mọi người tập trung 3 việc: chốt Đại Phúc, xử lý công nợ "
        "quá hạn và ổn định chất lượng SunEye.", "chi_dao", "CEO nêu 3 trọng tâm tuần: chốt Đại Phúc, công nợ quá hạn, "
        "chất lượng SunEye.", ["chi-dao"], True)
    say(GROUP_BLD, "dung", -5, "08:14", "Dạ em nhận ạ, bên em bám Đại Phúc hằng ngày.")
    say(GROUP_BLD, "ceo", -3, "17:40", "Lan Anh chuẩn bị giúp anh kế hoạch dòng tiền 4 tuần tới, gửi trước họp giao ban "
        "nhé.", "chi_dao", "CEO giao Lan Anh làm kế hoạch dòng tiền 4 tuần, gửi trước họp giao ban.", ["dong-tien"], True,
        key="cashflow")
    say(GROUP_BLD, "lananh", -3, "17:45", "Dạ vâng anh, em gửi trong tuần này ạ.")
    say(GROUP_BLD, "huy", -1, "10:52", "Em đã gửi email kết quả kiểm tra lô L2211. Lỗi do tụ của Minh Phát. Xin anh Khang "
        "duyệt thu hồi 1.200 bộ ở các NPP, càng sớm càng đỡ tốn ạ.", "chat_luong", "Huy (QA) xin CEO duyệt thu hồi 1.200 "
        "bộ SunEye lô L2211 ở NPP.", ["suneye-22w", "thu-hoi", "can-duyet"], True, key="recall")
    say(GROUP_BLD, "dung", -1, "11:03", "Em ủng hộ thu hồi. NPP hỏi liên tục, để lâu ảnh hưởng cả dòng SunEye.",
        "chat_luong", "Dũng ủng hộ thu hồi SunEye vì NPP hỏi liên tục.", ["suneye-22w"])
    say(GROUP_BLD, "thang", 0, "08:40", "Anh Khang ơi, chip cho đơn Đại Phúc cần chốt trước 15h hôm nay ạ. Em gửi mail rồi.",
        "san_xuat", "Thắng nhắc CEO chốt mua bù chip cho đơn Đại Phúc trước 15h hôm nay.", ["dai-phuc", "chip-led",
                                                                                          "can-duyet"], True)
    say(GROUP_BLD, "bich", 0, "09:10", f"Cả nhà lưu ý: sáng {t.dm(1)} họp giao ban 8h30 tại phòng họp tầng 3, các trưởng bộ "
        "phận gửi slide trước 17h hôm nay nhé.", "lich_hop", f"Giao ban 8h30 ngày {t.dm(1)}, phòng họp tầng 3, slide gửi trước 17h hôm nay.",
        ["giao-ban"])

    say(GROUP_KD, "mai", -10, "15:32", "NPP Gia Định vừa chốt đơn 1,35 tỷ cả nhà ơi, giao hai đợt.", "khach_hang",
        "NPP Gia Định chốt đơn 1,35 tỷ, giao hai đợt.", ["gia-dinh", "mien-nam"])
    say(GROUP_KD, "ha", -9, "10:58", "Kinh Bắc trúng gói 14 trường học rồi ạ, phần đèn của mình 320 triệu.", "khach_hang",
        "NPP Kinh Bắc trúng gói 14 trường học, phần đèn 320 triệu.", ["kinh-bac", "mien-bac"])
    say(GROUP_KD, "dung", -9, "11:02", "Tốt quá. Hà gửi ảnh công trình qua cho Linh làm bài nhé.")
    say(GROUP_KD, "long", -7, "16:20", "Hương Giang hỏi khi nào có catalogue SunRoad để giới thiệu cho dự án ở Huế.", "khach_hang",
        "NPP Hương Giang hỏi catalogue SunRoad cho dự án ở Huế.", ["huong-giang", "sunroad"])
    say(GROUP_KD, "linh", -7, "16:31", "Chiều mai em gửi bản điện tử, bản in đầu tuần sau có ạ.")
    say(GROUP_KD, "mai", -5, "09:50", "Chuỗi Nhà Xanh muốn thử 5 cửa hàng đầu, em đang làm báo giá khoảng 380 triệu mỗi tháng.", "khach_hang",
        "Chuỗi Nhà Xanh muốn thử 5 cửa hàng, dự kiến 380 triệu mỗi tháng.", ["nha-xanh", "mien-nam"])
    say(GROUP_KD, "mai", -3, "14:20", "Sao Mai đã ký rồi cả nhà ơi, 62 cửa hàng, 2,1 tỷ. Tạm ứng 630 triệu về rồi ạ.",
        "hop_dong", "Miền Nam ký chuỗi Sao Mai 62 cửa hàng, 2,1 tỷ, tạm ứng 630 triệu đã về.", ["sao-mai", "mien-nam"], True)
    say(GROUP_KD, "dung", -3, "14:22", "Tuyệt vời Mai ơi. Miền Trung cố lên nhé Long.")
    say(GROUP_KD, "long", -2, "09:15", "Hoàng Quang đang chào chiết khấu 38% ở Đà Nẵng và Quảng Nam, tặng thêm kệ trưng "
        "bày. Quảng Thịnh và một đại lý nhỏ đã lấy thử hàng họ.", "thi_truong", "Đối thủ Hoàng Quang chiết khấu 38% tại Đà Nẵng, "
        "Quảng Nam; NPP Quảng Thịnh và một đại lý đã lấy thử hàng.", ["hoang-quang", "mien-trung"], True)
    say(GROUP_KD, "dung", -2, "09:30", "Long gửi anh bảng so sánh giá với Hoàng Quang trước chiều mai nhé, anh cần để làm "
        "việc với anh Khang.", "chi_dao", "Dũng giao Long gửi bảng so sánh giá với Hoàng Quang.", ["hoang-quang"],
        key="pricecompare")
    say(GROUP_KD, "long", -2, "09:33", "Dạ vâng anh.")
    say(GROUP_KD, "dung", -1, "16:05", "Đại Phúc vừa gọi, họ muốn chốt mức giảm trong ngày mai, chậm là họ mời lại bên thứ "
        "hai. Hà hỗ trợ anh hồ sơ năng lực nhé.", "khach_hang", "Đại Phúc muốn chốt mức giảm trong ngày mai, chậm thì họ "
        "mời lại nhà cung cấp thứ hai.", ["dai-phuc"], True)
    say(GROUP_KD, "ha", 0, "08:55", "Hải Đăng đặt 420 triệu nhưng họ bực vụ SunEye, em cần câu trả lời chính thức trước "
        "chiều nay ạ.", "khach_hang", "NPP Hải Đăng đặt 420 triệu nhưng chờ trả lời chính thức vụ SunEye trong chiều nay.",
        ["hai-dang", "suneye-22w"], True)

    say(GROUP_SX, "son", -2, "09:00", "Quang Việt báo chip 5050 trễ 6 ngày do thông quan. Em đang tìm nguồn bù.", "san_xuat",
        "Chip 5050 của Quang Việt trễ 6 ngày do thông quan.", ["chip-led", "quang-viet"], True)
    say(GROUP_SX, "thang", -2, "09:06", "Vậy đèn đường 100W đứng máy mất. Đơn Đại Phúc hứa khách ngày nào em?")
    say(GROUP_SX, "huong", -2, "09:12", f"Bên kinh doanh nói đã hứa {t.dm(11)}. Chờ chip Quang Việt thì không kịp anh ạ.",
        "san_xuat", f"Kinh doanh đã hứa giao đợt 1 Đại Phúc {t.dm(11)}, chờ chip Quang Việt thì không kịp.", ["dai-phuc",
                                                                                                         "chip-led"], True)
    say(GROUP_SX, "thang", -1, "07:50", "Máy hàn số 3 xưởng 1 dừng 2 tiếng, đã sửa xong lúc 10h. Sản lượng hôm nay hụt "
        "khoảng 180 bộ.", "san_xuat", "Máy hàn số 3 xưởng 1 dừng 2 tiếng, hụt khoảng 180 bộ.", ["xuong-1", "su-co-may"])
    say(GROUP_SX, "nam", -1, "14:30", "Kho đã khoá 950 bộ L2211, dán tem đỏ khu C. Ai cần xuất phải có chữ ký anh Huy.",
        "kho_van", "Kho khoá 950 bộ SunEye lô L2211, xuất phải có chữ ký QA.", ["suneye-22w", "kho"])
    say(GROUP_SX, "son", 0, "08:15", "Tân Thịnh giữ 15.000 chip cho mình đến 15h hôm nay, sau đó họ bán cho bên khác.",
        "san_xuat", "Tân Thịnh chỉ giữ 15.000 chip đến 15h hôm nay.", ["chip-led", "tan-thinh"], True)

    say(GROUP_KT, "phuong", -5, "09:35", "Thành Công quá hạn 63 ngày, 1,27 tỷ. Theo quy định em phải khoá đơn, anh Long xem "
        "giúp em.", "cong_no", "Kế toán báo NPP Thành Công quá hạn 63 ngày 1,27 tỷ, phải khoá đơn theo quy định.",
        ["cong-no", "npp-thanh-cong"], True)
    say(GROUP_KT, "long", -5, "09:41", "Chị cho em vài ngày, em đang làm việc với họ.")
    say(GROUP_KT, "phuong", -4, "15:05", "An Khánh vừa chuyển 640 triệu, đúng hẹn ạ.", "cong_no", "NPP An Khánh chuyển 640 triệu đúng hẹn.",
        ["an-khanh", "thu-tien"])
    say(GROUP_KT, "mai", -4, "15:12", "Đồng Khởi đổi kế toán nên trễ 230 triệu, họ hẹn trả gộp kỳ tới chị nhé.", "cong_no",
        "NPP Đồng Khởi trễ 230 triệu do đổi kế toán, hẹn trả gộp kỳ tới.", ["dong-khoi", "cong-no"])
    say(GROUP_KT, "phuong", -2, "10:20", "Em gửi lịch thu trong mail rồi. Anh Long, chị Hà, chị Mai nhắc khách trước hẹn một ngày giúp em.",
        "cong_no", "Phương nhờ ba vùng nhắc khách trước hẹn trả tiền một ngày.", ["thu-tien"])
    say(GROUP_KT, "phuong", -1, "16:30", f"Tới giờ vẫn chưa thấy Thành Công chuyển khoản. Hẹn {t.dm(2)} là 400 triệu đúng "
        "không anh Long?", "cong_no", f"NPP Thành Công chưa chuyển tiền; hẹn trả 400 triệu ngày {t.dm(2)}.",
        ["cong-no", "npp-thanh-cong"])
    say(GROUP_KT, "long", -1, "16:41", "Đúng rồi chị, họ cam kết miệng, em đang xin văn bản.", "cong_no",
        "Cam kết trả nợ của Thành Công mới là lời nói, Long đang xin văn bản.", ["cong-no", "npp-thanh-cong"], True)

    say("Trợ lý CEO", "dung", -1, "09:20", "Trợ lý ơi, hôm qua ai chưa nộp báo cáo vậy?")
    return z


# Ca Hotline: (người báo, sản phẩm, vấn đề, ngày, giờ, phản hồi sau N giờ | None, nguyên nhân, bộ phận, đã đóng)
HOTLINE = [
    ("Lý Gia Hân", "SunEye 22W", "NPP Hải Đăng báo 4 đèn nháy sau 3 giờ sử dụng, lô L2211", -6, "09:15", 5, None,
     "Chất lượng", False),
    ("Lý Gia Hân", "SunEye 22W", "Đại lý ở Đà Nẵng (NPP Thành Công) báo 7 đèn nháy, lô L2211", -5, "10:30", 3, None,
     "Chất lượng", False),
    ("Huỳnh Ngọc Mai", "SunEye 22W", "NPP Tây Đô trả lại 12 bộ bị nháy, lô L2211", -4, "08:20", 20, None, "Chất lượng",
     False),
    ("Lý Gia Hân", "SunEye 22W", "NPP Phú Khánh báo 9 bộ nháy, khách đòi hoàn tiền, lô L2211", -4, "08:50", 6, None,
     "Chất lượng", False),
    ("Lê Thị Thu Hà", "SunEye 22W", "Trường học ở Hải Phòng báo 6 đèn lớp học nháy, lô L2211", -2, "15:20", 2,
     "Tụ nguồn driver Minh Phát không đạt nhiệt độ", "Chất lượng", False),
    ("Lý Gia Hân", "SunEye 22W", "Khách lẻ trả 9 bộ tại NPP Hải Đăng, lô L2211", 0, "08:30", None, None, "Chất lượng", False),
    ("Phạm Văn Long", "Panel 600x600 40W", "Giao thiếu 6 bộ phụ kiện treo trần cho Khách sạn Biển Ngọc", -8, "11:00", 1,
     "Kho đóng thiếu", "Kho vận", True),
    ("Lý Gia Hân", "Downlight 9W", "Khách phản ánh ánh sáng lệch màu giữa 2 thùng", -7, "16:10", 26, "Trộn 2 lô chip "
     "khác bin màu", "Sản xuất", True),
    ("Huỳnh Ngọc Mai", "Đèn đường 100W", "Một đèn vào nước sau mưa lớn, Khu dân cư Phú Hoà", -3, "09:40", 4,
     "Gioăng lắp lệch", "Kỹ thuật", False),
]


def tasks(t: Timeline) -> list[dict]:
    """Việc đang theo dõi: created = (ngày, giờ) tạo; events = [(ngày, giờ, trạng thái | None, ghi chú)]."""
    return [
        {"type": "sep_can_lam", "assignee": CEO, "title": "Duyệt mức giảm giá hợp đồng Đại Phúc (khách xin 3%)", "priority": "high",
         "detail": "Dũng đề xuất giảm 2% + gói bảo trì năm đầu, biên gộp quanh 19,2%.", "due": (1, "17:00"),
         "assigner": "Trần Quốc Dũng", "created": (-3, "17:00"), "email": "khách xin giảm thêm 3%"},
        {"type": "sep_can_lam", "assignee": CEO, "title": "Duyệt thu hồi 1.200 bộ SunEye 22W lô L2211", "priority": "high",
         "detail": "QA đề xuất, chi phí 186 triệu, Minh Phát bồi hoàn 60%. Không thu hồi: bảo hành khoảng 310 triệu.",
         "due": (0, "17:30"), "assigner": "Ngô Quang Huy", "created": (-1, "11:00"), "email": "đề xuất thu hồi"},
        {"type": "sep_can_lam", "assignee": CEO, "title": "Chốt mua bù 15.000 chip Tân Thịnh cho đơn Đại Phúc", "priority": "high",
         "detail": "Đắt hơn 27 triệu, giữ hàng đến 15h. Không mua bù thì đợt 1 trễ 5 ngày.", "due": (0, "15:00"),
         "assigner": "Vũ Đức Thắng", "created": (0, "08:30"), "email": "chốt phương án chip"},
        {"type": "sep_can_lam", "assignee": CEO, "title": "Ký hồ sơ gia hạn hạn mức tín dụng 15 tỷ", "due": (4, "11:00"),
         "assigner": "Nguyễn Thị Lan Anh", "created": (-1, "11:30"), "email": "Kế hoạch dòng tiền"},
        {"type": "sep_can_lam", "assignee": CEO, "title": "Quyết định với NPP Thành Công: ngừng xuất hàng hay gia hạn 10 ngày",
         "due": (2, "11:00"), "assigner": "Đỗ Minh Phương", "created": (-2, "17:30"), "email": "xin thêm 10 ngày"},
        {"type": "sep_can_lam", "assignee": CEO, "title": "Duyệt ngân sách 420 triệu gian hàng triển lãm", "due": (5, "17:00"),
         "assigner": "Trịnh Thuỳ Linh", "created": (-2, "10:30"), "email": "gian hàng Triển lãm"},
        {"type": "giao_viec", "title": "Gửi bảng so sánh giá với Hoàng Quang", "assignee": "Phạm Văn Long",
         "assigner": "Trần Quốc Dũng", "due": (-1, "17:00"), "created": (-2, "09:35"), "conv": GROUP_KD,
         "zalo": "pricecompare"},
        {"type": "giao_viec", "title": "Lập kế hoạch dòng tiền 4 tuần tới", "assignee": "Nguyễn Thị Lan Anh",
         "assigner": CEO, "due": (3, "17:00"), "created": (-3, "17:42"), "conv": GROUP_BLD, "zalo": "cashflow",
         "events": [(-1, "11:20", "in_progress", "Đã gửi kế hoạch bốn ngày tới, đang làm phần còn lại")]},
        {"type": "giao_viec", "title": "Lấy cam kết trả nợ bằng văn bản của NPP Thành Công", "assignee": "Phạm Văn Long",
         "assigner": "Đỗ Minh Phương", "due": (1, "17:00"), "created": (-1, "16:45"), "conv": GROUP_KT},
        {"type": "giao_viec", "title": "Trả lời chính thức cho NPP Hải Đăng về SunEye 22W", "assignee": "Ngô Quang Huy",
         "assigner": "Lê Thị Thu Hà", "due": (0, "17:00"), "created": (0, "09:10"), "conv": GROUP_KD, "priority": "high"},
        {"type": "giao_viec", "title": "Khoá tồn kho lô L2211 tại kho công ty", "assignee": "Hoàng Văn Nam",
         "assigner": "Ngô Quang Huy", "due": (-1, "17:00"), "created": (-2, "10:00"), "conv": GROUP_SX,
         "events": [(-1, "14:35", "done", "Nam báo đã khoá 950 bộ, dán tem đỏ khu C")]},
        {"type": "giao_viec", "title": "Gửi hồ sơ năng lực cho Đại Phúc", "assignee": "Lê Thị Thu Hà",
         "assigner": "Trần Quốc Dũng", "due": (1, "10:00"), "created": (-1, "16:10"), "conv": GROUP_KD},
        {"type": "giao_viec", "title": "Lên chương trình xả hàng đèn trang trí tồn trên 90 ngày",
         "assignee": "Trịnh Thuỳ Linh", "assigner": "Trần Quốc Dũng", "due": (6, "17:00"), "created": (-2, "16:40")},
        {"type": "giao_viec", "title": "Tuyển 2 nhân viên thị trường miền Trung", "assignee": "Phan Thị Ngọc Bích",
         "assigner": "Trần Quốc Dũng", "due": (12, "17:00"), "created": (-4, "09:00"),
         "events": [(-1, "09:00", "in_progress", "Đã phỏng vấn 3 ứng viên, hẹn vòng 2")]},
        {"type": "giao_viec", "title": "Báo cáo tỷ lệ lỗi theo nhà cung cấp quý này", "assignee": "Ngô Quang Huy",
         "assigner": CEO, "due": (-2, "17:00"), "created": (-6, "10:00"), "conv": GROUP_BLD,
         "events": [(-2, "16:20", "done", "Đã gửi email báo cáo")]},
        {"type": "cho_phan_hoi", "title": "Minh Phát xác nhận bồi hoàn 60% bằng văn bản", "assignee": "Cao Văn Sơn",
         "due": (2, "17:00"), "created": (-1, "11:10"), "conv": GROUP_SX},
        {"type": "giao_viec", "title": "Rà lại hợp đồng thuê kho Bình Dương trước khi gia hạn", "assignee": "Hoàng Văn Nam",
         "needs_confirm": True, "due": (4, "17:00"), "created": (-1, "15:00"), "conv": GROUP_SX},
    ]


# Hỏi đáp đã có trên Zalo: (hội thoại, người hỏi, ngày, giờ, câu hỏi, trả lời)
def qa(t: Timeline) -> list[tuple[str, str, int, str, str, str]]:
    return [
        ("Trợ lý CEO", "dung", -1, "09:20", "Trợ lý ơi, hôm qua ai chưa nộp báo cáo vậy?",
         "Hôm qua còn 2 người chưa nộp báo cáo ngày:\n- Phạm Văn Long (Kinh doanh miền Trung)\n- Bùi Thanh Tùng (Kỹ thuật)"
         "\n\nCác bộ phận còn lại đã nộp đủ ạ."),
        (CEO, "ceo", -1, "18:10", "Tình hình SunEye sao rồi?",
         "Em tóm tắt ạ:\n- Lỗi do tụ nguồn Minh Phát, lô L2211, QA đã xác nhận.\n- Đã xuất 1.850 bộ, khách báo lỗi 38 bộ.\n"
         "- QA xin anh duyệt thu hồi 1.200 bộ ở NPP, chi phí 186 triệu, Minh Phát chịu 60%.\n\nNguồn: email Ngô Quang Huy "
         "và nhóm Ban Lãnh Đạo hôm nay."),
    ]


# Tin điểm tin sáng / tổng hợp đã gửi (lịch tự động chạy những ngày trước)
def past_reports(t: Timeline, drop: str) -> list[tuple[str, int, str, str]]:
    return [
        ("diem_tin_sang", -2, "07:45",
         "ĐIỂM TIN SÁNG\n- Miền Nam ký chuỗi Sao Mai 2,1 tỷ, tạm ứng 630 triệu đã về.\n- Đại Phúc xin giảm thêm 3%, chờ anh "
         "quyết.\n- Hotline: 4 ca SunEye 22W bị nháy, QA đang kiểm tra."),
        ("diem_tin_sang", -1, "07:45",
         "ĐIỂM TIN SÁNG\n- Chip LED Quang Việt trễ 6 ngày, ảnh hưởng đơn Đại Phúc.\n- NPP Thành Công hứa trả 400 triệu, xin "
         "gia hạn 10 ngày.\n- Marketing xin duyệt 420 triệu làm triển lãm."),
        ("tong_hop_ngay", -1, "17:30",
         "TỔNG HỢP CUỐI NGÀY\n- QA: SunEye lô L2211 lỗi tụ nguồn, đề nghị thu hồi 1.200 bộ (186 triệu).\n- Tiền mặt dự "
         "kiến xuống 2,5 tỷ, dưới mức an toàn 3 tỷ.\n" f"- Miền Trung giảm {drop} so với 4 tuần trước."),
    ]


CATEGORIES = [
    {"code": "bao_cao_ngay", "name": "Báo cáo ngày"},
    {"code": "bao_cao_tuan", "name": "Báo cáo tuần / phân tích"},
    {"code": "hop_dong", "name": "Hợp đồng"},
    {"code": "khach_hang", "name": "Khách hàng"},
    {"code": "san_xuat", "name": "Sản xuất"},
    {"code": "chat_luong", "name": "Chất lượng"},
    {"code": "khieu_nai", "name": "Khiếu nại"},
    {"code": "cong_no", "name": "Công nợ"},
    {"code": "tai_chinh", "name": "Tài chính"},
    {"code": "nhan_su", "name": "Nhân sự"},
    {"code": "kho_van", "name": "Kho vận"},
    {"code": "ky_thuat", "name": "Kỹ thuật"},
    {"code": "thi_truong", "name": "Thị trường"},
    {"code": "de_xuat", "name": "Đề xuất"},
    {"code": "chi_dao", "name": "Chỉ đạo"},
    {"code": "lich_hop", "name": "Lịch họp"},
    {"code": "khac", "name": "Khác"},
]
