# Zalo, công việc và lịch tự động

## Theo dõi Zalo

Zalo cá nhân không có API đọc tin, nên Claude Desktop dùng **Claude in Chrome** mở `chat.zalo.me`.

- **Nhóm theo dõi:** đọc và chọn tin có **thông tin công việc** (tiến độ, số liệu, vướng mắc, quyết định, khách
  hàng, lịch...) theo quy tắc, gắn phân loại / tóm tắt / tag / cờ *quan trọng* rồi lưu. Tin trò chuyện thường không lưu.
  Không trả lời câu hỏi ở đây.
- **Hội thoại trả lời** (`reply=true`): nhắn riêng với CEO, hoặc nhóm trợ lý. Trợ lý trả lời câu hỏi / yêu cầu, có nêu nguồn.
- **Nhắn chủ động** (`notify`, mặc định bật cho mọi hội thoại đang theo dõi): trợ lý được gửi **tin nhắc việc** (việc
  được giao trong hội thoại đó) và **tin nhắn hộ** khi CEO ra lệnh ("em nhắn nhóm BLĐ nhắc Dũng, Hướng lịch họp").
  Tắt ở tab *Nhóm Zalo* nếu không muốn trợ lý nhắn vào nhóm nào.

**Bảng dữ liệu**

| Bảng | Nội dung |
|---|---|
| `zalo_conversations` | Hội thoại theo dõi: `kind` (group / direct), `watch` (quét), `reply` + `allowed_askers` (CEO nhắn riêng, hoặc nhóm trợ lý), ghi chú, mốc tin cuối đã đọc |
| `zalo_messages` (+ `zalo_messages_fts`) | Thông tin công việc thu thập được: nhóm, người gửi, thời điểm, nguyên văn, phân loại (dùng chung danh mục với email), tóm tắt, tag, `important` |
| `zalo_replies` | Câu hỏi đã hỏi trên Zalo (CEO / thành viên nhóm trợ lý): hỏi gì, đã trả lời gì, nguồn (email / tin Zalo); chống trả lời 2 lần |
| `zalo_outbox` | Hàng đợi tin gửi lên Zalo: trả lời, nhắn hộ, nhắc việc, báo quá hạn, điểm việc, kết quả việc của trợ lý |

Quy tắc thu thập + trả lời lưu trong `app_settings` (khoá `zalo_rules`), xem / sửa bằng `update_zalo_rules`.
Zalo có thể hạn chế tài khoản gửi tin tự động quá nhiều — trợ lý chỉ nhắn khi được hỏi, khi tới giờ nhắc việc,
hoặc khi CEO ra lệnh; mỗi hội thoại tối đa 6 tin chủ động / giờ (đổi trong *Cài đặt nhắc việc*).

> **Nâng cấp từ bản cũ:** quy tắc Zalo cũ ghi "nhóm chỉ đọc, không bao giờ nhắn". Vào trang quản trị → *Nhóm Zalo* →
> quy tắc → **Khôi phục mặc định** → **Lưu** để trợ lý biết được nhắn hộ / nhắc việc (chưa từng sửa quy tắc thì tự dùng bản mới).

## Công việc & nhắc việc

Trợ lý ghi nhận việc từ 3 nguồn: sếp giao trong nhóm Zalo, email có việc cần làm, và lệnh CEO nhắn trợ lý. Máy chủ
(không phải Claude) giữ đồng hồ: tự lên lịch nhắc, báo quá hạn, gửi điểm việc — nên nhắc đúng giờ kể cả khi lượt
Claude chạy trễ.

| Loại | Ví dụ | Ai được nhắc |
|---|---|---|
| `giao_viec` | "Dũng gửi báo giá Hoà Phát trước 5h chiều thứ 6" | Người làm, @ trong nhóm đã giao; quá hạn báo CEO |
| `sep_can_lam` | Email xin CEO duyệt đề xuất | CEO (chat riêng) |
| `cho_phan_hoi` | "Chờ Infoplus gửi lại hợp đồng" | CEO |
| `tro_ly_lam` | "17h tổng hợp doanh số tuần gửi anh" | Tới giờ trợ lý tự làm rồi gửi kết quả |
| `nhac_hen` | "Nhắc BLĐ họp giao ban 9h sáng mai" | Hội thoại được chỉ định, trước giờ hẹn 15 phút |

**Luồng chính**

1. Lượt định kỳ / khi có @ trợ lý: Claude đọc tin, gặp câu giao việc → `save_tasks` (người làm, hạn quy đổi ra giờ cụ
   thể, nguồn). Máy chủ khớp tên với danh sách nhân viên (cột *Tên trên Zalo*), chống trùng, tính mốc nhắc.
   Tên mơ hồ / thiếu hạn → *Cần xác nhận*, chưa nhắc.
2. CEO nhắn "em nhắn nhóm BLĐ ..." → Claude soạn tin, `send_zalo_message(conversation="Ban Lãnh Đạo...", mentions=[...])`
   → tin vào hàng đợi; chỉ CEO (và người trong *Người được ra lệnh*) mới được nhắn hộ sang hội thoại khác.
3. Máy chủ (mỗi 30 giây): tới mốc nhắc thì xếp tin nhắc; quá hạn 30 phút chưa xong thì báo CEO; 08:00 điểm việc,
   17:30 tổng kết; không nhắn 21:00–07:30 và Chủ nhật (trừ nhắc hẹn).
4. Chrome extension lấy tin trong hàng đợi và gửi lên Zalo (hoặc Claude in Chrome nếu chọn *Claude* trong cài đặt).
5. Người làm báo "xong rồi", CEO nhắn "xong #12" / "dời #12 sang thứ 2" → `update_task`.

**Hợp đồng với Chrome extension** (header `Authorization: Bearer <MCP_API_KEY>`, như `/ingest`)

```http
POST /api/outbox/claim            {"limit": 5, "worker": "ext-may-ceo", "conversation": "(tuỳ chọn)"}
→ {"items": [{"id": 12, "conversation": "Ban Lãnh Đạo...", "kind": "relay", "text": "...", "mentions": ["Dũng TLC"]}]}

POST /api/outbox/{id}/result      {"status": "sent"}            # hoặc {"status": "failed", "error": "..."}
```

Tin đã lấy được giữ 5 phút (không ai khác lấy). Gửi lỗi tự thử lại tối đa 3 lần; tin nhắc quá 4 giờ chưa gửi được
thì bỏ. Trả lời (`reply`) và nhắn hộ (`relay`) được lấy trước tin nhắc. Extension nên: gõ `@` + tên trong `mentions`
rồi chọn đúng người trong danh sách gợi ý của Zalo, xuống dòng bằng Shift+Enter, rồi báo kết quả.

### Chạy theo sự kiện (routine Claude gọi qua API, không cần lượt 15 phút)

Một routine Claude (cloud, trigger **API**, connector TLC Assistant) nhận mọi sự kiện. Có 3 nguồn gọi:

| Ai gọi | Khi nào | Tin gửi routine |
|---|---|---|
| Chrome extension | Có người @ trợ lý trong nhóm / nhắn riêng | Tin Zalo (hội thoại, người gửi, giờ, nội dung) |
| Máy chủ | Tới giờ việc CEO giao cho trợ lý (`tro_ly_lam`) | `[SỰ KIỆN: viec_tro_ly] task_id=7 ...` |
| Máy chủ | Có tin Zalo mới đã lưu / email chờ lọc (tối đa 1 lần / 30 phút, ngoài giờ yên lặng) | `[SỰ KIỆN: quet_viec] ...` |

Routine luôn gọi `get_instructions(event=...)` trước: các bước nằm trên máy chủ nên sửa quy trình không cần sửa
routine. Ô *Instructions* của routine chỉ cần đoạn ngắn — chép ở trang quản trị → *Việc & nhắc việc* → *Cài đặt nhắc
việc* → **Sao chép** (hoặc `get_instructions(event="routine")`).

Cấu hình máy chủ (`.env`): `ROUTINE_WEBHOOK_URL` = URL API trigger của routine (dạng
`https://api.anthropic.com/v1/claude_code/routines/trig_.../fire`), `ROUTINE_WEBHOOK_TOKEN` = token của trigger —
cùng URL / token extension đang dùng. Máy chủ gửi `POST {"text": "..."}` kèm `Authorization: Bearer <token>`,
`anthropic-version: 2023-06-01`, `anthropic-beta: experimental-cc-routine-2026-04-01`; header khác thì đặt trong
`ROUTINE_WEBHOOK_HEADERS` (JSON, ghi đè). Gọi lỗi: việc của trợ lý thử lại sau 5 / 10 phút (tối đa 3 lần, ghi vào
lịch sử việc), quét việc thử lại ở nhịp sau. Không đặt `ROUTINE_WEBHOOK_URL` thì hai sự kiện của máy chủ không chạy.

Quét việc: máy chủ nhớ mốc id tin Zalo đã quét (lần đầu = tin mới nhất, không quét lại lịch sử); routine lấy tin bằng
`get_unscanned_messages`, ghi việc bằng `save_tasks` / `update_task`, rồi `mark_messages_scanned`. Tin trong chat riêng
với CEO không quét (lệnh ở đó đã xử lý khi extension gọi). Lượt quét cũng lọc luôn email chờ duyệt.

Trên trang quản trị: tab **Việc & nhắc việc** (lọc, thêm / sửa / đánh dấu xong, lịch sử nhắc, cài đặt nhắc việc và
quy tắc nhận diện việc) và **Hàng đợi gửi** (xem, huỷ, gửi lại).

## Lịch tự động (báo cáo định kỳ gửi CEO)

Trợ lý tự gửi CEO các báo cáo theo giờ cố định, mặc định vào chat riêng với CEO trên Zalo. Máy chủ giữ đồng hồ: tới giờ
thì tạo một **lượt chạy** và gọi routine Claude với `[SỰ KIỆN: lich_dinh_ky] run_id=N`. Routine lấy các bước bằng
`get_instructions(event="lich_dinh_ky", run_id=N)` (máy chủ soạn sẵn theo loại lịch, khoảng dữ liệu và nơi gửi), tra
cứu bằng các tool có sẵn, gửi kết quả bằng `send_zalo_message(..., run_id=N)` (hàng đợi, extension gửi lên Zalo), rồi
gọi `finish_schedule_run`.

| Loại (preset) | Giờ mặc định | Nội dung | Dữ liệu từ |
|---|---|---|---|
| `diem_tin_sang` Điểm tin sáng | 07:45 | Email + Zalo qua đêm, việc hôm nay, việc quá hạn | 17h ngày làm việc trước |
| `canh_bao_quan_trong` Cảnh báo tin quan trọng | 10:00, 14:00, 16:30 | Tin gấp / sự cố / khiếu nại / xin ý kiến mới — không có gì thì **không gửi** | Lượt trước (lần đầu 3 giờ) |
| `viec_can_xu_ly` Việc chờ CEO quyết | 13:30 | Đề xuất, xin duyệt, việc cần CEO xác nhận — không có thì không gửi | Lượt trước (lần đầu 72 giờ) |
| `nhac_nop_bao_cao` Ai chưa nộp báo cáo | 09:00 | Ai chưa nộp báo cáo ngày (trước 12h: ngày làm việc trước) | — |
| `tong_hop_ngay` Tổng hợp cuối ngày | 18:00 | Báo cáo trong ngày, việc xong / phát sinh / trễ | 0h hôm nay |
| `thong_ke_tuan` Tổng kết tuần | Thứ Sáu 17:30 | Nộp báo cáo, email theo nhóm, Zalo theo nhóm, việc trong tuần | Thứ Hai tuần đó |
| `custom` Tuỳ chỉnh | 08:00 | Theo yêu cầu riêng ghi trong lịch | Lượt trước (lần đầu 24 giờ) |

Sáu lịch mẫu (trừ `custom`) được tạo sẵn ở trạng thái **tắt**. Bật, sửa giờ / ngày / nơi gửi ở tab **Lịch tự động**
trên trang quản trị, hoặc CEO nhắn trợ lý ("mỗi sáng 7h45 gửi anh điểm tin", "tắt cảnh báo", "lịch nào đang chạy").
Lịch gửi vào nhóm khác chat CEO chỉ tạo / bật được từ trang quản trị hoặc theo lệnh của CEO (`reply_id`).

Các quy tắc an toàn:

- Lượt chạy chỉ gửi được vào đúng hội thoại của lịch. Lượt chỉ mở trong 3 giờ. Không báo `done` khi chưa gửi tin nào.
- Máy chủ dừng hoặc chậm quá 90 phút thì **bỏ** lượt lỡ, không gửi báo cáo cũ.
- Gọi routine lỗi thì thử lại sau 5 rồi 10 phút. Lượt không có kết quả sau 3 giờ thì đóng (`expired`).

**Ai gọi routine** (máy chủ tự chọn, hai bên không gọi trùng vì lượt bị khoá khi một bên nhận):

| Cách | Khi nào | Cấu hình |
|---|---|---|
| Máy chủ | Có `ROUTINE_WEBHOOK_URL` | `.env` như mục trên |
| Chrome extension Zalo → Claude (Maria) ≥ 2.12 | Không có webhook; extension lấy lượt mỗi phút, gọi routine qua cầu nối cục bộ | Popup extension: token routine, ô "Lấy lịch tới giờ…" bật |
| Lượt định kỳ 15 phút | Không có cả hai | `start_cycle.schedule_runs_due` |

API cho extension (khoá API như `/api/outbox/*`):

```
POST /api/schedules/claim             {"limit": 3, "worker": "extension"}   -> {"items": [{"run_id", "schedule", "slot", "attempts", "text"}]}
POST /api/schedules/runs/{id}/fired   {"ok": true, "session_url": "..."}    # hoặc {"ok": false, "error": "HTTP 429"} -> máy chủ xếp lại
```

Trang quản trị (REST): `GET/POST /api/schedules`, `PUT/DELETE /api/schedules/{id}`, `POST /api/schedules/{id}/run`
(chạy ngay), `GET /api/schedules/runs`, `GET /api/schedules/runs/{id}`, `POST /api/schedules/runs/{id}/close`.
Dòng lệnh: `email-report-mcp schedules` (danh sách lịch), `email-report-mcp run-schedule <id>` (chạy ngay, máy chủ tự
gọi routine), `email-report-mcp routine-test` (gửi `[SỰ KIỆN: kiem_tra]` tới `ROUTINE_WEBHOOK_URL`).

### Chạy luồng từ đầu đến cuối

1. **Máy chủ:** cập nhật code lên VPS (`bash deploy.sh update`). Bảng lịch được tạo tự động và giữ dữ liệu cũ.
2. **Trang quản trị → Nhóm Zalo:** có hội thoại nhắn riêng với CEO, đã bật trả lời và nhắn chủ động, `allowed_askers`
   là CEO. Đây là nơi nhận báo cáo.
3. **Routine Claude:** dùng một routine trigger API, chỉ gắn connector TLC Assistant. Ô Instructions dán prompt nhận các sự
   kiện `lich_dinh_ky` / `viec_tro_ly` / `quet_viec` / `kiem_tra` / tin @Maria. Lấy prompt ở trang quản trị → *Cài đặt
   nhắc việc* → **Sao chép**, hoặc dùng bản đầy đủ trong `ZaloBridge\app\routine-tlc-prompt.md`. Tạo token: Edit → Trigger
   → **+ API** → **Generate token**.
4. **Người gọi routine** (chọn một):
   - **Extension:** dán token vào popup, bấm **Lưu** rồi **Gọi thử routine**.
   - **Máy chủ:** đặt `ROUTINE_WEBHOOK_URL` và `ROUTINE_WEBHOOK_TOKEN`, rồi chạy `email-report-mcp routine-test`.
5. **Tab Lịch tự động:** bật lịch cần dùng. Ô **Gọi routine** phải hiện "Extension" hoặc "Máy chủ". Bấm **Chạy ngay**
   một lịch: lượt chuyển *Đã gọi routine* rồi *Xong*, và CEO nhận tin trên Zalo sau ít phút. Lượt lỗi thì bấm vào lượt
   đó để xem lỗi và link phiên Claude.

### Ảnh trong tin Zalo

Ảnh có thông tin công việc (chụp bảng tính, chứng từ, hoá đơn, phiếu giao / nhận, màn hình số liệu, biên bản) được
đọc theo 2 lớp. Ảnh vui, selfie, sticker thì bỏ qua.

1. **Claude** nhìn ảnh trên màn hình, ghi **1 câu mô tả** (vd "ảnh chụp bảng doanh số tuần 45"), rồi lấy **link
   ảnh** (thẻ `<img>`, CDN `*.zdn.vn`) và gửi kèm tin trong `save_zalo_messages` (`images: [{url, description}]`).
2. **Máy chủ** tải ảnh về ngay, nhưng chỉ từ các tên miền trong `ZALO_IMAGE_HOSTS` và không đi theo chuyển hướng
   ra tên miền khác. Sau đó đưa ảnh vào **hàng đợi OCR** dùng chung với file đính kèm email (cùng giới hạn lượt
   OCR.space mỗi ngày). Chữ đọc được sẽ tìm được bằng `search_zalo` và xem đủ bằng `get_zalo_messages` (trường
   `images`). Ảnh gốc xoá ngay sau khi OCR xong.
3. **Máy chủ không tải được** ảnh (link cần đăng nhập Zalo / hết hạn / chỉ có `blob:`, hoặc chưa bật OCR): kết quả
   trả về `images_to_read`. Claude tự mở ảnh to ra, đọc chữ / số liệu rồi gọi `save_zalo_image_text`, tối đa ~10 ảnh
   mỗi lượt để không kéo dài lượt 15 phút.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `ZALO_IMAGE_HOSTS` | `zdn.vn,zadn.vn,zalo.me` | Tên miền (kể cả tên miền con) máy chủ được phép tải ảnh |
| `ZALO_IMAGE_MAX_BYTES` | 15 MB | Ảnh lớn hơn thì bỏ, để Claude tự đọc |
| `ZALO_IMAGE_TIMEOUT` | 20 | Số giây chờ tải mỗi ảnh |

Ảnh Zalo được gửi tới OCR.space giống file đính kèm email. Bảng `zalo_images` lưu mô tả, chữ đọc được, nguồn
(`ocr` / `claude`) và trạng thái của từng ảnh. Xoá tin hoặc hội thoại thì ảnh bị xoá theo.
