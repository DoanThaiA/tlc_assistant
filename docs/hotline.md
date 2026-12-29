# Sổ ca Hotline

## Sổ ca Hotline → Google Sheet

Mỗi phản ánh lỗi / sự cố sản phẩm trong nhóm Zalo **Hotline - Xử lý phản hồi tức thời** được hệ thống tự ghi thành
một dòng trong file **Tổng hợp xử lý vấn đề phát sinh-hotline**, giữ đúng các cột của file: STT, Ngày nhận, Người
báo, Mã SP, Nội dung vấn đề, Bộ phận phụ trách, Nguyên nhân, Tình trạng phản hồi, Ghi chú, Ngày phản hồi, Số ngày phản
hồi.

Luồng:

1. Tin nhóm Hotline được lưu như mọi nhóm theo dõi. Khi quét tin (`quet_viec` / lượt định kỳ), Claude nhận được
   `hotline` (nhóm nào là Hotline, quy tắc ghi ca, các ca đang mở) và gọi `save_hotline_cases` cho lỗi mới,
   `update_hotline_case` khi nhà máy phản hồi, nêu nguyên nhân, hướng xử lý hoặc báo xong.
2. Ngày phản hồi = giờ gửi của **tin phản hồi đầu tiên** của nhà máy / QA (`response_zalo_id`). Máy chủ tự tính
   *Tình trạng phản hồi* và *Số ngày phản hồi*.
3. Apps Script `apps-script/Hotline.gs` chạy mỗi 15 phút: `GET /hotline/sync` lấy ca mới / vừa đổi, thêm dòng cuối bảng
   (STT tiếp theo, chép định dạng dòng trên) hoặc cập nhật dòng cũ, rồi `POST /hotline/sync` báo đã ghi.
   - Cập nhật chỉ ghi vào ô còn trống hoặc ô vẫn đúng giá trị hệ thống ghi lần trước: QA tự sửa ô nào thì **giữ
     nguyên** ô đó.
   - Dòng bị xoá khỏi bảng thì không tạo lại.
   - Trang ẩn `_hotline_sync` lưu mã ca (`HL-<số>`) ↔ STT. Đừng xoá trang này.

Cài đặt:

1. **Chuyển file sang Google Sheets.** Apps Script chỉ ghi được vào Google Sheets, không ghi vào `.xlsx`. Mở file →
   *Tệp → Lưu dưới dạng Google Trang tính*. Từ đó cả nhóm dùng file mới, có thể chuyển file `.xlsx` cũ vào thư mục lưu
   trữ.
2. Tài khoản chạy Apps Script (tài khoản Gmail đang chạy `Code.gs`) phải có quyền **chỉnh sửa** file Google Sheets mới.
3. Trong project Apps Script đang có `Code.gs`: *+ → Script* đặt tên `Hotline`, dán nội dung `apps-script/Hotline.gs`.
4. *Project Settings → Script properties*: thêm `HOTLINE_SHEET_ID` = link hoặc ID của file Google Sheets.
   `SERVER_URL` và `API_KEY` dùng chung với `Code.gs`. Tên trang mặc định là `DATA Tổng hợp hotline`; tên khác thì
   thêm `HOTLINE_SHEET_NAME`.
5. Chọn hàm `setupHotline` → *Run* → cấp quyền. Log in ra dòng tiêu đề, các cột nhận được và STT lớn nhất. Từ đó tự
   chạy mỗi 15 phút. `testHotline()` kiểm tra lại, `removeHotlineTriggers()` dừng.

Nhóm nào là Hotline: mặc định mọi nhóm có tên chứa "hotline" (không dấu), lưu ở cài đặt `hotline_config`.

```
GET  /hotline/sync?limit=50   -> {"columns": [...], "items": [{"id", "code": "HL-7", "rev", "stt", "values": {"Ngày nhận": "2026-12-17", ...}}], "remaining"}
POST /hotline/sync            {"done": [{"id": 7, "rev": 2, "stt": 63}]}
```

Kiểm thử: `uv run python tests/hotline_test.py`.
