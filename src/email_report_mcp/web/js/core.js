/* Nền chung: tạo DOM an toàn, gọi API, định dạng, thông báo, hộp thoại. */

export const $ = (sel, root = document) => root.querySelector(sel);
export const state = { me: null, overview: null, cats: [] };
export const isAdmin = () => !!state.me && state.me.role === "admin";
export const STATUS_LABEL = { kept: "Đã lưu", pending: "Chờ duyệt", discarded: "Đã loại" };
export const STATUS_BADGE = { kept: "ok", pending: "warn", discarded: "danger" };

/* ------------------------------------------------------------------ */
/* Tiện ích                                                            */
/* ------------------------------------------------------------------ */
/** Tạo phần tử DOM an toàn (text luôn qua textContent, không dùng innerHTML). */
export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "dataset") Object.assign(el.dataset, v);
    else if (k in el && !["list", "form", "style"].includes(k)) el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat(4)) {
    if (c == null || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

/** app.js gắn vào: vẽ lại trang hiện tại, về màn hình đăng nhập. leave: việc dọn khi rời trang (đóng luồng, dừng hẹn giờ). */
export const hooks = { route: () => {}, unauthorized: () => {}, leave: [] };
export const route = () => hooks.route();

export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

export async function api(method, path, body) {
  const opt = { method, credentials: "same-origin", headers: {} };
  if (body !== undefined) {
    opt.headers["Content-Type"] = "application/json";
    opt.body = JSON.stringify(body);
  }
  const res = await fetch(path, opt);
  let data = null;
  try { data = await res.json(); } catch { /* không phải JSON */ }
  if (res.status === 401 && path !== "/api/login") {
    hooks.unauthorized();
    throw new ApiError(401, "Phiên đăng nhập đã hết hạn");
  }
  if (!res.ok) throw new ApiError(res.status, (data && data.message) || `Lỗi ${res.status}`);
  return data;
}

export function qs(params) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== "" && v != null) p.set(k, v);
  const s = p.toString();
  return s ? "?" + s : "";
}

export function toast(msg, isError = false) {
  const t = h("div", { class: "toast" + (isError ? " error" : "") }, msg);
  $("#toasts").append(t);
  setTimeout(() => t.remove(), isError ? 6000 : 3000);
}

export function fail(e) {
  if (e instanceof ApiError && e.status === 401) return;
  toast(e.message || String(e), true);
}

export const initials = (name) => (name || "?").trim().split(/\s+/).slice(-2).map((w) => w[0]).join("").toUpperCase();
export const pad = (n) => String(n).padStart(2, "0");
export function fmtDate(iso) {
  if (!iso) return "";
  const [y, m, d] = iso.slice(0, 10).split("-");
  return `${d}/${m}/${y}`;
}
export function fmtDateTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
export const WEEKDAYS = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"];
export const WEEKDAYS_LONG = ["Chủ nhật", "Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy"];
export function longDate(iso) {
  const d = new Date(iso + "T00:00:00");
  return `${WEEKDAYS_LONG[d.getDay()]}, ${fmtDate(iso)}`;
}
export function addDays(iso, n) {
  const d = new Date(iso + "T00:00:00");
  d.setDate(d.getDate() + n);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
/** ISO có múi giờ -> giá trị cho <input type=datetime-local> (giờ trên máy người dùng). */
export function toLocalInput(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return "";
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
export function fromLocalInput(v) {
  if (!v) return null;
  const d = new Date(v);
  const off = -d.getTimezoneOffset();
  const sign = off >= 0 ? "+" : "-";
  return `${v}:00${sign}${pad(Math.floor(Math.abs(off) / 60))}:${pad(Math.abs(off) % 60)}`;
}

/** Tải file máy chủ tạo ra. Có body thì gửi POST. */
export async function download(path, body) {
  const res = await fetch(path, body ? { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { credentials: "same-origin" });
  if (res.status === 401) { hooks.unauthorized(); throw new ApiError(401, "Phiên đăng nhập đã hết hạn"); }
  if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).message || `Lỗi ${res.status}`);
  const name = decodeURIComponent((res.headers.get("Content-Disposition") || "").split("filename*=UTF-8''")[1] || "van-ban");
  const a = h("a", { href: URL.createObjectURL(await res.blob()), download: name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

/** Nội dung file dạng base64, để gửi trong JSON. */
export async function fileBase64(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let bin = "";
  for (let i = 0; i < bytes.length; i += 32768) bin += String.fromCharCode(...bytes.subarray(i, i + 32768));
  return btoa(bin);
}
export const fmtSize = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1).replace(".", ",")} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

export function debounce(fn, ms = 350) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

/* Danh mục phân loại + số email chờ duyệt (dùng chung các trang) */
export async function loadMeta() {
  const ov = await api("GET", "/api/overview");
  state.overview = ov;
  state.cats = ov.category_list || [];
  setPendingBadge(ov.pending);
  return ov;
}
export function setPendingBadge(n) {
  const b = $("#pending-count");
  b.textContent = n > 999 ? "999+" : String(n || "");
  b.hidden = !n;
}
export const CAT_SHORT = {
  bao_cao_ngay: "Báo cáo ngày", giao_viec: "Giao việc", khach_hang: "Khách hàng", du_an: "Dự án",
  tai_chinh: "Tài chính", nhan_su: "Nhân sự", hop_lich: "Họp & lịch", thi_truong: "Thị trường",
  he_thong: "Hệ thống", khac: "Khác",
};
/** Nhãn ngắn của nhóm phân loại: tên quen thuộc, hoặc phần đầu của mô tả, hoặc mã. */
export function catLabel(code) {
  if (!code || code.startsWith("(")) return "Chưa phân loại";
  if (CAT_SHORT[code]) return CAT_SHORT[code];
  const c = (state.cats || []).find((x) => x.code === code);
  const head = c && c.name ? c.name.split(/[,:;(—–]| - /)[0].trim() : "";
  if (head && head.length <= 22) return head;
  const t = code.replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
}
export function catName(code) {
  const c = state.cats.find((x) => x.code === code);
  return c ? c.name : catLabel(code);
}
export function catSelect(value, attrs = {}, withEmpty = false) {
  return h("select", attrs,
    withEmpty ? h("option", { value: "" }, "Tất cả nhóm") : null,
    state.cats.map((c) => h("option", { value: c.code, selected: c.code === value, title: c.name }, catLabel(c.code))));
}
export function tagChips(tags) {
  return tags && tags.length ? h("div", { class: "tags" }, tags.map((t) => h("span", { class: "tag" }, "#" + t))) : null;
}

/* ------------------------------------------------------------------ */
/* Hộp thoại                                                           */
/* ------------------------------------------------------------------ */
export const modal = $("#modal");
export function openModal({ title, body, footer, wide }) {
  const box = $("#modal-body");
  box.replaceChildren(
    h("div", { class: "modal-head" },
      h("h1", {}, title),
      h("button", { class: "btn ghost sm", type: "button", "aria-label": "Đóng", onclick: askClose }, "✕")),
    h("div", { class: "modal-body" }, body),
    footer ? h("div", { class: "modal-foot" }, footer) : "",
  );
  modal.style.width = wide ? "min(920px, calc(100vw - 32px))" : "";
  if (!modal.open) modal.showModal();
}
export function closeModal() { state.unsaved = null; if (modal.open) modal.close(); }
/** Người dùng đóng hộp thoại (✕, Huỷ, Esc, bấm ra ngoài): hỏi lại nếu đang có nội dung chưa lưu. */
export function askClose() {
  if (state.unsaved && state.unsaved() && !window.confirm("Nội dung chưa lưu sẽ bị mất. Đóng?")) return;
  closeModal();
}
modal.addEventListener("click", (e) => { if (e.target === modal) askClose(); });
modal.addEventListener("cancel", (e) => { if (state.unsaved) { e.preventDefault(); askClose(); } });
window.addEventListener("beforeunload", (e) => { if (modal.open && state.unsaved && state.unsaved()) e.preventDefault(); });

export function confirmBox(title, message, okLabel = "Xoá") {
  return new Promise((resolve) => {
    let done = false;
    const finish = (v) => { if (!done) { done = true; resolve(v); closeModal(); } };
    openModal({
      title,
      body: h("p", {}, message),
      footer: [
        h("button", { class: "btn", type: "button", onclick: () => finish(false) }, "Huỷ"),
        h("button", { class: "btn danger solid", type: "button", onclick: () => finish(true) }, okLabel),
      ],
    });
    modal.addEventListener("close", () => finish(false), { once: true });
  });
}
