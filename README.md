# Trợ lý CEO

Trang web trợ lý AI cho giám đốc: đọc email báo cáo và các nhóm Zalo công việc, tóm tắt việc cần chú ý, trả lời câu hỏi có
dẫn nguồn, giao việc, nhắn Zalo và gửi báo cáo định kỳ. Mọi việc có tác động ra ngoài đều chờ người dùng duyệt.

| Trang | Dùng để làm gì |
|---|---|
| **Bàn điều hành** | Việc gấp, việc chờ quyết (duyệt ngay tại chỗ), 5 chỉ số kinh doanh, tin quan trọng, ca Hotline, nghe hoặc in bản tin |
| **Trợ lý AI** | Hỏi đáp chạy chữ dần, thấy từng bước tra cứu, có bảng, biểu đồ, nguồn bấm được, thẻ duyệt, nói bằng giọng |
| **Lịch họp** | Lịch tuần, báo trùng giờ, gợi ý giờ trống, hồ sơ trước cuộc họp, biên bản tách thành việc, nhắc trước giờ |
| **Rủi ro & dự báo** | Rủi ro chấm bằng số liệu, dòng tiền từng ngày và thử giả định, dự báo tháng, tải việc từng người |
| **Khách hàng** | Mức cần quan tâm của từng khách kèm lý do, hồ sơ gom email, Zalo, việc, ca Hotline |
| **Kết nối dữ liệu** | Đồng bộ CRM, kế toán (bản demo: mô phỏng), đối chiếu với số trong báo cáo, duyệt số xưởng, cơ hội bán hàng |
| **Sổ CEO** | Quyết định (lý do, kỳ vọng, ngày nhìn lại), ghi chú, điều dặn trợ lý |
| **Việc & nhắc việc**, **Lịch tự động** | Bảng việc, nhắc theo hạn, báo cáo định kỳ |
| **Kho dữ liệu**, **Cài đặt** | Email, tin Zalo, lịch sử trả lời, hàng đợi gửi, quy tắc, nhân viên, tài khoản, hướng dẫn |
| **Kịch bản demo**, **Cách hoạt động**, **Zalo mô phỏng** | Chỉ có ở bản demo |

## Chạy bản demo

Bấm đúp `demo.cmd` (Windows), hoặc:

```bash
uv run email-report-mcp demo --open
```

Mở http://127.0.0.1:8765. Lần đầu chương trình tạo một công ty mẫu: 15 nhân viên, 75 ngày email và số liệu, gần 150 tin
Zalo trong 7 hội thoại, 25 khách hàng và nhà cung cấp, việc, lịch họp kèm tài liệu, dòng tiền, ca Hotline, lịch báo cáo. Chạy đủ mọi trang khi chưa nối Claude hay CRM. Dữ liệu nằm riêng ở `data/demo.db`, không đụng dữ liệu thật; không cần đăng nhập và chỉ
mở được từ chính máy này. Không có tin nào được gửi ra ngoài: Zalo trong bản demo là màn hình mô phỏng.

- Trang **Kịch bản demo** có sẵn 13 cảnh, bấm là chạy. Trang **Cách hoạt động** có sơ đồ và câu trả lời cho những điều người xem hay hỏi.
- Nạp lại dữ liệu mẫu theo ngày hôm nay: nút trên trang Kịch bản demo, hoặc `email-report-mcp demo --reset`.
- Đổi cổng: `--port 9000`.

## Nối Claude

Chưa nối thì trợ lý chạy **chế độ mô phỏng**: tra cứu thật trên dữ liệu, nhưng chỉ hiểu các kiểu câu quen thuộc và câu trả lời
ghép theo khuôn. Để hỏi tự do, nối Claude API trên máy chạy chương trình rồi khởi động lại:

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

`ant auth login` mở trình duyệt để đăng nhập **Claude Console** (tài khoản riêng, khác claude.ai). Máy chủ / Docker thì tạo khoá
trong Console và đặt `ANTHROPIC_API_KEY` trong `.env`. Phí tính theo lượng dùng vào tài khoản Console.

| Biến trong `.env` | Ý nghĩa |
|---|---|
| `LLM_PROVIDER` | `auto` (mặc định): có đăng nhập thì dùng Claude, không thì mô phỏng. `anthropic`, `offline`: ép một bên |
| `LLM_MODEL` | Mặc định `claude-opus-5-6`. Mô hình này yêu cầu tổ chức lưu dữ liệu 30 ngày (không dùng được với zero data retention) |
| `LLM_EFFORT` | Mức suy nghĩ: `low`, `medium` (mặc định), `high`, `xhigh`, `max` |
| `ASSISTANT_AUTOMATION` | `1`: trợ lý trong máy chủ tự trả lời Zalo, chạy lịch, quét việc. Xem [Trợ lý tự làm việc](#trợ-lý-tự-làm-việc) |
| `COMPANY_NAME` | Tên công ty hiện trên trang |
| `HOLIDAYS` | Ngày nghỉ, cách nhau dấu phẩy: `MM-DD` (hằng năm) hoặc `YYYY-MM-DD`. Dùng khi tìm giờ trống, tính ngày làm việc, ai chưa nộp báo cáo |

Khi bộ lọc an toàn từ chối một câu, API tự thử mô hình dự phòng (`fallbacks`, bật sẵn trong `assistant/claude.py`).

## Trợ lý tự làm việc

Đặt `ASSISTANT_AUTOMATION=1` thì máy chủ tự xử lý, không cần Claude Desktop hay routine bên ngoài:

| Sự kiện | Trợ lý làm |
|---|---|
| `tin_zalo` | Trả lời câu hỏi trên Zalo ở hội thoại được phép. Extension gửi `POST /api/assistant/event` `{"text": "..."}` kèm API key |
| `lich_dinh_ky` | Soạn và gửi báo cáo khi tới giờ [lịch tự động](docs/zalo-va-viec.md#lịch-tự-động-báo-cáo-định-kỳ-gửi-ceo) |
| `viec_tro_ly` | Làm việc CEO giao cho trợ lý |
| `quet_viec` | Ghi việc, ca Hotline từ tin Zalo mới; lọc email chờ |

Mặc định là `0`, và khi có `ROUTINE_WEBHOOK_URL` thì máy chủ vẫn gọi routine như trước, để hệ thống đang chạy không trả lời hai
lần. Extension Zalo hiện có gọi routine của Anthropic; muốn chuyển hẳn sang máy chủ này thì phải trỏ extension về địa chỉ trên.

## CRM và kế toán

Bản demo có CRM và phần mềm kế toán mô phỏng (`demo/external.py`). Bản thật chưa nối phần mềm nào; khi đó phần này đứng yên và
số liệu vẫn nhập như trước. Để nối: viết một lớp có `fetch(cursor)` trả về các bản ghi mô tả trong `sources/connectors.py`, rồi
gọi `set_connectors([...])` lúc khởi động. Đồng bộ chỉ đọc, chạy 15 phút một lần, lỗi giữa chừng thì không ghi gì.

## Cấu trúc mã nguồn

```
src/email_report_mcp/
  server.py, config.py, clock.py     khởi động, xác thực, cấu hình, đồng hồ (test đặt giờ được)
  assistant/   trợ lý AI
    engine.py      một lượt hỏi đáp: gọi LLM, chạy công cụ, dừng chờ duyệt, phát sự kiện
    toolbox.py     công cụ trợ lý dùng được; việc có tác động ra ngoài thì cần duyệt
    claude.py      gọi Claude; offline.py: chế độ mô phỏng, cùng giao diện (provider.py)
    automation.py  tự làm việc theo sự kiện; brief.py: nội dung Bàn điều hành
  db/          email, nhân viên, tìm kiếm, thống kê      zalo/    hội thoại, tin, trả lời
  tasks/       việc, nhắc việc, hàng đợi gửi             metrics.py  số liệu kinh doanh
  ceo/         lịch họp, sổ CEO, khách hàng, dòng tiền, rủi ro và dự báo (chỉ dùng trên trang web, chưa mở qua MCP)
  sources/     đồng bộ CRM, kế toán; đọc số trong báo cáo; đối chiếu
  schedules.py, hotline.py, ocr.py, ingest.py, attachments.py
  mcp_tools/   tool MCP cho Claude bên ngoài (/mcp)      webapi/  REST API của trang web
  demo/        công ty mẫu, kịch bản, Zalo mô phỏng      guide/   trang Hướng dẫn sử dụng
  web/         giao diện: index.html, css/, js/ (ES module, không cần build), js/views/ mỗi trang một file
```

Vòng gọi Claude viết trực tiếp trên Messages API, chạy trong máy chủ này, vì việc duyệt từng hành động và dữ liệu đều nằm ở đây.

## Cài đặt & chạy bản thật

Cần Python 3.11+ và [uv](https://docs.astral.sh/uv/).

```bash
uv sync
```

```bash
cp .env.example .env
```

```bash
uv run email-report-mcp gen-key
```

Dán key vừa sinh vào `MCP_API_KEYS` trong `.env`. Nạp danh sách nhân viên (không bắt buộc, nhưng cần để biết ai chưa nộp):

```bash
uv run email-report-mcp import-employees employees.example.csv
```

```bash
uv run email-report-mcp serve
```

Trang web: `http://127.0.0.1:8000/`. Endpoint MCP: `http://127.0.0.1:8000/mcp`. Kiểm tra sống: `GET /health`.

Có hai cách gửi API key: header `Authorization: Bearer <key>` (hoặc `X-API-Key`), hoặc query `?key=<key>`.
claude.ai không cho đặt header nên dùng cách thứ hai.

## Tài liệu chi tiết

| Tài liệu | Nội dung |
|---|---|
| [Triển khai](docs/trien-khai.md) | Đưa lên VPS bằng Docker, tên miền, HTTPS, sao lưu, cập nhật |
| [Gmail](docs/gmail.md) | Apps Script lấy email, thư chuyển tiếp, file đính kèm, OCR |
| [Zalo, việc, lịch](docs/zalo-va-viec.md) | Theo dõi nhóm, nhắc việc, routine, lịch tự động, ảnh trong tin |
| [Sổ ca Hotline](docs/hotline.md) | Ghi ca lỗi sản phẩm sang Google Sheet |
| [REST API](docs/rest-api.md) | Các API của trang web |
| [MCP](docs/mcp.md) | Dùng từ Claude Desktop, claude.ai: kết nối, tác vụ 15 phút, danh sách tool |

## Khác

```bash
uv run python tests/run_all.py
```

Chạy mọi bài test song song, khoảng nửa phút; thêm từ khoá để chạy riêng, vd `tests/run_all.py tasks zalo`. Test dựng máy chủ
thật trên CSDL tạm, dịch vụ ngoài (Claude, OCR.space, routine) đều dùng máy chủ giả nên không tốn lượt. `assistant_test.py` lo
phần trợ lý, `regressions_test.py` giữ các lỗi đã sửa không quay lại.

Muốn nạp dữ liệu cũ từ file JSON (mảng object cùng cấu trúc với body của `/ingest`):

```bash
uv run email-report-mcp import-json du_lieu.json
```

## Hướng nâng cấp

- OAuth thay cho API key trên URL.
- Tìm kiếm ngữ nghĩa bằng embedding.
- Chuyển CSDL sang PostgreSQL khi có nhiều người dùng.
- Phân quyền xem theo phòng ban.
