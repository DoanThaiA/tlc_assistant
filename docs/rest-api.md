# Trang web và REST API

## Trang web và REST API

Cùng một server, cùng domain:

| URL | Dùng cho |
|---|---|
| `https://<domain>/` | Trang web: Bàn điều hành, Trợ lý AI, tình trạng dữ liệu, ai chưa nộp, xem/thêm/sửa/xoá báo cáo (kèm văn bản file đính kèm), **hội thoại Zalo (được trả lời / chỉ đọc)**, **lịch sử trả lời của trợ lý**, quản lý nhân viên, nhập CSV, nhật ký nhập |
| `https://<domain>/mcp` | MCP cho Claude (cần API key) |
| `https://<domain>/api/*` | REST API của giao diện |
| `https://<domain>/ingest` | Apps Script đẩy mail |

**Đăng nhập:** một trang duy nhất, nhập tên đăng nhập + mật khẩu; vai trò lấy theo tên đăng nhập.

| Vai trò | Tên đăng nhập | Quyền |
|---|---|---|
| Quản trị viên | `admin` | Toàn quyền, tạo / khoá / xoá tài khoản người dùng (tab **Tài khoản**) |
| Người dùng | do admin đặt | Email, Zalo, việc, lịch tự động, cấu hình, hỏi trợ lý. API trả 403 với quản lý tài khoản, sửa hướng dẫn và dữ liệu riêng của CEO: `/api/dashboard`, `/api/metrics`, `/api/meetings`, `/api/journal`, `/api/customers`, `/api/cash`, `/api/insights`, `/api/sources` |

Mật khẩu **ban đầu** của `admin` là `ADMIN_PASSWORD` trong `.env` (để trống = một API key trong `MCP_API_KEYS`);
`deploy.sh` tự sinh và in ra cuối quá trình cài. Sau khi admin bấm **Đổi mật khẩu** trên web, mật khẩu (băm scrypt) nằm
trong CSDL và `ADMIN_PASSWORD` không còn tác dụng. Đổi / đặt lại mật khẩu hoặc khoá tài khoản sẽ đăng xuất mọi phiên cũ.
Quên mật khẩu admin: `docker compose exec app email-report-mcp reset-password admin`.

**Tab "Hướng dẫn sử dụng"** (`/#/guide`): admin bấm **Chỉnh sửa** để sửa, thêm, xoá, sắp xếp mục và
chèn ảnh ngay trên trang (lưu trong CSDL). Bản mặc định ở `src/email_report_mcp/guide/content.py`; đã sửa trên trang thì
thay đổi ở file này không hiện ra cho tới khi bấm **Khôi phục mặc định**. Gmail, tài
khoản Zalo, người hỗ trợ admin nhập ngay trên trang (lưu trong CSDL, không nằm trong mã nguồn).

Phiên đăng nhập lưu trong cookie HttpOnly
(mặc định 12 giờ, đổi bằng `ADMIN_SESSION_HOURS`). Cookie chỉ mở được `/api/*`, không dùng thay API key cho `/mcp`.
Sai mật khẩu 10 lần trong 10 phút thì tên đăng nhập đó bị khoá tạm với IP đó (50 lần: khoá cả IP).

**REST API** (cookie phiên, hoặc header `Authorization: Bearer <API key>`; body dạng JSON):

| Phương thức & đường dẫn | Chức năng |
|---|---|
| `POST /api/login` `{username, password}` · `POST /api/logout` · `GET /api/me` | Đăng nhập / đăng xuất / thông tin phiên |
| `POST /api/account/password` `{current_password, new_password}` | Tự đổi mật khẩu |
| `GET/POST /api/users` · `PUT/DELETE /api/users/{id}` `{username, name, password, active}` | Tài khoản người dùng (admin) |
| `GET /api/guide` · `GET /api/guide/edit` · `PUT /api/guide` `{version, chapters}` · `DELETE /api/guide` · `POST /api/guide/preview` · `POST /api/guide/images` `{data}` · `PUT /api/guide/info` | Hướng dẫn sử dụng: xem (mọi tài khoản), sửa / khôi phục mặc định / tải ảnh / thông tin truy cập (admin) |
| `GET /api/dashboard` · `GET /api/metrics/series?code=&days=` | Nội dung Bàn điều hành, số liệu theo ngày |
| `POST /api/assistant/ask` `{text, thread_id}` · `GET /api/assistant/threads/{id}/stream` (SSE) | Hỏi trợ lý, nhận câu trả lời chạy dần |
| `POST /api/assistant/threads/{id}/decide` `{item_id, approve, edits}` · `POST …/stop` | Duyệt / bỏ qua một hành động, dừng lượt đang chạy |
| `POST /api/assistant/export` `{format: docx\|pdf, title, text}` | Văn bản trợ lý soạn (Markdown đơn giản) thành file Word / PDF, không lưu lại |
| `GET /api/meetings/{id}/export?format=docx\|pdf` | Hồ sơ họp, hoặc biên bản nếu đã họp, thành file (admin) |
| `GET /api/assistant/threads` · `GET/PUT/DELETE /api/assistant/threads/{id}` | Danh sách, xem, đổi tên / ghim, xoá hội thoại (riêng từng tài khoản) |
| `POST /api/assistant/event` `{text}` | Extension báo có tin Zalo (API key, cần `ASSISTANT_AUTOMATION=1`) |
| `GET /api/overview` · `GET /api/submissions?date=` · `GET /api/stats?date_from=&date_to=` · `GET /api/imports` | Tổng quan, ai đã/chưa nộp, thống kê, nhật ký nhập |
| `GET /api/reports?q=&date_from=&date_to=&employee=&source=&limit=&offset=` | Danh sách báo cáo (lọc, tìm không dấu, phân trang) |
| `POST /api/reports` · `GET/PUT/DELETE /api/reports/{id}` · `POST /api/reports/delete` `{ids}` | Thêm / xem / sửa / xoá / xoá hàng loạt |
| `GET /api/employees?q=&include_inactive=` · `POST /api/employees` · `GET/PUT/DELETE /api/employees/{id}` | Quản lý nhân viên |
| `POST /api/employees/import` `{csv}` | Nhập nhân viên từ CSV (`email,name,department`) |
| `GET /api/reports?status=pending` · `POST /api/reports/review` `{decisions}` · `GET /api/reports/{id}/thread` | Chờ duyệt, duyệt giữ/loại, xem luồng |
| `GET/PUT /api/rules` `{filter_rules, categories}` | Quy tắc lọc và danh mục phân loại |
| `POST /api/reports/purge-discarded` `{older_than_days}` | Dọn dấu vết email đã loại |
| `GET /api/replies?q=&conversation_id=&status=&asker=&date_from=&date_to=&limit=&offset=` · `GET /api/replies/{id}` | Lịch sử câu hỏi / câu trả lời của trợ lý trên Zalo, chi tiết kèm email / tin Zalo nguồn |
| `GET /api/replies/stats?date_from=&date_to=` | Thống kê trả lời (theo trạng thái, ngày, hội thoại, người hỏi, thời gian phản hồi) |
| `GET/POST /api/zalo/conversations` · `PUT/DELETE /api/zalo/conversations/{id}` `{name, kind, mode, allowed_askers, note}` | Hội thoại Zalo: `mode` = `reply` (trợ lý được trả lời) / `read` (chỉ đọc) / `off` (ngừng theo dõi) |
| `GET/PUT /api/zalo/rules` `{rules}` | Quy tắc thu thập & trả lời Zalo |

**Tab "Nhóm Zalo"** (`/#/zalo`): tự cấu hình trợ lý được gửi tin ở đâu. Mỗi hội thoại (nhóm chat hoặc nhắn riêng) có
một chế độ:

| Chế độ | Trợ lý làm gì |
|---|---|
| **Trợ lý được trả lời** | Đọc và trả lời khi có người hỏi — nơi duy nhất trợ lý gửi tin. Nhắn riêng: bắt buộc khai báo người được hỏi (CEO). Nhóm: để trống "Ai được hỏi" = mọi thành viên |
| **Chỉ đọc** | Đọc, lưu thông tin công việc, không bao giờ gửi tin |
| **Ngừng theo dõi** | Không quét nữa; tin đã lưu và lịch sử trả lời vẫn giữ |

Tên hội thoại phải gõ đúng như hiển thị trên Zalo Web. Thay đổi có hiệu lực ở lượt định kỳ kế tiếp. Xoá hội thoại là
xoá luôn tin đã lưu và lịch sử trả lời của nó — muốn giữ dữ liệu thì chọn "Ngừng theo dõi". Cuối trang có ô sửa
**quy tắc thu thập & trả lời Zalo** (nút "Khôi phục mặc định" điền lại quy tắc gốc).

**Tab "Trợ lý trả lời"** (`/#/replies`): mỗi câu hỏi trợ lý nhận trên Zalo — ai hỏi, ở hội thoại nào, lúc nào, trợ lý
trả lời gì (nguyên văn), sau bao lâu, dựa trên email / tin Zalo nào, hoặc vì sao bỏ qua. Có thẻ tổng hợp (số câu hỏi,
đã trả lời, bỏ qua, thời gian phản hồi trung vị), biểu đồ theo ngày (bấm cột để lọc ngày đó), thống kê theo hội thoại
và người hỏi, tìm không dấu trong câu hỏi / câu trả lời. Câu "Dở dang" = trợ lý đã nhận quá 30 phút mà chưa ghi kết quả.
