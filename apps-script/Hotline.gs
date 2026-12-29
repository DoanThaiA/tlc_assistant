/**
 * Ghi SỔ CA HOTLINE từ máy chủ trợ lý vào Google Sheet "Tổng hợp xử lý vấn đề phát sinh-hotline".
 *
 * Máy chủ (Claude quét tin nhóm Zalo "Hotline - Xử lý phản hồi tức thời") giữ danh sách ca lỗi / phản hồi sản phẩm.
 * Script này chạy mỗi 15 phút: lấy các ca mới / vừa đổi (GET /hotline/sync), thêm dòng mới cuối bảng (STT tiếp theo)
 * hoặc cập nhật dòng cũ, rồi báo lại máy chủ (POST /hotline/sync).
 *
 * Nguyên tắc ghi:
 *   - Khớp cột theo TÊN tiêu đề (STT, Ngày nhận, Người báo, Mã SP, Nội dung vấn đề, Bộ phận phụ trách, Nguyên nhân,
 *     Tình trạng phản hồi, Ghi chú, Ngày phản hồi, Số ngày phản hồi) — không phân biệt dấu, đổi thứ tự cột vẫn đúng.
 *     Chỉ đọc khối tiêu đề liền nhau bắt đầu từ ô "STT" (bảng tổng hợp bên phải không bị đụng tới).
 *   - Dòng mới lấy định dạng + danh sách chọn của dòng dữ liệu cuối cùng.
 *   - Cập nhật ca cũ: chỉ ghi vào ô còn trống hoặc ô vẫn giữ đúng giá trị hệ thống ghi lần trước. Ô người dùng đã tự
 *     sửa thì GIỮ NGUYÊN. Dòng đã bị xoá khỏi bảng thì không tạo lại.
 *   - Sheet ẩn "_hotline_sync" lưu mã ca (HL-…) ↔ STT và giá trị đã ghi — đừng xoá.
 *
 * Cài đặt (chi tiết trong docs/hotline.md):
 *   1. File phải là Google Sheets (mở file .xlsx → Tệp → Lưu dưới dạng Google Trang tính). Tài khoản chạy script phải
 *      có quyền chỉnh sửa file đó.
 *   2. Dán file này vào CÙNG project Apps Script với Code.gs (dùng chung SERVER_URL, API_KEY), hoặc một project mới
 *      rồi thêm SERVER_URL, API_KEY vào Script properties.
 *   3. Script properties → thêm HOTLINE_SHEET_ID = ID (hoặc cả đường link) của Google Sheet.
 *      Tuỳ chọn HOTLINE_SHEET_NAME (mặc định "DATA Tổng hợp hotline").
 *   4. Chọn hàm setupHotline → Run → cấp quyền. Từ đó tự chạy mỗi HOTLINE.TRIGGER_MINUTES phút.
 * Tiện ích: testHotline() kiểm tra kết nối + đọc tiêu đề; syncHotline() chạy ngay; removeHotlineTriggers() dừng.
 */

const HOTLINE = {
  SHEET_NAME: 'DATA Tổng hợp hotline',
  TRIGGER_MINUTES: 15,
  STATE_SHEET: '_hotline_sync',
  BATCH: 50,
  MAX_ROUNDS: 10,
};

function setupHotline() {
  removeHotlineTriggers();
  ScriptApp.newTrigger('syncHotline').timeBased().everyMinutes(HOTLINE.TRIGGER_MINUTES).create();
  testHotline();
  syncHotline();
  console.log('Đã cài trigger ghi sổ Hotline mỗi ' + HOTLINE.TRIGGER_MINUTES + ' phút.');
}

function removeHotlineTriggers() {
  ScriptApp.getProjectTriggers()
    .filter(function (t) { return t.getHandlerFunction() === 'syncHotline'; })
    .forEach(function (t) { ScriptApp.deleteTrigger(t); });
}

function testHotline() {
  const cfg = hotlineConfig_();
  const sh = hotlineSheet_(cfg);
  const layout = hotlineLayout_(sh);
  console.log('Sheet "' + sh.getName() + '": tiêu đề ở dòng ' + layout.headerRow + ', cột: ' +
    Object.keys(layout.cols).join(' | ') + '. STT lớn nhất: ' + layout.maxStt + ' (dòng ' + layout.lastSttRow + ').');
  const data = hotlineGet_(cfg, 1);
  const missing = data.columns.filter(function (c) { return !(c in layout.cols); });
  if (missing.length) console.warn('Sheet thiếu cột (sẽ bỏ qua): ' + missing.join(', '));
  console.log('Kết nối máy chủ OK. Số ca chờ ghi: ' + data.remaining);
}

function syncHotline() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(30000)) return;
  try {
    const cfg = hotlineConfig_();
    const sh = hotlineSheet_(cfg);
    const ss = sh.getParent();
    const tz = ss.getSpreadsheetTimeZone();
    const layout = hotlineLayout_(sh);
    const state = hotlineState_(ss);
    let total = 0;
    for (let round = 0; round < HOTLINE.MAX_ROUNDS; round++) {
      const data = hotlineGet_(cfg, HOTLINE.BATCH);
      if (!data.items.length) break;
      const done = data.items.map(function (item) {
        return { id: item.id, rev: item.rev, stt: hotlineWrite_(sh, layout, state, item, data.columns, tz) };
      });
      SpreadsheetApp.flush();
      hotlinePost_(cfg, done);
      total += done.length;
      if (data.items.length < HOTLINE.BATCH) break;
    }
    if (total) console.log('Đã ghi ' + total + ' ca Hotline vào Sheet.');
  } finally {
    lock.releaseLock();
  }
}

// ---------------------------------------------------------------------------

function hotlineConfig_() {
  const props = PropertiesService.getScriptProperties();
  const url = (props.getProperty('SERVER_URL') || '').replace(/\/+$/, '').replace(/\/mcp$/, '');
  const key = props.getProperty('API_KEY') || '';
  const rawId = (props.getProperty('HOTLINE_SHEET_ID') || '').trim();
  const m = rawId.match(/\/d\/([\w-]+)/);
  const sheetId = m ? m[1] : rawId;
  if (!url || !key || !sheetId) {
    throw new Error('Thiếu SERVER_URL, API_KEY hoặc HOTLINE_SHEET_ID trong Project Settings → Script properties.');
  }
  return { url: url, key: key, sheetId: sheetId,
           sheetName: props.getProperty('HOTLINE_SHEET_NAME') || HOTLINE.SHEET_NAME };
}

function hotlineSheet_(cfg) {
  let ss;
  try {
    ss = SpreadsheetApp.openById(cfg.sheetId);
  } catch (e) {
    throw new Error('Không mở được Google Sheet ' + cfg.sheetId + ' (file phải là Google Sheets — không phải .xlsx — ' +
      'và tài khoản này có quyền chỉnh sửa): ' + e.message);
  }
  const sh = ss.getSheetByName(cfg.sheetName);
  if (!sh) throw new Error('Không có trang "' + cfg.sheetName + '" trong file ' + ss.getName());
  return sh;
}

function hotlineFetch_(cfg, method, path, body) {
  const opts = { method: method, muteHttpExceptions: true, headers: { Authorization: 'Bearer ' + cfg.key } };
  if (body) {
    opts.contentType = 'application/json';
    opts.payload = JSON.stringify(body);
  }
  const res = UrlFetchApp.fetch(cfg.url + path, opts);
  if (res.getResponseCode() !== 200) {
    throw new Error(method + ' ' + path + ' lỗi HTTP ' + res.getResponseCode() + ': ' + res.getContentText());
  }
  return JSON.parse(res.getContentText());
}

function hotlineGet_(cfg, limit) {
  return hotlineFetch_(cfg, 'get', '/hotline/sync?limit=' + limit);
}

function hotlinePost_(cfg, done) {
  return hotlineFetch_(cfg, 'post', '/hotline/sync', { done: done });
}

function hotlineFold_(s) {
  return String(s == null ? '' : s).normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .replace(/[đĐ]/g, 'd').toLowerCase().replace(/\s+/g, ' ').trim();
}

/** Vị trí khối bảng: dòng tiêu đề, cột theo tên, STT -> dòng. */
function hotlineLayout_(sh) {
  const lastRow = Math.max(sh.getLastRow(), 1);
  const lastCol = Math.min(Math.max(sh.getLastColumn(), 1), 60);
  const top = sh.getRange(1, 1, Math.min(15, lastRow), lastCol).getDisplayValues();
  let headerRow = 0, startCol = 0;
  for (let r = 0; r < top.length && !headerRow; r++) {
    for (let c = 0; c < top[r].length; c++) {
      if (hotlineFold_(top[r][c]) === 'stt') { headerRow = r + 1; startCol = c + 1; break; }
    }
  }
  if (!headerRow) throw new Error('Không tìm thấy ô tiêu đề "STT" trong 15 dòng đầu của trang ' + sh.getName());
  const names = [];
  for (let c = startCol - 1; c < top[headerRow - 1].length && top[headerRow - 1][c] !== ''; c++) {
    names.push(top[headerRow - 1][c]);
  }
  const layout = { headerRow: headerRow, startCol: startCol, width: names.length, cols: {}, folded: {},
                   sttRow: {}, maxStt: 0, lastSttRow: headerRow };
  names.forEach(function (n, i) { layout.folded[hotlineFold_(n)] = i; });
  const n = Math.max(lastRow - headerRow, 0);
  layout.rows = n ? sh.getRange(headerRow + 1, startCol, n, names.length).getValues() : [];
  layout.rows.forEach(function (row, i) {
    const v = row[0];
    if (typeof v === 'number' && v > 0) {
      layout.sttRow[v] = headerRow + 1 + i;
      if (v > layout.maxStt) layout.maxStt = v;
      layout.lastSttRow = headerRow + 1 + i;
    }
  });
  return layout;
}

/** Chỉ số cột (0 = cột STT) của một tên cột máy chủ, hoặc -1. */
function hotlineCol_(layout, name) {
  const f = hotlineFold_(name);
  if (!(name in layout.cols)) layout.cols[name] = f in layout.folded ? layout.folded[f] : -1;
  return layout.cols[name];
}

function hotlineState_(ss) {
  let sh = ss.getSheetByName(HOTLINE.STATE_SHEET);
  if (!sh) {
    sh = ss.insertSheet(HOTLINE.STATE_SHEET);
    sh.appendRow(['Mã ca', 'STT', 'Giá trị đã ghi (JSON) — trang này do script ghi sổ Hotline dùng, đừng sửa / xoá']);
    sh.hideSheet();
  }
  const map = {};
  const n = sh.getLastRow() - 1;
  if (n > 0) {
    sh.getRange(2, 1, n, 3).getValues().forEach(function (r, i) {
      if (!r[0]) return;
      let last = {};
      try { last = JSON.parse(r[2] || '{}'); } catch (e) { last = {}; }
      map[r[0]] = { row: i + 2, stt: r[1], last: last };
    });
  }
  return { sheet: sh, map: map };
}

function hotlineSaveState_(state, code, stt, last) {
  const rec = state.map[code];
  const vals = [[code, stt, JSON.stringify(last)]];
  if (rec) {
    state.sheet.getRange(rec.row, 1, 1, 3).setValues(vals);
    rec.stt = stt; rec.last = last;
  } else {
    state.sheet.appendRow(vals[0]);
    state.map[code] = { row: state.sheet.getLastRow(), stt: stt, last: last };
  }
}

/** Giá trị đưa vào ô: 'YYYY-MM-DD' -> ngày. */
function hotlineCell_(v) {
  if (typeof v === 'string') {
    const m = v.match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (m) return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  }
  return v;
}

/** Giá trị ô quy về chuỗi để so sánh với giá trị đã ghi lần trước. */
function hotlineKey_(v, tz) {
  if (v instanceof Date) return Utilities.formatDate(v, tz, 'yyyy-MM-dd');
  return String(v == null ? '' : v).trim();
}

/** Ghi một ca. Trả về STT của dòng trong Sheet (null nếu dòng đã bị xoá khỏi bảng). */
function hotlineWrite_(sh, layout, state, item, columns, tz) {
  const rec = state.map[item.code];
  const stt = rec ? rec.stt : item.stt;
  const last = rec ? rec.last : {};
  const fields = columns.filter(function (c) { return hotlineCol_(layout, c) > 0; });

  if (stt) {
    const row = layout.sttRow[stt];
    if (!row) {
      console.warn('Ca ' + item.code + ': không còn dòng STT ' + stt + ' trong bảng — bỏ qua.');
      return null;
    }
    const cur = sh.getRange(row, layout.startCol, 1, layout.width).getValues()[0];
    const written = {};
    fields.forEach(function (c) {
      const i = hotlineCol_(layout, c);
      const want = item.values[c];
      const now = hotlineKey_(cur[i], tz);
      const mine = c in last ? last[c] : '';
      if (now === '' || now === mine) {
        if (now !== hotlineKey_(want, tz)) sh.getRange(row, layout.startCol + i).setValue(hotlineCell_(want));
        written[c] = hotlineKey_(want, tz);
      } else {
        written[c] = mine;  // người dùng đã tự sửa: giữ nguyên, lần sau vẫn không ghi đè
      }
    });
    hotlineSaveState_(state, item.code, stt, written);
    return stt;
  }

  // Ca mới: dòng trống đầu tiên sau dòng có STT cuối cùng
  let row = layout.lastSttRow + 1;
  while (true) {
    const existing = layout.rows[row - layout.headerRow - 1];
    if (!existing || existing.slice(1).every(function (v) { return v === '' || v === null; })) break;
    row++;
  }
  const idx = row - layout.headerRow - 1;
  const newStt = layout.maxStt + 1;
  const values = new Array(layout.width).fill('');
  values[0] = newStt;
  const written = {};
  fields.forEach(function (c) {
    values[hotlineCol_(layout, c)] = hotlineCell_(item.values[c]);
    written[c] = hotlineKey_(item.values[c], tz);
  });
  const target = sh.getRange(row, layout.startCol, 1, layout.width);
  if (layout.lastSttRow > layout.headerRow) {
    const src = sh.getRange(layout.lastSttRow, layout.startCol, 1, layout.width);
    src.copyTo(target, SpreadsheetApp.CopyPasteType.PASTE_FORMAT, false);
    src.copyTo(target, SpreadsheetApp.CopyPasteType.PASTE_DATA_VALIDATION, false);
  }
  target.setValues([values]);
  // cập nhật bố cục trong bộ nhớ cho ca tiếp theo
  layout.rows[idx] = values;
  layout.sttRow[newStt] = row;
  layout.maxStt = newStt;
  layout.lastSttRow = row;
  hotlineSaveState_(state, item.code, newStt, written);
  return newStt;
}
