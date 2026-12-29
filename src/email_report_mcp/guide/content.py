"""Nội dung MẶC ĐỊNH của trang Hướng dẫn sử dụng (admin sửa được trên trang, xem guide/__init__.py).

Chương -> mục -> khối. "role": "admin" = chỉ admin thấy; không có = mọi người.
Trong chữ: **đậm**, [[id]] = liên kết tới mục (hiện "mục 2.7"; số do giao diện tự đánh), [chữ](#/zalo) = mở trang.
Mục được [[id]] trỏ tới phải cùng hiển thị với vai trò đang đọc (tests/users_test.py kiểm tra).
"""

from __future__ import annotations


def p(text: str, role: str | None = None) -> dict:
    return _b({"kind": "p", "text": text}, role)


def ol(*items: str, role: str | None = None) -> dict:
    return _b({"kind": "ol", "items": list(items)}, role)


def ul(*items: str, role: str | None = None) -> dict:
    return _b({"kind": "ul", "items": list(items)}, role)


def table(head: list[str], *rows: list[str], role: str | None = None) -> dict:
    return _b({"kind": "table", "head": head, "rows": list(rows)}, role)


def note(title: str, text: str, tone: str = "primary", role: str | None = None) -> dict:
    return _b({"kind": "note", "title": title, "text": text, "tone": tone}, role)


# Kích thước ảnh: trình duyệt chừa sẵn chỗ để bấm mục lục cuộn đúng vị trí khi ảnh chưa tải
_SIZES = {"home": (1400, 1398), "meetings": (1400, 1007), "cash": (1400, 1314), "customers": (1400, 1007), "chat": (1400, 1143), "overview": (1400, 1367), "employees": (1400, 865),
          "rules": (1400, 863), "pending": (1400, 655), "reports": (1400, 1060), "zalo": (1400, 1060),
          "zalo-form": (1400, 1577), "replies": (1400, 1394)}


def img(name: str, caption: str, role: str | None = None) -> dict:
    w, height = _SIZES[name]
    return _b({"kind": "img", "name": name + ".webp", "width": w, "height": height,
               "caption": caption + " (dữ liệu minh hoạ)"}, role)


def h(text: str, role: str | None = None) -> dict:
    return _b({"kind": "h", "text": text}, role)


def _b(block: dict, role: str | None) -> dict:
    return {**block, "role": role} if role else block


A = "admin"

CHAPTERS: list[dict] = [
    {
        "id": "gioi-thieu", "title": "Trợ lý CEO làm được gì?",
        "blocks": [
            p("Trợ lý gom email công việc và tin nhắn công việc trong các nhóm Zalo về một nơi, sau đó tổng hợp và trả "
              "lời câu hỏi của bạn."),
            table(["Việc", "Cách trợ lý làm"],
                  ["Theo dõi email", "Email gửi đến Gmail được tự động đưa vào hệ thống. Trợ lý lọc: giữ email công "
                   "việc (kèm tóm tắt, phân nhóm), loại quảng cáo, thư rác. Đọc được cả file đính kèm."],
                  ["Theo dõi Zalo", "Đọc các nhóm được chỉ định, lưu tin công việc, tự ghi việc được giao và lỗi "
                   "khách báo."],
                  ["Trả lời, tổng hợp", "Bạn hỏi ngay trên trang web này, hoặc trên Zalo ở những hội thoại được phép "
                   "trả lời. Câu trả lời có nêu nguồn."],
                  ["Làm giúp", "Giao việc, nhắn Zalo, đặt lịch báo cáo, lọc email theo lời bạn. Bạn duyệt rồi trợ lý "
                   "mới làm."]),
            p("Bạn làm việc với trợ lý ở 2 nơi:"),
            table(["Nơi", "Dùng để làm gì"],
                  ["Trang web này", "Xem Bàn điều hành, quyết định việc đang chờ, hỏi và ra lệnh cho trợ lý, cấu hình."],
                  ["Zalo", "Hỏi nhanh khi đang di chuyển; nhận điểm tin, nhắc việc."]),
            note("Bạn luôn là người quyết", "Trên trang web, mọi việc làm thay đổi dữ liệu hoặc gửi tin đều hiện thành thẻ "
                 "chờ bạn bấm duyệt. Chưa duyệt thì chưa có gì được gửi đi."),
        ],
        "sections": [
            {"id": "truy-cap", "title": "Thông tin truy cập", "blocks": [{"kind": "info"}]},
            {"id": "lan-dau", "title": "Cấu hình lần đầu (5 bước)", "blocks": [
                p("Phần máy chủ và khoá Claude do kỹ thuật cài sẵn. Bạn chỉ cần làm các bước sau:"),
                ol("Đăng nhập và đổi mật khẩu ([[dang-nhap]], [[doi-mat-khau]]).",
                   "Nhập danh sách [Nhân viên](#/employees) phải nộp báo cáo ([[nhan-vien]]).",
                   "Xem lại [Quy tắc lọc](#/rules) email cho đúng nhu cầu công ty ([[quy-tac]]).",
                   "Khai báo [Nhóm Zalo](#/zalo): nhóm nào chỉ đọc, nơi nào trợ lý được trả lời ([[zalo]]).",
                   "Mở máy có Chrome extension, đăng nhập Zalo Web ([[luon-chay]])."),
            ]},
        ],
    },
    {
        "id": "trang-web", "title": "Trang web", "blocks": [],
        "sections": [
            {"id": "dang-nhap", "title": "Đăng nhập", "blocks": [
                ol("Mở trình duyệt, vào địa chỉ trang.",
                   "Nhập **Tên đăng nhập** và **Mật khẩu** rồi bấm **Đăng nhập**. Quản trị viên và người dùng vào chung "
                   "một trang; hệ thống tự nhận ra vai trò theo tên đăng nhập.",
                   "Dùng xong trên máy chung thì bấm **Đăng xuất** (góc dưới bên trái)."),
                table(["Vai trò", "Tên đăng nhập", "Được làm gì"],
                      ["Quản trị viên", "admin", "Dùng mọi chức năng và tạo, khoá, xoá tài khoản người dùng."],
                      ["Người dùng", "Do quản trị viên cấp", "Email, tin Zalo, việc, lịch tự động, cấu hình, hỏi trợ lý. Không xem được "
                       "các trang riêng của CEO, không quản lý tài khoản, không sửa hướng dẫn."]),
                ul("Phiên đăng nhập thường hết hạn sau 12 giờ, khi đó đăng nhập lại.",
                   "Nhập sai mật khẩu 10 lần trong 10 phút sẽ bị khoá tạm. Đợi khoảng 10 phút rồi thử lại.",
                   "Trên điện thoại: bấm nút ☰ để mở menu."),
            ]},
            {"id": "doi-mat-khau", "title": "Đổi mật khẩu", "blocks": [
                ol("Bấm **Đổi mật khẩu** ở góc dưới bên trái.",
                   "Nhập mật khẩu hiện tại, mật khẩu mới (ít nhất 8 ký tự) và nhập lại mật khẩu mới.",
                   "Bấm **Đổi mật khẩu**. Các máy khác đang đăng nhập tài khoản này sẽ bị đăng xuất."),
                ul("Nên đổi ngay sau lần đăng nhập đầu tiên.",
                   "Người dùng quên mật khẩu: nhờ quản trị viên (admin) đặt lại.",
                   "Quên mật khẩu admin: liên hệ người hỗ trợ kỹ thuật để đặt lại trên máy chủ."),
            ]},
            {"id": "ban-dieu-hanh", "title": "Bàn điều hành", "role": A, "blocks": [
                p("Trang mở đầu tiên mỗi sáng: việc gì gấp, việc gì chờ bạn quyết, số liệu ra sao."),
                img("home", "Bàn điều hành"),
                ul("**Ô hỏi ở đầu trang**: gõ câu hỏi, hoặc bấm một câu gợi ý. **Nghe bản tin** đọc tóm tắt thành tiếng; **In** ra "
                   "một trang giấy.",
                   "**Cần biết ngay**: những thay đổi đáng chú ý trợ lý tìm thấy. Bấm vào để hỏi sâu hơn.",
                   "**Lịch hôm nay**: các cuộc họp trong ngày. Bấm vào một cuộc để xem hồ sơ chuẩn bị.",
                   "**Đang chờ quyết**: bấm **Đồng ý** hoặc **Không đồng ý**. Trợ lý soạn tin báo cho người liên quan và "
                   "đóng việc, bạn xem lại rồi duyệt.",
                   "**Số liệu kinh doanh**: bấm một ô số để xem biểu đồ theo ngày. **Phân tích giúp tôi** nhờ trợ lý giải "
                   "thích vì sao tăng hay giảm.",
                   "**Nhịp làm việc**: ai chưa nộp báo cáo, việc quá hạn, lịch báo cáo sắp gửi."),
            ]},
            {"id": "lich-hop", "title": "Lịch họp", "role": A, "blocks": [
                p("Lịch họp cả tuần của CEO. Trợ lý báo trùng giờ, chuẩn bị hồ sơ và nhắc trước giờ họp qua Zalo."),
                img("meetings", "Trang Lịch họp"),
                ul("**Thêm cuộc họp**: gõ việc cần họp, chọn ngày giờ. Trang gợi ý sẵn các giờ trống và báo ngay nếu trùng.",
                   "**Cần chốt được gì**: ghi mỗi ý một dòng, nêu rõ tên khách, sản phẩm, số tiền. Trợ lý tìm email, tin Zalo, việc, "
                   "sổ CEO và số liệu cho từng ý.",
                   "**Tài liệu**: đính kèm báo giá, hợp đồng, bảng đối chiếu (PDF, Word, Excel, PowerPoint, ảnh; tối đa 10 file, mỗi file "
                   "12 MB). Ảnh và bản scan chỉ đọc được chữ khi hệ thống đã bật OCR.",
                   "Bấm vào một cuộc họp để xem **hồ sơ**: dữ liệu cho từng điều cần chốt, tài liệu, tình hình khách, việc người dự đang giữ. "
                   "Ý nào chưa thấy dữ liệu thì hồ sơ nói rõ.",
                   "Trong hồ sơ, bấm **Word** hoặc **PDF** để tải về in hay gửi cho người dự. Cuộc họp đã có biên bản thì file tải về là biên bản.",
                   "Họp xong bấm **Ghi biên bản**, dán ghi chú vào. **Lưu và tách thành việc** để trợ lý tạo việc cho từng người, "
                   "bạn xem lại rồi duyệt."),
                note("Chưa có", "Lịch này chưa nối Google Calendar và chưa tự báo cho người dự."),
            ]},
            {"id": "rui-ro", "title": "Rủi ro & dự báo", "role": A, "blocks": [
                img("cash", "Dòng tiền trong trang Rủi ro & dự báo"),
                ul("**Rủi ro**: những việc sắp vỡ, xếp theo mức nặng, kèm con số và lý do.",
                   "**Dòng tiền**: số dư từng ngày theo các khoản sắp thu, sắp chi. Bỏ dấu tích hoặc đổi ngày một khoản để **thử**; "
                   "chưa bấm **Lưu vào kế hoạch** thì chưa có gì thay đổi.",
                   "**Dự báo tháng**: tháng này có đạt mục tiêu không, còn thiếu bao nhiêu.",
                   "**Tải việc**: ai đang nhiều việc, ai hay trễ. Dùng để hỏi thăm và chia lại việc, không phải để chấm điểm."),
                p("Dòng tiền cần nhập **số dư hiện có**, **mức an toàn** và các khoản dự kiến. Có thể nhờ trợ lý đọc từ email kế toán "
                  "rồi duyệt."),
            ]},
            {"id": "ket-noi", "title": "Kết nối dữ liệu", "role": A, "blocks": [
                p("Doanh thu, đơn hàng, công nợ, tiền thu lấy từ CRM và phần mềm kế toán. Hệ thống tự đồng bộ 15 phút một lần, chỉ đọc."),
                ul("**Đồng bộ ngay**: lấy số mới nhất, không cần đợi.",
                   "**Báo cáo lệch với phần mềm**: số nhân viên viết khác số trong CRM, kế toán. Lý do ghi kèm nếu tìm thấy chứng từ. Xem xong bấm **Đã xem**.",
                   "**Số xưởng chờ duyệt**: sản lượng, tỷ lệ lỗi trong báo cáo mới. Số khác xa ngày thường được đánh dấu đỏ, bấm **Sửa số** nếu gõ nhầm.",
                   "**Cơ hội bán hàng**: hợp đồng đang theo, ngày dự kiến chốt, cơ hội đã quá ngày."),
                note("Bản demo", "CRM và kế toán trong bản demo là phần mềm mô phỏng. Bản thật chưa nối phần mềm nào thì trang này báo chưa nối."),
            ]},
            {"id": "khach-hang", "title": "Khách hàng", "role": A, "blocks": [
                p("Khách nào cần gọi trước: nợ quá hạn, vượt hạn mức, có khiếu nại, hoặc im lặng quá lâu."),
                img("customers", "Trang Khách hàng"),
                ul("Màu đỏ là **Cần xử lý**, vàng là **Cần để ý**, xanh là **Ổn**. Lý do ghi ngay bên cạnh.",
                   "Ô **Tên hay gọi trong email, Zalo** giúp trợ lý gom đúng thư và tin nhắn về khách đó. Viết đúng chữ hoa.",
                   "Bấm một khách để xem mọi trao đổi, việc đang mở, giao việc hoặc đặt lịch gặp."),
            ]},
            {"id": "so-ceo", "title": "Sổ CEO", "role": A, "blocks": [
                ul("**Quyết định**: ghi vì sao và mong đợi gì. Tới ngày nhìn lại, trợ lý nhắc bạn chấm kết quả.",
                   "**Ghi chú**: ý tưởng, điều cần nhớ.",
                   "**Dặn trợ lý**: điều trợ lý phải luôn làm theo, ví dụ “khoản chi trên 200 triệu phải kèm hai phương án”.",
                   "Việc chờ quyết mà bạn duyệt qua trợ lý được tự ghi vào sổ."),
                note("Ai xem được", "Chỉ tài khoản **admin** mở được Sổ CEO, Khách hàng và Dòng tiền."),
            ]},
            {"id": "tinh-trang", "title": "Tình trạng dữ liệu", "blocks": [
                p("Trang [Tình trạng dữ liệu](#/overview) cho biết dữ liệu có vào đều không."),
                img("overview", "Trang Tình trạng dữ liệu"),
                ul("**4 ô số liệu**: email chờ lọc, số người đã nộp báo cáo, email đã lưu, số câu trợ lý đã trả lời.",
                   "**Tình hình nộp báo cáo**: ai đã nộp, ai chưa. Đổi ngày ở ô lịch để xem ngày khác. Người gửi báo cáo "
                   "chưa có trong danh sách thì bấm **+ Thêm NV**.",
                   "**Tình trạng hệ thống**: xem bảng dưới."),
                table(["Dòng", "Khi chuyển vàng / đỏ thì làm gì"],
                      ["Lấy mail từ Gmail", "Vàng: hơn 24 giờ chưa nhận email mới. Đỏ: chưa nhận lần nào. Nếu Gmail vẫn "
                       "có thư mới, báo kỹ thuật kiểm tra Apps Script."],
                      ["Lọc email", "Vàng: còn email chờ lọc. Nhắn trợ lý “lọc email đang chờ”, hoặc duyệt tay ở "
                       "[Email chờ lọc](#/pending)."],
                      ["Quét Zalo", "Vàng: hơn 2 giờ chưa ghi nhận lần quét. Có thể chỉ do không có tin mới; nếu nhóm "
                       "đang có tin mới, xem [[luon-chay]]."],
                      ["OCR file scan / ảnh", "Xám: tính năng đọc chữ trong ảnh đang tắt. Vàng: đang có file chờ đọc. "
                       "Đỏ: tạm dừng, báo kỹ thuật nếu kéo dài."]),
                note("Không cần thao tác", "Khung “Kết nối từ ngoài (MCP)” chỉ dùng khi cài đặt. Đường link có API key là "
                     "bí mật, không gửi cho người khác."),
            ]},
            {"id": "nhan-vien", "title": "Nhân viên", "blocks": [
                p("Danh sách những người phải nộp báo cáo hằng ngày. Hệ thống dựa vào đây để biết ai chưa nộp."),
                img("employees", "Trang Nhân viên"),
                ul("**Thêm một người**: bấm **+ Thêm nhân viên**, nhập họ tên, email, phòng ban. Email phải đúng email "
                   "họ dùng để gửi báo cáo.",
                   "**Thêm nhiều người**: bấm **Nhập CSV**, chọn file hoặc dán nội dung, mỗi dòng: email,họ tên,phòng "
                   "ban. Nếu làm bằng Excel, lưu dạng CSV UTF-8 để không lỗi dấu.",
                   "**Nghỉ việc hoặc không cần nộp**: bỏ dấu tích ở cột Trạng thái. Xoá nhân viên không làm mất báo cáo "
                   "đã lưu."),
                note("Dặn nhân viên", "Đặt tiêu đề email dạng “Báo cáo ngày 30/11/2026” hoặc “BC 30.11”. Nếu tiêu đề "
                     "không ghi ngày, hệ thống tính theo ngày gửi. Email được tính là đã nộp khi đã được giữ lại và xếp "
                     "vào nhóm Báo cáo ngày."),
            ]},
            {"id": "quy-tac", "title": "Quy tắc lọc", "blocks": [
                p("Đây là “lời dặn” để trợ lý biết email nào nên giữ, email nào nên loại. Viết bằng tiếng Việt bình "
                  "thường."),
                img("rules", "Trang Quy tắc lọc"),
                ol("Sửa ô **Tiêu chí giữ / loại**. Ví dụ thêm dòng: “- Luôn giữ email từ @doitac.vn”.",
                   "Nếu cần, sửa ô **Nhóm phân loại**, mỗi dòng dạng: mã | mô tả (mã viết không dấu).",
                   "Bấm **Lưu quy tắc**. Quy tắc áp dụng cho các lượt lọc sau."),
                ul("Không đổi hoặc xoá mã **bao_cao_ngay**, vì mã này dùng để kiểm tra ai đã nộp báo cáo.",
                   "Muốn quay về ban đầu: bấm **Dùng quy tắc mặc định**, rồi bấm **Lưu quy tắc**."),
            ]},
            {"id": "cho-duyet", "title": "Email chờ lọc", "blocks": [
                p("Email mới nằm ở đây cho đến khi được lọc. Nhắn trợ lý “lọc email đang chờ” để làm một lượt, hoặc duyệt "
                  "tay từng email."),
                img("pending", "Trang Email chờ lọc"),
                ul("**Giữ**: chọn nhóm rồi bấm **Giữ**. Chỉ email đã giữ mới được trợ lý dùng để trả lời.",
                   "**Loại**: email không liên quan. Nội dung bị xoá, không lấy lại được trên trang quản trị.",
                   "**Làm nhiều email một lúc**: tích chọn các dòng, rồi bấm **Giữ** hoặc **Loại bỏ** ở thanh phía "
                   "trên."),
            ]},
            {"id": "email", "title": "Email đã lưu", "blocks": [
                img("reports", "Trang Email đã lưu"),
                ul("**Tìm email**: gõ từ khoá (không cần dấu), lọc theo ngày, nhân viên, nhóm, trạng thái.",
                   "**Xem chi tiết**: bấm vào dòng email để đọc nội dung, file đính kèm; bấm **Cả luồng** (nếu có) để "
                   "xem cả cuộc trao đổi.",
                   "**Sửa** (đổi nhóm, tóm tắt, ngày) hoặc **+ Thêm email** để nhập tay.",
                   "**Loại bỏ** (khi tích chọn): xoá nội dung nhưng ghi nhớ để không nhập lại. **Xoá**: xoá hẳn, không "
                   "hoàn tác.",
                   "[Nhật ký nhập](#/overview) ở cuối trang Tình trạng dữ liệu: xem mỗi lần email được đưa vào hệ thống (bao nhiêu mới, trùng, lỗi)."),
                p("**File đính kèm đọc được**: PDF, Word (.docx và .doc đời cũ), Excel, PowerPoint (.pptx), RTF, "
                  "OpenDocument, CSV, văn bản, file nén .zip, thư đính kèm (.eml/.msg — kể cả file bên trong); ảnh và "
                  "PDF scan khi tính năng OCR đang bật. File quá lớn (trên 10 MB), .ppt đời cũ, .rar/.7z, .heic, file "
                  "có mật khẩu chỉ lưu tên file."),
                p("**Thư chuyển tiếp (forward)**: nội dung gồm lời nhắn của người chuyển tiếp, dòng "
                  "\"===== THƯ ĐƯỢC CHUYỂN TIẾP =====\" rồi toàn bộ thư gốc (người gửi gốc, ngày, tiêu đề, nội dung)."),
            ]},
            {"id": "zalo", "title": "Nhóm Zalo (quan trọng nhất)", "blocks": [
                p("Tại đây bạn quyết định trợ lý được đọc ở đâu và được trả lời ở đâu."),
                table(["Chế độ", "Trợ lý làm gì", "Dùng cho"],
                      ["Trợ lý được trả lời", "Đọc và trả lời khi có người hỏi / @ trợ lý.",
                       "Nhắn riêng với giám đốc; nhóm hỏi đáp trợ lý"],
                      ["Chỉ đọc", "Đọc, lưu thông tin công việc, không trả lời câu hỏi. Vẫn gửi tin nhắc việc / nhắn "
                       "hộ nếu bật **Nhắn chủ động**.", "Các nhóm công việc"],
                      ["Ngừng theo dõi", "Không đọc nữa. Dữ liệu cũ vẫn giữ.", "Nhóm không còn cần"]),
                img("zalo", "Trang Hội thoại Zalo"),
                h("Thêm một hội thoại"),
                ol("Bấm **+ Thêm hội thoại**.",
                   "**Tên hội thoại**: gõ đúng tên đang hiện trên Zalo Web của tài khoản trợ lý.",
                   "**Loại**: Nhóm chat, hoặc Nhắn riêng (1-1).",
                   "**Chế độ**: chọn 1 trong 3 chế độ ở bảng trên.",
                   "**Ai được hỏi trợ lý** (chỉ hiện khi được trả lời): mỗi dòng một tên, nên ghi đầy đủ tên Zalo. Nhắn "
                   "riêng thì bắt buộc nhập. Nhóm để trống nghĩa là mọi thành viên đều hỏi được.",
                   "**Nhắn chủ động** (mặc định bật): cho trợ lý gửi tin nhắc việc được giao trong hội thoại này và "
                   "tin nhắn hộ khi giám đốc yêu cầu. Bỏ tích nếu không muốn trợ lý nhắn gì vào đây.",
                   "**Ghi chú cho trợ lý** (không bắt buộc): nhóm này là gì, cần chú ý thông tin gì, xưng hô thế nào.",
                   "Đọc dòng tóm tắt cuối bảng để kiểm tra, rồi bấm **Thêm**."),
                img("zalo-form", "Hộp thêm hội thoại Zalo"),
                ul("Tài khoản Zalo của trợ lý phải là thành viên của nhóm.",
                   "Muốn đổi: bấm **Sửa**. Thay đổi áp dụng cho tin tới sau đó."),
                note("Cẩn thận", "Bấm **Xoá** sẽ xoá cả tin đã lưu và lịch sử trả lời của hội thoại đó. Nếu chỉ muốn "
                     "dừng, hãy chọn **Ngừng theo dõi**.", "danger"),
                h("Quy tắc thu thập & trả lời (cuối trang)"),
                p("Dặn trợ lý tin nào cần lưu, trả lời thế nào, thông tin gì không được nói trong nhóm. Sửa xong bấm "
                  "**Lưu quy tắc**. Nút **Khôi phục mặc định** chỉ điền lại nội dung gốc, vẫn phải bấm Lưu."),
            ]},
            {"id": "cong-viec", "title": "Việc & nhắc việc", "blocks": [
                p("Danh sách việc trợ lý ghi nhận: sếp giao trong nhóm Zalo, email cần xử lý, việc giám đốc nhờ trợ lý. "
                  "Máy chủ tự nhắc theo hạn, nên tin nhắc đi đúng giờ."),
                table(["Loại", "Ví dụ", "Trợ lý nhắc ai"],
                      ["Giao việc", "“Dũng gửi báo giá Hoà Phát trước 5h chiều thứ 6”",
                       "Người làm (@ trong nhóm đã giao); quá hạn thì báo giám đốc"],
                      ["CEO cần làm", "Email xin giám đốc duyệt đề xuất", "Giám đốc (nhắn riêng)"],
                      ["Chờ phản hồi", "“Chờ Infoplus gửi lại hợp đồng”", "Giám đốc"],
                      ["Trợ lý làm", "“17h tổng hợp doanh số tuần gửi anh”", "Tới giờ trợ lý tự làm rồi gửi kết quả"],
                      ["Nhắc hẹn", "“Nhắc BLĐ họp giao ban 9h sáng mai”", "Hội thoại được chỉ định, trước 15 phút"]),
                table(["Mục ở đầu trang", "Gồm"],
                      ["Việc của tôi", "Việc chờ CEO duyệt, quyết và lịch hẹn nhắc CEO. Mở sẵn khi vào bằng tài khoản **admin**; tài khoản "
                       "khác thấy tên là **Việc của CEO**"],
                      ["Việc đã giao", "Việc giao cho nhân viên, cho trợ lý, và lời nhắc gửi vào nhóm"],
                      ["Chờ phản hồi", "Đang chờ khách, đối tác, ngân hàng trả lời"],
                      ["Tất cả", "Mọi việc"]),
                ul("Các ô số bên dưới đếm theo mục đang mở: bấm để lọc nhanh việc đang mở, quá hạn, cần xác nhận, đã xong.",
                   "**Cần xác nhận**: trợ lý chưa chắc người làm hoặc hạn — chưa nhắc. Bấm **Sửa** để bổ sung.",
                   "Bấm một dòng để xem chi tiết: tin gốc, các lần đã nhắc, tin đã gửi lên Zalo.",
                   "**Xong** / **Huỷ việc** / **Mở lại** ngay trên trang, hoặc giám đốc nhắn trợ lý “xong #12”, "
                   "“dời #12 sang thứ 2”.",
                   "Cột **Tên trên Zalo** ở trang [Nhân viên](#/employees) giúp trợ lý hiểu “anh Dũng” là ai và @ đúng "
                   "người."),
                h("Cài đặt nhắc việc (cuối trang)"),
                ul("Nhắc trước hạn bao lâu, giờ nhắc sáng ngày đến hạn, tối đa số lần nhắc.",
                   "Báo giám đốc khi quá hạn bao lâu; giờ gửi điểm việc buổi sáng và tổng kết cuối ngày.",
                   "Giờ không làm phiền (mặc định 21:00–07:30 và Chủ nhật): tin nhắc dời sang sáng hôm sau. Nhắc hẹn "
                   "vẫn đi đúng giờ.",
                   "**Người được ra lệnh nhắn hộ**: ngoài giám đốc, ai được nhờ trợ lý nhắn vào nhóm khác."),
                h("Hàng đợi gửi"),
                p("[Hàng đợi gửi](#/outbox) liệt kê mọi tin trợ lý sắp gửi / đã gửi lên Zalo. Tin sai thì bấm **Huỷ** "
                  "trước khi gửi; tin lỗi bấm **Gửi lại**. Máy chạy Chrome extension phải bật thì tin mới được gửi."),
            ]},
            {"id": "lich-tu-dong", "title": "Lịch tự động (báo cáo định kỳ)", "blocks": [
                p("Trợ lý tự gửi báo cáo cho giám đốc theo giờ đã hẹn. Tới giờ, "
                  "trợ lý đọc email + Zalo + bảng việc, soạn báo cáo và gửi qua [Hàng đợi gửi](#/outbox)."),
                table(["Lịch có sẵn (mặc định đang tắt)", "Giờ gợi ý", "Nội dung"],
                      ["Điểm tin buổi sáng", "07:45 T2–T6", "Tin từ 17h hôm trước: việc cần xử lý ngay, việc quá hạn / "
                       "đến hạn hôm nay, tin chính theo nhóm"],
                      ["Cảnh báo tin quan trọng", "10:00, 14:00, 16:30", "Chỉ tin quan trọng MỚI; không có thì không gửi"],
                      ["Việc đang chờ CEO", "13:30", "Việc chờ duyệt / quyết, chờ người khác phản hồi, cần xác nhận"],
                      ["Ai chưa nộp báo cáo", "09:00", "Trước 12h kiểm tra ngày làm việc trước, sau 12h kiểm tra hôm nay"],
                      ["Tổng hợp cuối ngày", "18:00", "Báo cáo trong ngày, vướng mắc, việc xong / trễ / mai đến hạn"],
                      ["Tổng kết tuần", "17:30 thứ 6", "Số liệu tuần, nổi bật, người thiếu báo cáo, việc còn trễ"]),
                ol("Vào [Lịch tự động](#/schedules), tích ô **Bật** ở lịch muốn dùng.",
                   "Bấm **Sửa** để đổi giờ (nhiều giờ cách dấu phẩy), ngày, nơi gửi, hoặc ghi **Yêu cầu thêm** "
                   "(vd “chỉ nêu khách hàng miền Bắc”).",
                   "Bấm **Chạy ngay** để thử: vài phút sau giám đốc nhận tin trên Zalo. Bảng **Các lượt chạy** cho biết "
                   "kết quả từng lượt."),
                ul("**Tuỳ chỉnh**: tự viết yêu cầu, vd “16h hằng ngày tổng hợp doanh số các NPP từ email và nhóm Kinh "
                   "doanh”.",
                   "Giám đốc nhắn trợ lý được: “lịch nào đang chạy”, “mỗi sáng 7h45 gửi anh điểm tin”, “tắt cảnh "
                   "báo”, “đổi tổng hợp sang 17h”.",
                   "Máy chủ dừng lâu thì lượt bị lỡ (quá 90 phút) được bỏ qua, không gửi báo cáo cũ.",
                   "**Không có kết quả**: trợ lý không chạy xong trong 3 giờ, báo kỹ thuật kiểm tra."),
                note("Ai chạy lịch", "Ô **Người chạy lịch** cho biết lịch đang được chạy bởi **Trợ lý** trong máy chủ "
                     "(ASSISTANT_AUTOMATION=1), bởi routine Claude bên ngoài (ROUTINE_WEBHOOK_URL) hay Chrome extension. "
                     "“Chưa có” thì lịch không chạy.", "warn", A),
            ]},
            {"id": "tra-loi", "title": "Trợ lý trả lời (lịch sử)", "blocks": [
                p("Xem lại trợ lý đã trả lời những gì trên Zalo."),
                img("replies", "Trang Lịch sử trả lời"),
                ul("Bấm vào một dòng để xem nguyên văn câu hỏi, câu trả lời và nguồn (email, tin Zalo) đã dùng.",
                   "**Đã trả lời**: đã gửi. **Bỏ qua**: trợ lý không trả lời, xem ghi chú lý do. **Đang soạn**: đang xử "
                   "lý. **Dở dang**: nhận quá 30 phút mà chưa xong, nên mở Zalo kiểm tra.",
                   "Nên xem định kỳ, nhất là nhóm cho mọi thành viên hỏi."),
            ]},
            {"id": "tai-khoan", "title": "Tài khoản người dùng", "role": A, "blocks": [
                p("Tạo tài khoản để người khác cùng sử dụng. Chỉ tài khoản **admin** thấy trang [Tài khoản](#/users)."),
                ol("Bấm **+ Thêm tài khoản**.",
                   "Nhập họ tên, tên đăng nhập (chữ không dấu, số và . _ - @; không đổi được về sau) và mật khẩu ban đầu "
                   "(ít nhất 8 ký tự).",
                   "Gửi riêng tên đăng nhập và mật khẩu cho người đó, dặn họ đổi mật khẩu sau lần đăng nhập đầu tiên."),
                ul("**Quên mật khẩu**: bấm **Sửa**, nhập mật khẩu mới. Người đó bị đăng xuất khỏi mọi máy.",
                   "**Tạm khoá**: bỏ dấu tích ở cột Trạng thái. Người đó bị đăng xuất ngay và không vào lại được cho "
                   "đến khi mở khoá.",
                   "**Nghỉ việc**: bấm **Xoá**. Không ảnh hưởng dữ liệu email, Zalo."),
                note("Quyền của người dùng", "Người dùng không vào được Bàn điều hành, Lịch họp, Rủi ro & dự báo, Khách hàng, Sổ CEO, "
                     "Kết nối dữ liệu, và trợ lý cũng không đưa các dữ liệu này cho họ. Họ vẫn xem, sửa, xoá được email, tin Zalo, "
                     "việc, hàng đợi gửi, lịch sử trả lời và cấu hình. CEO dùng tài khoản **admin**. Chỉ cấp tài khoản cho người tin cậy.", "warn"),
            ]},
        ],
    },
    {
        "id": "su-dung", "title": "Sử dụng trợ lý", "blocks": [],
        "sections": [
            {"id": "hoi-web", "title": "Hỏi trợ lý trên web", "blocks": [
                p("Mở [Trợ lý AI](#/chat), hỏi bằng tiếng Việt như nói với thư ký. Bấm micro để nói thay vì gõ (trình duyệt "
                  "Chrome, Edge)."),
                img("chat", "Trang Trợ lý AI"),
                table(["Bạn muốn", "Câu hỏi mẫu"],
                      ["Điểm tin", "Hôm nay có gì cần chú ý?"],
                      ["Hiểu nguyên nhân", "Vì sao doanh số miền Trung giảm?"],
                      ["Việc chờ quyết", "Việc nào đang chờ tôi quyết định?"],
                      ["Báo cáo ngày", "Hôm qua ai chưa nộp báo cáo?"],
                      ["Tìm thông tin", "Tình hình hợp đồng Đại Phúc thế nào rồi?"],
                      ["Con người", "Tuần này anh Dũng làm được gì?"],
                      ["Lịch họp", "Lịch hôm nay của tôi có gì?"],
                      ["Chuẩn bị họp", "Chuẩn bị cuộc họp với NPP Thành Công."],
                      ["Dòng tiền", "Dòng tiền 4 tuần tới thế nào?"],
                      ["Thử giả định", "Nếu giãn khoản Minh Phát 2 tuần thì sao?"],
                      ["Mục tiêu tháng", "Tháng này có đạt mục tiêu doanh thu không?"],
                      ["Khách hàng", "Khách nào lâu rồi chưa liên hệ?"],
                      ["Rủi ro", "Rủi ro lớn nhất hiện nay là gì?"]),
                ul("Nhãn tên người và ngày trong câu trả lời là **nguồn**. Bấm vào để đọc email hoặc tin Zalo gốc.",
                   "Dòng nhỏ phía trên câu trả lời cho biết trợ lý đã tra cứu ở đâu.",
                   "Bấm nút vuông để dừng giữa chừng. Hội thoại cũ nằm ở cột trái, đổi tên, ghim hoặc xoá được.",
                   "Trợ lý chỉ biết email đã giữ và tin Zalo đã lưu. Chưa có dữ liệu thì trợ lý nói là không có.",
                   "Với số liệu quan trọng, hãy mở nguồn kiểm tra lại trước khi quyết định."),
                note("Chế độ mô phỏng", "Khi máy chủ chưa nối Claude, đầu trang hiện “Chế độ mô phỏng”. Lúc này trợ lý chỉ hiểu "
                     "những kiểu câu phổ biến và tìm theo từ khoá.", "warn"),
            ]},
            {"id": "ra-lenh", "title": "Ra lệnh và duyệt", "blocks": [
                p("Cũng trong ô chat, nhờ trợ lý làm giúp:"),
                table(["Việc", "Câu lệnh mẫu"],
                      ["Giao việc", "Giao Long gửi bảng công nợ miền Trung trước 17h ngày mai, nhắc trong nhóm Kinh doanh."],
                      ["Đặt lịch họp", "Đặt họp với Mai lúc 15h ngày mai về chuỗi Nhà Xanh."],
                      ["Ghi quyết định", "Ghi quyết định: giữ giá, không giảm theo đối thủ."],
                      ["Nhắn Zalo", "Nhắn nhóm Kinh doanh: gửi kế hoạch tuần trước 10h sáng mai."],
                      ["Đặt lịch báo cáo", "Mỗi sáng 7h gửi anh điểm tin công nợ."],
                      ["Lọc email", "Lọc email đang chờ."],
                      ["Soạn email", "Soạn email trả lời Huy về thu hồi SunEye."]),
                ol("Trợ lý hiện thẻ ghi rõ sẽ làm gì, gửi cho ai.",
                   "Đọc lại, sửa nội dung ngay trên thẻ nếu cần.",
                   "Bấm **Duyệt** để làm, **Bỏ qua** để thôi. Có nhiều thẻ thì có nút duyệt tất cả."),
                ul("Nhắn tiếp câu khác khi chưa duyệt thì thẻ cũ tự huỷ.",
                   "Email trợ lý chỉ soạn, không tự gửi: bấm **Sao chép** rồi gửi từ Gmail.",
                   "Thông báo, công văn, quyết định trợ lý soạn: sửa ngay trong khung rồi bấm **Word** hoặc **PDF** để tải về. "
                   "Câu trả lời dài cũng có hai nút này."),
            ]},
            {"id": "luon-chay", "title": "Giữ cho phần Zalo luôn chạy", "blocks": [
                p("Trang web, nhắc việc và lịch tự động chạy trên máy chủ, không cần mở máy nào. Riêng việc đọc và gửi tin "
                  "Zalo cần một máy tính luôn bật:"),
                table(["Kiểm tra", "Yêu cầu"],
                      ["Máy tính", "Đang bật, có mạng, không ở chế độ ngủ (Sleep)."],
                      ["Chrome", "Đang mở, extension Zalo của trợ lý đang bật."],
                      ["Zalo Web", "Đã đăng nhập chat.zalo.me bằng tài khoản của trợ lý. Zalo thường chỉ cho một phiên "
                       "web, nên đừng đăng nhập tài khoản này trên Zalo Web ở máy khác."]),
                ul("Máy tắt thì tin gửi đi nằm chờ ở [Hàng đợi gửi](#/outbox). Tin nhắc để quá lâu sẽ tự bỏ.",
                   "Nên nhìn dòng **Quét Zalo** ở trang [Tình trạng dữ liệu](#/overview) mỗi ngày."),
            ]},
            {"id": "hoi-zalo", "title": "Hỏi trên Zalo", "blocks": [
                ol("Nhắn vào hội thoại đã bật **Trợ lý được trả lời** (nhắn riêng với tài khoản trợ lý, hoặc nhóm trợ "
                   "lý).",
                   "Trong nhóm: @ tên tài khoản trợ lý rồi hỏi. Ví dụ: “@Trợ lý hôm nay ai chưa nộp báo cáo?”",
                   "Đợi khoảng 1–2 phút: extension thấy tin, gọi trợ lý soạn trả lời rồi gửi lên Zalo."),
                table(["Trợ lý sẽ", "Trợ lý sẽ không"],
                      ["Trả lời ngắn gọn, có nêu nguồn.", "Trả lời câu hỏi ở nhóm chỉ đọc."],
                      ["Tổng hợp, thống kê khi được yêu cầu.", "Chuyển tiền, gửi file / mật khẩu / dữ liệu ra ngoài."],
                      ["Nhắc việc đúng hạn; nhắn hộ vào nhóm khác khi **giám đốc** yêu cầu.",
                       "Nhắn hộ theo yêu cầu của người khác (trừ người được giám đốc cho phép)."],
                      ["Nói rõ khi chưa có thông tin.", "Trong nhóm: tiết lộ lương, thông tin cá nhân, giá / hợp đồng / "
                       "công nợ từng khách, email riêng của người khác."]),
                ul("Người hỏi phải dùng tài khoản Zalo khác tài khoản trợ lý.",
                   "File gửi trong Zalo: trợ lý không mở đọc nội dung file. Ảnh có thông tin công việc (bảng số, chứng "
                   "từ, phiếu) thì trợ lý đọc được."),
                ul("Phần giới hạn chia sẻ nằm trong quy tắc để trợ lý làm theo. Thông tin thật nhạy cảm nên hỏi qua nhắn "
                   "riêng hoặc trên trang web, và chỉ thêm người tin cậy vào nhóm trợ lý."),
            ]},
            {"id": "giao-viec", "title": "Giao việc, nhờ nhắc, nhờ nhắn hộ", "blocks": [
                p("Giám đốc nhắn riêng cho trợ lý (hoặc @ trợ lý trong nhóm trợ lý):"),
                table(["Muốn", "Nhắn mẫu"],
                      ["Nhắn hộ vào nhóm", "Em nhắn nhóm Ban lãnh đạo nhắc Dũng và Hướng lịch họp giao ban 9h sáng mai nhé."],
                      ["Nhờ nhắc mình", "Nhắc anh 3h chiều gọi lại cho anh Tuấn Hoà Phát."],
                      ["Giao việc cho trợ lý", "17h thứ 6 tổng hợp doanh số tuần gửi anh."],
                      ["Xem việc", "Hôm nay còn việc gì? / Việc của Dũng tuần này?"],
                      ["Cập nhật", "Xong #12. / Dời #12 sang thứ 2. / Huỷ việc báo giá Hoà Phát."]),
                ul("Trợ lý trả lời xác nhận ngay (“Dạ em đã nhắn nhóm…”). Chưa rõ nhóm nào / ai thì trợ lý hỏi lại, "
                   "không đoán.",
                   "Khi sếp giao việc trong nhóm công việc (“Dũng gửi báo giá trước thứ 6”), trợ lý tự ghi nhận và nhắc, "
                   "không cần nhắn gì thêm.",
                   "Nhân viên nhắn “xong rồi” / “đã gửi” trong nhóm thì trợ lý đánh dấu xong."),
            ]},
        ],
    },
    {
        "id": "su-co", "title": "Xử lý sự cố thường gặp",
        "blocks": [
            table(["Hiện tượng", "Cách kiểm tra"],
                  ["Hỏi trên Zalo không thấy trả lời", "1) Máy, Chrome, extension, Zalo Web còn chạy / đăng nhập "
                   "([[luon-chay]]). 2) Hội thoại đang ở chế độ Trợ lý được trả lời, tên gõ đúng. 3) Tên người hỏi có "
                   "trong “Ai được hỏi”. 4) Trong nhóm đã @ trợ lý. 5) Xem trang [Trợ lý trả lời](#/replies) có ghi lý do "
                   "bỏ qua không."],
                  ["Nhóm Zalo ghi “Chưa quét” hoặc không có tin", "Tên hội thoại đúng như trên Zalo Web; tài khoản trợ lý "
                   "còn trong nhóm; nhóm không ở chế độ Ngừng theo dõi."],
                  ["Email mới không vào hệ thống", "Xem [Tình trạng dữ liệu](#/overview), gồm cả Nhật ký nhập email. Thư nằm ở Spam, "
                   "Quảng cáo, Mạng xã hội mặc định không được lấy. Vẫn lỗi thì báo kỹ thuật."],
                  ["Email chờ lọc dồn lại", "Nhắn trợ lý “lọc email đang chờ”, hoặc duyệt tay ở trang "
                   "[Email chờ lọc](#/pending)."],
                  ["Email công việc bị loại nhầm", "Bổ sung Quy tắc lọc để lần sau giữ lại. Nội dung đã loại không còn "
                   "trên hệ thống, hãy xem lại trong Gmail và nhập tay nếu cần."],
                  ["Người đã gửi báo cáo vẫn bị ghi “Chưa nộp”", "Email trong danh sách Nhân viên đúng với email gửi; "
                   "email đã được giữ và thuộc nhóm Báo cáo ngày; ngày ghi trên tiêu đề đúng."],
                  ["File đính kèm chưa đọc được", "Xem trạng thái ở chi tiết email: đang chờ OCR thì đợi vài phút; định "
                   "dạng không hỗ trợ hoặc file quá lớn thì mở trong Gmail."],
                  ["Trợ lý báo hết tiền, sai khoá", "Báo kỹ thuật kiểm tra tài khoản Claude Console và khoá trên máy chủ."],
                  ["Trợ lý báo gọi quá nhanh, quá tải", "Đợi một phút rồi hỏi lại."],
                  ["Người dùng không đăng nhập được", "Nhờ quản trị viên kiểm tra tài khoản có bị khoá không, hoặc đặt "
                   "lại mật khẩu ở trang Tài khoản."],
                  ["Quên mật khẩu admin", "Liên hệ người hỗ trợ kỹ thuật để đặt lại."]),
        ],
        "sections": [
            {"id": "hang-ngay", "title": "Việc nên làm hằng ngày", "blocks": [
                ol("Mở [Bàn điều hành](#/home): đọc **Cần biết ngay**, xử lý hết mục **Đang chờ quyết**.",
                   "Hỏi trợ lý thêm về điểm chưa rõ.",
                   "Kiểm tra máy có extension còn bật, Zalo Web còn đăng nhập."),
            ]},
            {"id": "bao-mat", "title": "Bảo mật", "blocks": [
                ul("Không chia sẻ mật khẩu quản trị và đường link kết nối có API key. Nghi bị lộ thì báo kỹ thuật đổi "
                   "ngay.",
                   "Mỗi người một tài khoản riêng, không dùng chung. Khoá hoặc xoá tài khoản của người đã nghỉ việc.",
                   "Khoá màn hình máy chạy Zalo Web khi rời đi (máy vẫn phải bật).",
                   "Nội dung email và Zalo được Claude xử lý. Khi bật OCR, file scan và ảnh được gửi đến dịch vụ "
                   "OCR.space.",
                   "Chỉ cho trả lời ở hội thoại thật cần thiết. Zalo có thể hạn chế tài khoản nhắn tự động quá nhiều.",
                   "Nhờ kỹ thuật đặt lịch sao lưu dữ liệu hằng ngày."),
            ]},
        ],
    },
]
