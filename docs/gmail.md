# Lấy email từ Gmail

## Tự động lấy mail từ Gmail (Apps Script)

Script [apps-script/Code.gs](../apps-script/Code.gs) chạy trong chính tài khoản Gmail nhận báo cáo. Server **phải có URL HTTPS
công khai** (xem [Triển khai](trien-khai.md)), vì script chạy trên máy chủ của Google.

1. Đăng nhập Gmail nhận báo cáo, mở https://script.google.com → **New project** → xoá nội dung mẫu, dán toàn bộ `Code.gs`.
2. **Project Settings** (bánh răng) → **Script properties** → thêm:
   - `SERVER_URL` = `https://mcp.congty.vn` (không cần `/mcp`)
   - `API_KEY` = một key trong `MCP_API_KEYS`
3. Quay lại **Editor**, chọn hàm `setup` → **Run** → cấp quyền. Nếu Google báo "chưa xác minh", chọn
   *Advanced → Go to … (unsafe)*; đây là script của chính bạn.
4. Xem **Executions** để thấy log, ví dụ `Đã gửi: {"inserted":3,...}`. Từ đây script tự chạy mỗi phút.

Cách script chạy:

- Lấy mail theo `CONFIG.SEARCH_QUERY` (cú pháp tìm kiếm Gmail). Mặc định lấy mọi mail đến, chỉ bỏ sẵn
  Đã gửi/Nháp/Spam/Thùng rác và tab Quảng cáo/Mạng xã hội/Diễn đàn; phần lọc còn lại do Claude làm.
  Muốn chỉ lấy mail báo cáo: `subject:("báo cáo" OR report) -in:sent`.
- Chỉ lấy email mới hơn mốc lần trước (quét lùi thêm `OVERLAP_SECONDS` để không sót). Lần đầu lấy 7 ngày gần nhất (`INITIAL_DAYS_BACK`).
- Mỗi email trong một luồng được lưu riêng, kèm `thread_id` để `get_thread` ghép lại cuộc trao đổi.
- Bỏ qua email do chính tài khoản này gửi (`EXCLUDE_SELF`). Luồng đã gửi sang server được gắn nhãn `MCP/Đã gửi`.
- Nếu server lỗi, mốc không bị đẩy lên nên lượt sau gửi lại, và Google sẽ email thông báo lỗi.
- File đính kèm được gửi kèm nội dung (xem [File đính kèm](#file-đính-kèm)); mỗi lần gửi tối đa ~14 MB nên lô có
  file lớn tự chia nhỏ.

Các hàm khác:

- `testConnection`: kiểm tra URL và key.
- `resetCheckpoint`: quét lại từ đầu; server tự bỏ email trùng.
- `backfillAttachments`: gửi lại nội dung file đính kèm của email **đã nhập trước đây** (mặc định 30 ngày,
  `BACKFILL_DAYS`). Server chỉ bổ sung văn bản file cho email đã có, không tạo trùng, bỏ qua email đã loại. Mỗi lần chạy
  ~4,5 phút; chạy lại tới khi log báo `Đã xong`. `resetBackfill` để quét lại từ đầu.
- `backfillEmails`: gửi lại **toàn bộ** email đã nhập trong `BACKFILL_DAYS` ngày để server bổ sung phần trước đây đọc
  thiếu: thư chuyển tiếp bị mất thư gốc, file `.doc` / `.rtf` / `.eml` / `.msg` / `.zip`, địa chỉ người gửi lưu kèm
  dấu nháy. Server chỉ cập nhật khi nội dung mới **dài hơn** bản đã lưu, không tạo trùng, bỏ qua email đã loại. Chạy
  lại tới khi log báo `Đã xong` (`body_updated` = số email được bổ sung nội dung).
- `removeTriggers`: dừng tự động.

**Cập nhật script cũ:** dán đè toàn bộ `Code.gs` mới, lưu, rồi chạy `backfillEmails` (không cần chạy lại `setup`,
trigger cũ tự dùng code mới).

### Thư chuyển tiếp (forward)

- **Chuyển tiếp thường** (Gmail "Forwarded message", Outlook `Fw:` với khối `From: / Sent: / To: / Subject:`,
  Apple Mail "Begin forwarded message", Outlook tiếng Việt `Từ: / Đã gửi:`): nội dung lưu gồm lời nhắn của người
  chuyển tiếp, dòng `===== THƯ ĐƯỢC CHUYỂN TIẾP =====`, rồi **toàn bộ thư gốc** (người gửi gốc, ngày, tiêu đề, nội dung,
  kể cả chuỗi trao đổi cũ bên trong). File đính kèm của thư gốc đi kèm thư chuyển tiếp nên được đọc như thường.
- **Chuyển tiếp dưới dạng tệp đính kèm** (`.eml` / `.msg`): đọc người gửi, ngày, tiêu đề, nội dung thư gốc và **cả
  file đính kèm bên trong** (mỗi file thành 1 mục riêng tên `<thư> › <file>`). Nếu Gmail không liệt kê thư đính kèm
  trong `getAttachments()`, script gửi kèm nguyên bản thư (`raw_message`) để server tự tách.
- **Thư trả lời** (`Re:`, kể cả `RE: Fw:`): như trước, bỏ phần thư cũ được trích dẫn (thư cũ thường đã có riêng trong
  luồng, xem bằng `get_thread`).

**Giới hạn của Google:** tổng thời gian chạy trigger mỗi ngày là 90 phút với Gmail cá nhân, 6 giờ với Google Workspace.
Quét mỗi 1 phút tốn khoảng 30–50 phút/ngày. Với Gmail cá nhân nên đặt `TRIGGER_MINUTES: 5` cho an toàn,
rồi chạy lại `setup`.

### File đính kèm

Apps Script gửi nội dung file (base64) cho các định dạng server đọc được; server trích **văn bản** rồi lưu vào email
(không lưu file gốc). Văn bản file được đưa vào tìm kiếm toàn văn, `get_pending_emails` (đoạn đầu, để lọc),
`get_report` (đầy đủ), `get_reports_content`, `search_reports` (đoạn trích ghi rõ `[Đính kèm tên-file]`).

| Định dạng | Đọc được |
|---|---|
| PDF | Có lớp chữ (xuất từ Word/Excel…). PDF **scan ảnh** → OCR (xem dưới) |
| Word `.docx` `.docm` `.dotx` | Đoạn văn + bảng theo đúng thứ tự, cả bảng lồng, khung chữ (text box), content control, chú thích; bỏ chữ đã xoá (track changes) |
| Word 97-2003 `.doc` | Văn bản + bảng (`ô | ô`), chú thích, khung chữ |
| PowerPoint `.pptx` | Chữ từng slide (cả hình nhóm), bảng, ghi chú người thuyết trình |
| Excel `.xlsx` `.xlsm` `.xltx` `.xls` | Từng sheet (cả sheet ẩn), mỗi dòng `ô | ô | ô` (giá trị đã tính của công thức, ô % hiện `87.5%`), tối đa 5.000 dòng/sheet |
| OpenDocument `.odt` `.ods` `.odp`, RTF | Văn bản + bảng |
| Thư `.eml` / `.msg` (thư chuyển tiếp dạng tệp đính kèm) | Người gửi, ngày, tiêu đề, nội dung + từng file bên trong |
| `.zip` | Danh sách file + đọc từng file bên trong (tối đa 30 file) |
| CSV, TXT, MD, JSON, XML, HTML | Văn bản |
| Ảnh `.jpg` `.png` `.gif` `.bmp` `.tiff` `.webp` | OCR (xem dưới). Ảnh < 15 KB (logo, chữ ký) bỏ qua |
| `.ppt` đời cũ, `.heic`, `.rar` / `.7z`, file có mật khẩu | Chỉ lưu tên file, ghi rõ lý do |

Định dạng được nhận theo **nội dung file** chứ không chỉ theo đuôi: file đặt sai đuôi / không có đuôi, "file Excel"
thật ra là bảng HTML (phần mềm kế toán xuất ra) vẫn đọc đúng.

Giới hạn: file > 10 MB (Apps Script, `ATTACHMENT_MAX_BYTES`) hoặc > 15 MB (server) chỉ lưu tên; văn bản mỗi file tối
đa 60.000 ký tự. Trang quản trị hiện từng file kèm trạng thái đọc và văn bản trích được.

**OCR (PDF scan, ảnh chụp chứng từ)** bằng [OCR.space](https://ocr.space/ocrapi) — bật khi có `OCR_SPACE_API_KEY`
trong `.env` (để trống = tắt). OCR chạy **nền theo hàng đợi**: mail được lưu ngay, file ở trạng thái
`đang chờ OCR`, vài giây – vài phút sau có văn bản (tìm kiếm được, Claude đọc được). Nội dung file gốc chỉ giữ tạm
trong bảng `ocr_queue` tới khi OCR xong; mail bị loại thì xoá luôn. Lưu ý: file được gửi lên máy chủ của OCR.space.

- PDF được coi là scan khi gần như không có lớp chữ (< 30 ký tự/trang); tách thành từng phần `OCR_PDF_PAGES` trang,
  tối đa `OCR_MAX_PAGES` trang/file. Trang quá lớn: lấy ảnh trong trang, nén rồi OCR.
- Ảnh lớn hơn `OCR_MAX_BYTES` tự thu nhỏ / nén JPEG.
- Đếm lượt mỗi ngày, chạm `OCR_DAILY_LIMIT` thì chờ sang ngày sau; OCR.space từ chối (hết lượt / sai key) thì tạm
  dừng 1 giờ, file vẫn nằm trong hàng đợi. Lỗi khác thử lại 4 lần (2 phút → 4 giờ).
- Trang **Tổng quan** hiện số file đang chờ OCR và số lượt đã dùng hôm nay.

| Biến `.env` | Mặc định | Ý nghĩa |
|---|---|---|
| `OCR_SPACE_API_KEY` | (trống) | Key OCR.space. Trống = tắt OCR |
| `OCR_ENGINE` | `2` | Engine 2 tự nhận diện tiếng Việt. Engine 3 chính xác hơn, gói miễn phí 1.000 lượt/tháng |
| `OCR_MAX_BYTES` | `1000000` | Dung lượng tối đa mỗi lần gửi (gói miễn phí 1 MB) |
| `OCR_PDF_PAGES` | `3` | Số trang PDF mỗi lần gửi (gói miễn phí 3) |
| `OCR_DAILY_LIMIT` | `450` | Số lượt tối đa mỗi ngày (gói miễn phí 500/ngày/IP) |
| `OCR_MAX_PAGES` | `30` | Số trang OCR tối đa mỗi file PDF |
| `OCR_MIN_IMAGE_BYTES` | `15000` | Ảnh nhỏ hơn coi là logo / chữ ký, bỏ qua |

Endpoint dùng chung cho mọi nguồn đẩy dữ liệu khác:

```
POST /ingest
Authorization: Bearer <API_KEY>
{"source": "gmail", "reports": [ { sender_email, sender_name, subject, body, sent_at, message_id, thread_id, attachments... } ]}
```

`attachments`: danh sách tên file, hoặc object `{name, mime_type, size, data}` (`data` = base64) /
`{name, text}` (văn bản tự trích) / `{name, skipped: "too_large"}`. Gửi lại email đã có (cùng `message_id`) kèm nội
dung file thì server bổ sung văn bản file (`attachments_updated` trong kết quả).
