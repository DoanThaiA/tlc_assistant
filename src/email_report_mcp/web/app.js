/* Trang quản trị báo cáo ngày — JS thuần, không phụ thuộc thư viện ngoài. */
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const state = { me: null, overview: null, cats: [] };
const isAdmin = () => !!state.me && state.me.role === "admin";
const STATUS_LABEL = { kept: "Đã lưu", pending: "Chờ duyệt", discarded: "Đã loại" };
const STATUS_BADGE = { kept: "ok", pending: "warn", discarded: "danger" };

/* ------------------------------------------------------------------ */
/* Tiện ích                                                            */
/* ------------------------------------------------------------------ */
/** Tạo phần tử DOM an toàn (text luôn qua textContent, không dùng innerHTML). */
function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "dataset") Object.assign(el.dataset, v);
    else if (k in el && !["list", "form", "style"].includes(k)) el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c == null || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

async function api(method, path, body) {
  const opt = { method, credentials: "same-origin", headers: {} };
  if (body !== undefined) {
    opt.headers["Content-Type"] = "application/json";
    opt.body = JSON.stringify(body);
  }
  const res = await fetch(path, opt);
  let data = null;
  try { data = await res.json(); } catch { /* không phải JSON */ }
  if (res.status === 401 && path !== "/api/login") {
    showLogin();
    throw new ApiError(401, "Phiên đăng nhập đã hết hạn");
  }
  if (!res.ok) throw new ApiError(res.status, (data && data.message) || `Lỗi ${res.status}`);
  return data;
}

function qs(params) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== "" && v != null) p.set(k, v);
  const s = p.toString();
  return s ? "?" + s : "";
}

function toast(msg, isError = false) {
  const t = h("div", { class: "toast" + (isError ? " error" : "") }, msg);
  $("#toasts").append(t);
  setTimeout(() => t.remove(), isError ? 6000 : 3000);
}

function fail(e) {
  if (e instanceof ApiError && e.status === 401) return;
  toast(e.message || String(e), true);
}

const initials = (name) => (name || "?").trim().split(/\s+/).slice(-2).map((w) => w[0]).join("").toUpperCase();
const pad = (n) => String(n).padStart(2, "0");
function fmtDate(iso) {
  if (!iso) return "";
  const [y, m, d] = iso.slice(0, 10).split("-");
  return `${d}/${m}/${y}`;
}
function fmtDateTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
const WEEKDAYS = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"];
const WEEKDAYS_LONG = ["Chủ nhật", "Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy"];
function longDate(iso) {
  const d = new Date(iso + "T00:00:00");
  return `${WEEKDAYS_LONG[d.getDay()]}, ${fmtDate(iso)}`;
}
function addDays(iso, n) {
  const d = new Date(iso + "T00:00:00");
  d.setDate(d.getDate() + n);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
/** ISO có múi giờ -> giá trị cho <input type=datetime-local> (giờ trên máy người dùng). */
function toLocalInput(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return "";
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
function fromLocalInput(v) {
  if (!v) return null;
  const d = new Date(v);
  const off = -d.getTimezoneOffset();
  const sign = off >= 0 ? "+" : "-";
  return `${v}:00${sign}${pad(Math.floor(Math.abs(off) / 60))}:${pad(Math.abs(off) % 60)}`;
}

function debounce(fn, ms = 350) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

/* Danh mục phân loại + số email chờ duyệt (dùng chung các trang) */
async function loadMeta() {
  const ov = await api("GET", "/api/overview");
  state.overview = ov;
  state.cats = ov.category_list || [];
  setPendingBadge(ov.pending);
  return ov;
}
function setPendingBadge(n) {
  const b = $("#pending-count");
  b.textContent = n > 999 ? "999+" : String(n || "");
  b.hidden = !n;
}
const CAT_SHORT = {
  bao_cao_ngay: "Báo cáo ngày", giao_viec: "Giao việc", khach_hang: "Khách hàng", du_an: "Dự án",
  tai_chinh: "Tài chính", nhan_su: "Nhân sự", hop_lich: "Họp & lịch", thi_truong: "Thị trường",
  he_thong: "Hệ thống", khac: "Khác",
};
/** Nhãn ngắn của nhóm phân loại: tên quen thuộc, hoặc phần đầu của mô tả, hoặc mã. */
function catLabel(code) {
  if (!code || code.startsWith("(")) return "Chưa phân loại";
  if (CAT_SHORT[code]) return CAT_SHORT[code];
  const c = (state.cats || []).find((x) => x.code === code);
  const head = c && c.name ? c.name.split(/[,:;(—–]| - /)[0].trim() : "";
  if (head && head.length <= 22) return head;
  const t = code.replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
}
function catName(code) {
  const c = state.cats.find((x) => x.code === code);
  return c ? c.name : catLabel(code);
}
function catSelect(value, attrs = {}, withEmpty = false) {
  return h("select", attrs,
    withEmpty ? h("option", { value: "" }, "Tất cả nhóm") : null,
    state.cats.map((c) => h("option", { value: c.code, selected: c.code === value, title: c.name }, catLabel(c.code))));
}
function tagChips(tags) {
  return tags && tags.length ? h("div", { class: "tags" }, tags.map((t) => h("span", { class: "tag" }, "#" + t))) : null;
}

/* ------------------------------------------------------------------ */
/* Hộp thoại                                                           */
/* ------------------------------------------------------------------ */
const modal = $("#modal");
function openModal({ title, body, footer, wide }) {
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
function closeModal() { state.unsaved = null; if (modal.open) modal.close(); }
/** Người dùng đóng hộp thoại (✕, Huỷ, Esc, bấm ra ngoài): hỏi lại nếu đang có nội dung chưa lưu. */
function askClose() {
  if (state.unsaved && state.unsaved() && !window.confirm("Nội dung chưa lưu sẽ bị mất. Đóng?")) return;
  closeModal();
}
modal.addEventListener("click", (e) => { if (e.target === modal) askClose(); });
modal.addEventListener("cancel", (e) => { if (state.unsaved) { e.preventDefault(); askClose(); } });
window.addEventListener("beforeunload", (e) => { if (modal.open && state.unsaved && state.unsaved()) e.preventDefault(); });

function confirmBox(title, message, okLabel = "Xoá") {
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

/* ------------------------------------------------------------------ */
/* Đăng nhập                                                           */
/* ------------------------------------------------------------------ */
function showLogin() {
  closeModal();
  $("#app").hidden = true;
  $("#login").hidden = false;
  $("#view").replaceChildren(); // không để lại dữ liệu của tài khoản trước
  state.overview = null;
  state.guideEdit = false;
  Object.assign(reportFilter, { q: "", date_from: "", date_to: "", employee: "", source: "", status: "kept", category: "", offset: 0 });
  Object.assign(replyFilter, { q: "", conversation_id: "", status: "", asker: "", date_from: "", date_to: "", offset: 0 });
  Object.assign(empFilter, { q: "", show_inactive: true });
  const f = $("#login-form").elements;
  f.namedItem("password").value = "";
  f.namedItem(f.namedItem("username").value ? "password" : "username").focus();
}

$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  const err = $("#login-error");
  err.hidden = true;
  f.querySelector("button").disabled = true;
  try {
    await api("POST", "/api/login", { username: f.elements.namedItem("username").value, password: f.elements.namedItem("password").value });
    f.reset();
    await boot();
  } catch (ex) {
    err.textContent = ex.message;
    err.hidden = false;
  } finally {
    f.querySelector("button").disabled = false;
  }
});

$("#logout").addEventListener("click", async () => {
  try { await api("POST", "/api/logout", {}); } catch { /* bỏ qua */ }
  showLogin();
});

$("#change-password").addEventListener("click", () => {
  setNav(false);
  const pwInput = (name, label, autocomplete, extra = {}) => h("label", { class: "full" }, label,
    h("input", { type: "password", name, autocomplete, required: true, maxLength: 128, ...extra }));
  const err = h("p", { class: "error full", role: "alert", hidden: true });
  const form = h("form", { class: "form-grid", id: "pw-form" },
    // Để trình quản lý mật khẩu biết đang đổi cho tài khoản nào
    h("input", { type: "text", name: "username", autocomplete: "username", value: state.me.username, hidden: true, readOnly: true }),
    pwInput("current", "Mật khẩu hiện tại *", "current-password"),
    pwInput("next", "Mật khẩu mới * (ít nhất 8 ký tự)", "new-password", { minLength: 8 }),
    pwInput("again", "Nhập lại mật khẩu mới *", "new-password", { minLength: 8 }),
    h("p", { class: "muted small full" }, "Các máy khác đang đăng nhập tài khoản này sẽ bị đăng xuất."),
    err);
  const save = h("button", { class: "btn primary", type: "submit", form: "pw-form" }, "Đổi mật khẩu");
  const showErr = (msg) => { err.textContent = msg; err.hidden = false; };
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    err.hidden = true;
    const v = Object.fromEntries(new FormData(form));
    if (v.next !== v.again) return showErr("Hai lần nhập mật khẩu mới không khớp.");
    save.disabled = true;
    try {
      await api("POST", "/api/account/password", { current_password: v.current, new_password: v.next });
      closeModal();
      toast("Đã đổi mật khẩu");
    } catch (ex) { if (ex.status !== 401) showErr(ex.message); } finally { save.disabled = false; }
  });
  openModal({
    title: `Đổi mật khẩu — ${state.me.username}`,
    body: form,
    footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save],
  });
  setTimeout(() => form.elements.namedItem("current").focus(), 50);
});

/* ------------------------------------------------------------------ */
/* Định tuyến                                                          */
/* ------------------------------------------------------------------ */
const views = {
  overview: viewOverview, pending: viewPending, reports: viewReports, employees: viewEmployees,
  rules: viewRules, imports: viewImports, replies: viewReplies, zalo: viewZalo, messages: viewMessages,
  users: viewUsers, guide: viewGuide, tasks: viewTasks, outbox: viewOutbox, schedules: viewSchedules,
};
const ADMIN_VIEWS = ["users"]; // còn lại mọi tài khoản đều vào được

function setNav(open) {
  $("#app").classList.toggle("nav-open", open);
  $("#menu-btn").setAttribute("aria-expanded", open ? "true" : "false");
}
$("#menu-btn").addEventListener("click", () => setNav(!$("#app").classList.contains("nav-open")));
$("#scrim").addEventListener("click", () => setNav(false));
document.addEventListener("keydown", (e) => { if (e.key === "Escape") setNav(false); });

function route() {
  let name = (location.hash.match(/^#\/(\w+)/) || [])[1];
  if (!Object.hasOwn(views, name || "") || (ADMIN_VIEWS.includes(name) && !isAdmin())) name = "overview";
  const fn = views[name];
  setNav(false);
  for (const a of document.querySelectorAll("#tabs a")) {
    const on = a.dataset.view === name;
    a.classList.toggle("active", on);
    if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
  const label = document.querySelector(`#tabs a[data-view="${name}"] span`);
  document.title = `${label ? label.textContent : "Tổng quan"} · Trợ lý TLC`;
  window.scrollTo(0, 0);
  const root = $("#view");
  root.replaceChildren();
  fn(root).catch(fail);
}
window.addEventListener("hashchange", () => { if (!$("#app").hidden) route(); });

async function boot() {
  try {
    state.me = await api("GET", "/api/me");
  } catch (e) {
    if (e.status !== 401) fail(e);
    return;
  }
  const me = state.me;
  for (const el of document.querySelectorAll("[data-admin]")) el.hidden = !isAdmin();
  $("#account-name").textContent = me.name || me.username;
  $("#account-name").title = me.username;
  $("#account-role").textContent = isAdmin() ? "Quản trị viên" : "Người dùng";
  $("#account-avatar").textContent = initials(me.name || me.username);
  $("#change-password").hidden = !me.can_change_password;
  $("#login").hidden = true;
  $("#app").hidden = false;
  $("#today-label").textContent = `Hôm nay ${fmtDate(state.me.today)}`;
  try { await loadMeta(); } catch (e) { fail(e); }
  route();
}

/* ------------------------------------------------------------------ */
/* TỔNG QUAN                                                           */
/* ------------------------------------------------------------------ */
async function viewOverview(root) {
  const today = state.me.today;
  const [ov, st, todaySubs] = await Promise.all([
    loadMeta(),
    api("GET", "/api/stats" + qs({ date_from: addDays(today, -13), date_to: today })),
    api("GET", "/api/submissions" + qs({ date: today })),
  ]);
  const lastImport = ov.recent_imports && ov.recent_imports[0];
  const zl = ov.zalo || {};
  const ocr = ov.ocr || {};
  const perDay = Object.fromEntries(st.per_day.map((d) => [d.report_date, d.reports]));

  const icon = (paths) => {
    const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("aria-hidden", "true");
    for (const d of paths) {
      const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
      p.setAttribute("d", d);
      s.append(p);
    }
    return s;
  };
  const ICONS = {
    inbox: ["M22 12h-6l-2 3h-4l-2-3H2", "M5.5 5h13l3.5 7v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-6z"],
    check: ["M20 6 9 17l-5-5"],
    mail: ["M2 6a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2z", "m22 7-10 6L2 7"],
    chat: ["M21 12a8 8 0 0 1-11.5 7.2L4 21l1.8-5.5A8 8 0 1 1 21 12z"],
  };
  const card = ({ label, value, sub, icon: ic, tone = "", meter, href }) => {
    const c = h("div", { class: "panel panel-pad card" },
      ic ? h("span", { class: "icon-chip " + tone }, icon(ICONS[ic])) : null,
      h("div", { class: "label" }, label),
      h("div", { class: "value" }, value),
      meter != null ? (() => { const m = h("div", { class: "meter " + tone }, h("span")); m.firstChild.style.width = `${Math.round(meter * 100)}%`; return m; })() : null,
      sub ? h("div", { class: "sub" }, sub) : null);
    return href ? h("a", { href, class: "card-link" }, c) : c;
  };

  // ----- Thẻ số liệu -----
  const active = todaySubs.employees_active || 0;
  const submitted = todaySubs.submitted_count || 0;
  const todayCount = perDay[today] || 0;
  const subsValue = active ? h("span", {}, String(submitted), h("small", {}, ` / ${active}`)) : "—";
  const cards = h("div", { class: "grid cards four" },
    card({ label: "Chờ duyệt", value: ov.pending ?? 0, icon: "inbox", tone: ov.pending ? "warn" : "ok", href: "#/pending",
      sub: ov.pending ? "Claude lọc ở lượt định kỳ kế tiếp" : "Đã duyệt hết" }),
    card({ label: "Nộp báo cáo hôm nay", value: subsValue, icon: "check",
      tone: !active ? "" : submitted >= active ? "ok" : "warn", meter: active ? submitted / active : null,
      sub: !active ? "Chưa có danh sách nhân viên" : todaySubs.missing_count ? `${todaySubs.missing_count} người chưa nộp` : "Tất cả đã nộp",
      href: "#/overview-subs" }),
    card({ label: "Email đã lưu", value: (ov.total_reports ?? 0).toLocaleString("vi-VN"), icon: "mail", href: "#/reports",
      sub: todayCount ? `+${todayCount} hôm nay · ${(ov.by_status && ov.by_status.discarded) || 0} đã loại`
        : `${(ov.by_status && ov.by_status.discarded) || 0} email đã loại` }),
    card({ label: "Trợ lý trả lời hôm nay", value: zl.replies_sent_today ?? 0, icon: "chat", href: "#/replies",
      sub: `${zl.reply_conversations ?? 0} hội thoại được trả lời · ${zl.watched_conversations ?? 0} đang theo dõi` }));
  cards.querySelector('a[href="#/overview-subs"]').addEventListener("click", (e) => {
    e.preventDefault();
    subsBox.scrollIntoView({ behavior: "smooth", block: "start" });
  });

  // ----- Biểu đồ 14 ngày -----
  const days = Array.from({ length: 14 }, (_, i) => addDays(today, i - 13));
  const max = Math.max(1, ...days.map((d) => perDay[d] || 0));
  const total14 = days.reduce((s, d) => s + (perDay[d] || 0), 0);
  const bars = h("div", { class: "bars" }, days.map((d) => {
    const n = perDay[d] || 0;
    const fill = h("div", { class: "fill" + (n ? "" : " zero"), title: `${fmtDate(d)}: ${n} email` });
    fill.style.height = `${Math.max(2, (n / max) * 100)}%`;
    const wd = WEEKDAYS[new Date(d + "T00:00:00").getDay()];
    return h("div", { class: "bar" }, h("span", { class: "n" }, n || ""), fill,
      h("span", { class: "d" }, h("span", { class: "wd" }, wd + " "), d.slice(8)));
  }));

  // ----- Theo nhóm -----
  const cats = (ov.categories || []).slice(0, 8);
  const catMax = Math.max(1, ...cats.map((c) => c.count));
  const catList = cats.length
    ? h("ul", { class: "cat-list" }, cats.map((c) => {
      const mini = h("div", { class: "mini" }, h("span"));
      mini.firstChild.style.width = `${(c.count / catMax) * 100}%`;
      return h("li", {},
        h("div", { class: "bar-cell" },
          h("a", { href: "#/reports", title: c.name, onclick: () => Object.assign(reportFilter, {
            category: c.code.startsWith("(") ? "" : c.code, status: "kept", offset: 0 }) }, catLabel(c.code)),
          mini),
        h("span", { class: "badge" }, c.count));
    }))
    : h("p", { class: "muted" }, "Chưa có email nào được lưu.");

  // ----- Tình hình nộp báo cáo -----
  const subsBox = h("div", { class: "panel panel-pad", id: "subs" });
  const dateInput = h("input", { type: "date", value: today, max: today, onchange: () => loadSubs(dateInput.value) });
  dateInput.style.width = "auto";

  async function loadSubs(day) {
    const s = day === today ? todaySubs : await api("GET", "/api/submissions" + qs({ date: day }));
    const person = (p, badge, extra) => h("li", {},
      h("div", { class: "row-left" }, h("span", { class: "avatar" }, initials(p.name || p.email)),
        h("div", { class: "who" }, h("div", {}, p.name || p.email), h("div", {}, [p.department, p.email].filter(Boolean).join(" · ")))),
      h("div", { class: "nowrap" }, extra || null, badge));
    subsBox.replaceChildren(...[
      h("div", { class: "page-head" },
        h("div", {}, h("h2", {}, "Tình hình nộp báo cáo"),
          h("div", { class: "muted small" }, `${s.submitted_count}/${s.employees_active} nhân viên đã nộp · ${s.total_reports} báo cáo`,
            s.is_work_day ? "" : " · không phải ngày làm việc")),
        h("div", { class: "actions" }, dateInput)),
      h("div", { class: "grid two-col" },
        h("div", {}, h("h2", {}, `Chưa nộp (${s.missing_count})`),
          s.missing.length ? h("ul", { class: "people" }, s.missing.map((p) => person(p, h("span", { class: "badge danger" }, "Chưa nộp"))))
            : h("p", { class: "muted" }, s.employees_active ? "Tất cả đã nộp 🎉" : "Chưa có danh sách nhân viên.")),
        h("div", {}, h("h2", {}, `Đã nộp (${s.submitted_count})`),
          s.submitted.length ? h("ul", { class: "people" }, s.submitted.map((p) =>
            person(p, h("span", { class: "badge ok" }, p.first_sent_at ? fmtDateTime(p.first_sent_at).slice(11) : "Đã nộp"))))
            : h("p", { class: "muted" }, "Chưa có ai."))),
      s.senders_not_in_employee_list.length
        ? h("div", {}, h("h2", { class: "mt" }, "Người gửi báo cáo chưa có trong danh sách nhân viên"),
          h("ul", { class: "people" }, s.senders_not_in_employee_list.map((p) =>
            person(p, h("span", { class: "badge warn" }, `${p.report_ids.length} báo cáo`),
              h("button", { class: "btn sm", type: "button", onclick: () => employeeForm({ email: p.email, name: p.name || "" }, () => loadSubs(day)) }, "+ Thêm NV")))))
        : null].filter(Boolean));
  }

  // ----- Tình trạng hệ thống -----
  const hoursAgo = (iso) => (iso ? (Date.now() - new Date(iso).getTime()) / 36e5 : Infinity);
  const ago = (iso) => {
    if (!iso) return "chưa có";
    const m = Math.round((Date.now() - new Date(iso).getTime()) / 6e4);
    if (m < 1) return "vừa xong";
    if (m < 60) return `${m} phút trước`;
    if (m < 60 * 24) return `${Math.round(m / 60)} giờ trước`;
    return fmtDateTime(iso);
  };
  const stRow = (tone, title, sub) => h("li", {}, h("span", { class: "st-dot " + tone }),
    h("div", {}, h("div", { class: "st-title" }, title), h("div", { class: "st-sub" }, sub)));
  const sysList = h("ul", { class: "status-list" },
    stRow(!lastImport ? "danger" : hoursAgo(lastImport.at) > 24 ? "warn" : "ok", "Lấy mail từ Gmail (Apps Script)",
      lastImport ? `Lần gần nhất ${ago(lastImport.at)}: +${lastImport.inserted} mới, ${lastImport.duplicate} trùng, ${lastImport.failed} lỗi`
        : "Chưa nhận được lần nào — kiểm tra Apps Script"),
    stRow(ov.pending ? "warn" : "ok", "Lọc email (Claude)",
      ov.pending ? `${ov.pending} email chờ lọc` : "Không còn email chờ lọc"),
    stRow(!zl.watched_conversations ? "" : hoursAgo(zl.last_scanned_at) > 2 ? "warn" : "ok", "Quét Zalo",
      zl.watched_conversations ? h("span", {}, `Lần quét gần nhất: ${ago(zl.last_scanned_at)} · `,
        h("a", { href: "#/messages", onclick: (e) => { e.preventDefault(); showMessages({ date_from: today, date_to: today }); } },
          `${zl.today ?? 0} tin công việc hôm nay`))
        : "Chưa theo dõi hội thoại nào"),
    stRow(!ocr.enabled ? "" : ocr.paused ? "danger" : ocr.queued ? "warn" : "ok", "OCR file scan / ảnh",
      !ocr.enabled ? "Đang tắt — đặt OCR_SPACE_API_KEY trong .env để bật"
        : `${ocr.queued ? `${ocr.queued} file đang chờ` : "Không có file chờ"} · ${ocr.used_today}/${ocr.daily_limit} lượt hôm nay`
          + (ocr.paused ? " · tạm dừng (OCR.space từ chối)" : "")));

  const mcpUrl = location.origin + (state.me.mcp_path || "/mcp");
  const urlInput = h("input", { value: mcpUrl + "?key=<API key>", readOnly: true, onfocus: (e) => e.target.select() });

  root.append(
    h("div", { class: "page-head" },
      h("div", {}, h("h1", {}, "Tổng quan"),
        h("p", { class: "page-sub" }, `${longDate(today)} · ${state.me.timezone}`))),
    cards,
    h("div", { class: "grid three-col" },
      h("div", { class: "panel panel-pad" },
        h("div", { class: "page-head" }, h("h2", {}, "Email đã lưu 14 ngày gần đây"), h("span", { class: "muted small" }, `${total14} email`)),
        bars),
      h("div", { class: "panel panel-pad" },
        h("div", { class: "page-head" }, h("h2", {}, "Theo nhóm"), h("a", { href: "#/reports", class: "small" }, "Xem tất cả")),
        catList)),
    h("div", { class: "spacer" }),
    subsBox,
    h("div", { class: "spacer" }),
    h("div", { class: "grid two-col" },
      h("div", { class: "panel panel-pad" }, h("h2", {}, "Tình trạng hệ thống"), sysList),
      h("div", { class: "panel panel-pad" },
        h("h2", {}, "Kết nối Claude (MCP)"),
        h("div", { class: "flow" }, h("span", { class: "step" }, "Gmail"), "→", h("span", { class: "step" }, "Apps Script"), "→",
          h("span", { class: "step" }, "Chờ duyệt"), "→", h("span", { class: "step" }, "Claude lọc"), "→",
          h("span", { class: "step" }, "Hỏi đáp trên Claude / Zalo")),
        h("p", { class: "muted small" }, "Dùng URL này khi thêm Custom connector trên claude.ai / Claude Desktop (thay <API key> bằng key thật)."),
        h("div", { class: "copy-row" }, urlInput,
          h("button", { class: "btn", type: "button", onclick: async () => {
            try { await navigator.clipboard.writeText(mcpUrl + "?key="); toast("Đã sao chép — dán API key vào cuối"); } catch { urlInput.select(); }
          } }, "Sao chép")))),
  );
  await loadSubs(today);
}

/* ------------------------------------------------------------------ */
/* BÁO CÁO                                                             */
/* ------------------------------------------------------------------ */
const reportFilter = { q: "", date_from: "", date_to: "", employee: "", source: "", status: "kept", category: "", offset: 0, limit: 50 };

async function viewReports(root) {
  const selected = new Set();
  const sources = (state.overview && state.overview.sources) || (await loadMeta()).sources || [];

  const f = reportFilter;
  const set = (k) => (e) => { f[k] = e.target.value; f.offset = 0; load(); };
  const toolbar = h("div", { class: "toolbar" },
    h("label", { class: "field grow" }, "Tìm nội dung (không cần dấu)",
      h("input", { type: "search", value: f.q, placeholder: "vd: hop dong, tre tien do…", oninput: debounce(set("q")) })),
    h("label", { class: "field" }, "Từ ngày", h("input", { type: "date", value: f.date_from, onchange: set("date_from") })),
    h("label", { class: "field" }, "Đến ngày", h("input", { type: "date", value: f.date_to, onchange: set("date_to") })),
    h("label", { class: "field grow" }, "Nhân viên / phòng ban",
      h("input", { type: "search", value: f.employee, placeholder: "tên, email, phòng ban", oninput: debounce(set("employee")) })),
    h("label", { class: "field" }, "Nhóm", catSelect(f.category, { onchange: set("category") }, true)),
    h("label", { class: "field" }, "Trạng thái",
      h("select", { onchange: set("status") },
        [["kept", "Đã lưu"], ["pending", "Chờ duyệt"], ["discarded", "Đã loại"], ["all", "Tất cả"]]
          .map(([v, l]) => h("option", { value: v, selected: v === f.status }, l)))),
    h("label", { class: "field" }, "Nguồn",
      h("select", { onchange: set("source") }, h("option", { value: "" }, "Tất cả"),
        sources.map((s) => h("option", { value: s, selected: s === f.source }, s)))),
    h("button", { class: "btn", type: "button", onclick: () => {
      Object.assign(f, { q: "", date_from: "", date_to: "", employee: "", source: "", status: "kept", category: "", offset: 0 });
      route();
    } }, "Xoá lọc"));

  const bulkbar = h("div", { class: "bulkbar", hidden: true });
  const tableBox = h("div", { class: "table-wrap" });
  const pager = h("div", { class: "pager" });

  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Email đã lưu"),
      h("div", { class: "actions" }, h("button", { class: "btn primary", type: "button", onclick: () => reportForm(null, load) }, "+ Thêm email"))),
    h("div", { class: "panel" }, toolbar, bulkbar, tableBox, pager));

  function renderBulk() {
    bulkbar.hidden = selected.size === 0;
    bulkbar.replaceChildren(
      h("span", {}, `Đã chọn ${selected.size} email`),
      h("button", { class: "btn sm", type: "button", onclick: async () => {
        if (!(await confirmBox("Loại bỏ email", `Đánh dấu ${selected.size} email là không liên quan? Nội dung sẽ bị xoá, chỉ giữ dấu vết để không nhập lại.`, "Loại bỏ"))) return;
        try {
          const r = await api("POST", "/api/reports/review", { decisions: [...selected].map((id) => ({ id, action: "discard", note: "Loại thủ công" })) });
          toast(`Đã loại ${r.discarded} email`);
          selected.clear();
          load();
        } catch (e) { fail(e); }
      } }, "Loại bỏ"),
      h("button", { class: "btn danger sm", type: "button", onclick: async () => {
        if (!(await confirmBox("Xoá email", `Xoá hẳn ${selected.size} email đã chọn khỏi CSDL? Không thể hoàn tác.`))) return;
        try {
          const r = await api("POST", "/api/reports/delete", { ids: [...selected] });
          toast(`Đã xoá ${r.deleted} email`);
          selected.clear();
          load();
        } catch (e) { fail(e); }
      } }, "Xoá đã chọn"),
      h("button", { class: "btn ghost sm", type: "button", onclick: () => { selected.clear(); load(); } }, "Bỏ chọn"));
  }

  async function load() {
    tableBox.replaceChildren(h("div", { class: "empty" }, "Đang tải…"));
    let data;
    try { data = await api("GET", "/api/reports" + qs(f)); } catch (e) { fail(e); tableBox.replaceChildren(); return; }
    renderBulk();
    if (!data.reports.length) {
      tableBox.replaceChildren(h("div", { class: "empty" }, "Không có email nào khớp bộ lọc."));
    } else {
      const allBox = h("input", { type: "checkbox", "aria-label": "Chọn tất cả",
        checked: data.reports.every((r) => selected.has(r.id)),
        onchange: (e) => {
          for (const r of data.reports) e.target.checked ? selected.add(r.id) : selected.delete(r.id);
          load();
        } });
      tableBox.replaceChildren(h("table", {},
        h("thead", {}, h("tr", {},
          h("th", { class: "check" }, allBox), h("th", {}, "Ngày"), h("th", {}, "Người gửi"), h("th", {}, "Tiêu đề / tóm tắt"),
          h("th", {}, "Nhóm"), h("th", {}, "Gửi lúc"), h("th", {}))),
        h("tbody", {}, data.reports.map((r) => h("tr", { class: "clickable", onclick: (e) => {
          if (e.target.closest("input,button")) return;
          reportDetail(r.id, load);
        } },
          h("td", { class: "check" }, h("input", { type: "checkbox", checked: selected.has(r.id), "aria-label": "Chọn",
            onchange: (e) => { e.target.checked ? selected.add(r.id) : selected.delete(r.id); renderBulk(); } })),
          h("td", { class: "nowrap" }, fmtDate(r.report_date)),
          h("td", { class: "emp" }, h("div", {}, r.employee_name),
            r.employee_name !== r.sender_email ? h("div", { class: "muted small" }, r.department || r.sender_email) : null),
          h("td", { class: "subject" }, h("div", { class: "title" }, r.subject || "(không tiêu đề)"),
            h("div", { class: "preview" }, r.summary || r.preview || (r.status === "discarded" ? `Đã loại${r.review_note ? ": " + r.review_note : ""}` : "")),
            tagChips(r.tags)),
          h("td", {},
            r.status !== "kept" ? h("span", { class: "badge " + STATUS_BADGE[r.status] }, STATUS_LABEL[r.status]) : null,
            r.category ? h("span", { class: "badge primary", title: catName(r.category) }, catLabel(r.category)) : null),
          h("td", { class: "nowrap muted" }, fmtDateTime(r.sent_at)),
          h("td", { class: "actions" },
            h("button", { class: "btn sm", type: "button", onclick: () => reportForm(r.id, load) }, "Sửa"),
            h("button", { class: "btn danger sm", type: "button", onclick: () => deleteReport(r, load) }, "Xoá")))))));
    }
    const from = data.total ? f.offset + 1 : 0;
    const to = f.offset + data.count;
    pager.replaceChildren(
      h("span", { class: "muted" }, `${from}–${to} / ${data.total} email`),
      h("div", { class: "btns" },
        h("select", { onchange: (e) => { f.limit = +e.target.value; f.offset = 0; load(); } },
          [20, 50, 100, 200].map((n) => h("option", { value: n, selected: n === f.limit }, `${n} / trang`))),
        h("button", { class: "btn sm", type: "button", disabled: f.offset === 0, onclick: () => { f.offset = Math.max(0, f.offset - f.limit); load(); } }, "‹ Trước"),
        h("button", { class: "btn sm", type: "button", disabled: to >= data.total, onclick: () => { f.offset += f.limit; load(); } }, "Sau ›")));
  }
  await load();
}

async function deleteReport(r, onDone) {
  if (!(await confirmBox("Xoá email", `Xoá hẳn email "${r.subject || "(không tiêu đề)"}" của ${r.employee_name} ngày ${fmtDate(r.report_date)}? Không thể hoàn tác.`))) return;
  try {
    await api("DELETE", `/api/reports/${r.id}`);
    toast("Đã xoá email");
    onDone && onDone();
  } catch (e) { fail(e); }
}

async function reportDetail(id, onChange) {
  let r;
  try { r = await api("GET", `/api/reports/${id}`); } catch (e) { return fail(e); }
  const row = (k, v) => (v ? [h("dt", {}, k), h("dd", {}, v)] : []);
  openModal({
    title: r.subject || "(không tiêu đề)",
    wide: true,
    body: [
      h("dl", { class: "meta" },
        row("Trạng thái", STATUS_LABEL[r.status]),
        row("Nhóm", r.category ? `${catLabel(r.category)} — ${catName(r.category)}` : null),
        row("Tóm tắt", r.summary),
        row("Tags", (r.tags || []).map((t) => "#" + t).join(" ")),
        row("Ghi chú duyệt", r.review_note),
        row("Người gửi", `${r.employee_name} <${r.sender_email}>`),
        row("Phòng ban", r.department),
        row("Ngày", fmtDate(r.report_date)),
        row("Gửi lúc", fmtDateTime(r.sent_at)),
        row("Người nhận", r.to_addrs),
        row("CC", r.cc_addrs),
        row("Đính kèm", (r.attachments || []).length ? `${r.attachments.length} file (xem bên dưới)` : null),
        row("Nhãn Gmail", r.labels),
        row("Nguồn", r.source),
        row("Mã", `#${r.id}`)),
      h("pre", { class: "body-text" }, r.body_text || "(trống)"),
      ...(r.attachments || []).map((a) => h("details", { class: "attachment mt", open: (r.attachments.length === 1 && !!a.text) },
        h("summary", {},
          h("strong", {}, a.name),
          h("span", { class: "badge " + (a.status === "ocr_pending" ? "primary" : a.text ? "ok" : a.status === "unsupported" || a.status === "name_only" ? "" : "warn") }, a.read_status || "chỉ có tên file"),
          a.size ? h("span", { class: "muted small" }, `${Math.max(1, Math.round(a.size / 1024))} KB`) : null),
        a.text ? h("pre", { class: "body-text" }, a.text)
          : h("p", { class: "muted small" }, a.status === "ocr_pending"
            ? "Trợ lý đang đọc chữ trong file bằng OCR, thường xong sau vài phút — mở lại sau để xem."
            : "Không có văn bản trích từ file này."))),
    ],
    footer: [
      h("button", { class: "btn danger left", type: "button", onclick: () => deleteReport(r, onChange) }, "Xoá"),
      r.thread_id ? h("button", { class: "btn", type: "button", onclick: () => threadView(r.id) }, "Cả luồng") : null,
      h("button", { class: "btn", type: "button", onclick: closeModal }, "Đóng"),
      r.status !== "discarded" ? h("button", { class: "btn primary", type: "button", onclick: () => reportForm(r.id, onChange) }, "Sửa") : null,
    ],
  });
}

async function reportForm(id, onSaved) {
  let r = { report_date: state.me.today, sent_at: new Date().toISOString(), source: "manual" };
  if (id) {
    try { r = await api("GET", `/api/reports/${id}`); } catch (e) { return fail(e); }
  }
  const form = h("form", { class: "form-grid", id: "report-form" },
    h("label", {}, "Email người gửi *", h("input", { name: "sender_email", type: "email", required: true, value: r.sender_email || "" })),
    h("label", {}, "Tên người gửi", h("input", { name: "sender_name", value: r.sender_name || "" })),
    h("label", {}, "Ngày *", h("input", { name: "report_date", type: "date", required: true, value: r.report_date || "" })),
    h("label", {}, "Gửi lúc", h("input", { name: "sent_at", type: "datetime-local", value: toLocalInput(r.sent_at) })),
    h("label", { class: "full" }, "Tiêu đề", h("input", { name: "subject", value: r.subject || "" })),
    h("label", {}, "Nhóm", catSelect(r.category || "khac", { name: "category" })),
    h("label", {}, "Tags (cách nhau dấu phẩy)", h("input", { name: "tags", value: (r.tags || []).join(", ") })),
    h("label", { class: "full" }, "Tóm tắt", h("textarea", { name: "summary", rows: 2, value: r.summary || "" })),
    h("label", { class: "full" }, "Nội dung *", h("textarea", { name: "body_text", rows: 12, required: true, value: r.body_text || "" })),
    h("label", {}, "Người nhận", h("input", { name: "to_addrs", value: r.to_addrs || "" })),
    h("label", {}, "CC", h("input", { name: "cc_addrs", value: r.cc_addrs || "" })),
    h("label", {}, "Nguồn", h("input", { name: "source", value: r.source || "", placeholder: "manual" })));

  const save = h("button", { class: "btn primary", type: "submit", form: "report-form" }, id ? "Lưu thay đổi" : "Thêm email");
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const v = Object.fromEntries(new FormData(form));
    const payload = { ...v, sent_at: fromLocalInput(v.sent_at), tags: v.tags.split(",").map((t) => t.trim()).filter(Boolean) };
    save.disabled = true;
    try {
      if (id) {
        await api("PUT", `/api/reports/${id}`, payload);
        toast("Đã lưu email");
      } else {
        payload.body = payload.body_text;
        await api("POST", "/api/reports", payload);
        toast("Đã thêm email");
      }
      closeModal();
      onSaved && onSaved();
    } catch (ex) { fail(ex); } finally { save.disabled = false; }
  });
  openModal({
    title: id ? `Sửa email #${id}` : "Thêm email",
    wide: true,
    body: form,
    footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save],
  });
}

/* ------------------------------------------------------------------ */
/* NHÂN VIÊN                                                           */
/* ------------------------------------------------------------------ */
const empFilter = { q: "", show_inactive: true };

async function viewEmployees(root) {
  const tableBox = h("div", { class: "table-wrap" });
  const countEl = h("span", { class: "muted" });
  const toolbar = h("div", { class: "toolbar" },
    h("label", { class: "field grow" }, "Tìm nhân viên",
      h("input", { type: "search", value: empFilter.q, placeholder: "tên, email, phòng ban",
        oninput: debounce((e) => { empFilter.q = e.target.value; load(); }) })),
    h("label", { class: "check-label field" },
      h("input", { type: "checkbox", checked: empFilter.show_inactive, onchange: (e) => { empFilter.show_inactive = e.target.checked; load(); } }),
      "Hiện cả người đã ngừng theo dõi"));

  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Nhân viên"),
      h("div", { class: "actions" },
        h("button", { class: "btn", type: "button", onclick: () => importEmployees(load) }, "Nhập CSV"),
        h("button", { class: "btn primary", type: "button", onclick: () => employeeForm(null, load) }, "+ Thêm nhân viên"))),
    h("p", { class: "muted" }, "Danh sách người phải nộp báo cáo hằng ngày — dùng để biết ai chưa nộp. Xoá nhân viên không xoá báo cáo đã lưu."),
    h("div", { class: "panel" }, toolbar, tableBox, h("div", { class: "pager" }, countEl)));

  async function load() {
    let list;
    try {
      list = await api("GET", "/api/employees" + qs({ q: empFilter.q, include_inactive: empFilter.show_inactive ? 1 : 0 }));
    } catch (e) { return fail(e); }
    countEl.textContent = `${list.length} nhân viên`;
    if (!list.length) {
      tableBox.replaceChildren(h("div", { class: "empty" }, empFilter.q ? "Không tìm thấy." : "Chưa có nhân viên. Bấm “+ Thêm nhân viên” hoặc “Nhập CSV”."));
      return;
    }
    tableBox.replaceChildren(h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "Họ tên"), h("th", {}, "Email"), h("th", {}, "Phòng ban"),
        h("th", {}, "Báo cáo"), h("th", {}, "Gần nhất"), h("th", {}, "Trạng thái"), h("th", {}))),
      h("tbody", {}, list.map((e) => h("tr", {},
        h("td", {}, h("strong", {}, e.name), e.zalo_name ? h("div", { class: "small muted" }, "Zalo: " + e.zalo_name) : null),
        h("td", {}, e.email),
        h("td", {}, e.department || h("span", { class: "muted" }, "—")),
        h("td", {}, h("a", { href: "#/reports", onclick: () => { Object.assign(reportFilter, { employee: e.email, offset: 0 }); } }, String(e.report_count))),
        h("td", { class: "nowrap" }, e.last_report_date ? fmtDate(e.last_report_date) : h("span", { class: "muted" }, "—")),
        h("td", {}, h("label", { class: "check-label" },
          h("input", { type: "checkbox", checked: !!e.active, onchange: async (ev) => {
            try {
              await api("PUT", `/api/employees/${e.id}`, { active: ev.target.checked });
              toast(ev.target.checked ? `Đang theo dõi ${e.name}` : `Ngừng theo dõi ${e.name}`);
              load();
            } catch (ex) { ev.target.checked = !ev.target.checked; fail(ex); }
          } }),
          h("span", { class: "badge " + (e.active ? "ok" : "") }, e.active ? "Theo dõi" : "Ngừng"))),
        h("td", { class: "actions" },
          h("button", { class: "btn sm", type: "button", onclick: () => employeeForm(e, load) }, "Sửa"),
          h("button", { class: "btn danger sm", type: "button", onclick: async () => {
            if (!(await confirmBox("Xoá nhân viên", `Xoá ${e.name} (${e.email}) khỏi danh sách? ${e.report_count} báo cáo đã lưu vẫn được giữ lại.`))) return;
            try { await api("DELETE", `/api/employees/${e.id}`); toast("Đã xoá nhân viên"); load(); } catch (ex) { fail(ex); }
          } }, "Xoá")))))));
  }
  await load();
}

function employeeForm(e, onSaved) {
  const isEdit = !!(e && e.id);
  const v = e || {};
  const form = h("form", { class: "form-grid", id: "emp-form" },
    h("label", {}, "Họ tên *", h("input", { name: "name", required: true, value: v.name || "" })),
    h("label", {}, "Email *", h("input", { name: "email", type: "email", required: true, value: v.email || "" })),
    h("label", {}, "Phòng ban", h("input", { name: "department", value: v.department || "" })),
    h("label", {}, "Tên trên Zalo", h("input", { name: "zalo_name", value: v.zalo_name || "", placeholder: "nếu khác họ tên" }),
      h("span", { class: "muted small" }, "Để trợ lý hiểu \"anh Dũng\" là ai và @ đúng người khi nhắc việc")),
    h("label", { class: "check-label full" }, h("input", { name: "active", type: "checkbox", checked: v.active !== 0 && v.active !== false }),
      "Theo dõi việc nộp báo cáo"));
  const save = h("button", { class: "btn primary", type: "submit", form: "emp-form" }, isEdit ? "Lưu" : "Thêm");
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const el = (n) => form.elements.namedItem(n);
    const payload = { name: el("name").value, email: el("email").value, department: el("department").value,
      zalo_name: el("zalo_name").value, active: el("active").checked };
    save.disabled = true;
    try {
      if (isEdit) await api("PUT", `/api/employees/${e.id}`, payload);
      else await api("POST", "/api/employees", payload);
      toast(isEdit ? "Đã lưu nhân viên" : "Đã thêm nhân viên");
      closeModal();
      onSaved && onSaved();
    } catch (ex) { fail(ex); } finally { save.disabled = false; }
  });
  openModal({
    title: isEdit ? "Sửa nhân viên" : "Thêm nhân viên",
    body: form,
    footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save],
  });
  setTimeout(() => form.elements.namedItem("name").focus(), 50);
}

function importEmployees(onDone) {
  const ta = h("textarea", { rows: 10, placeholder: "email,name,department\nan.nguyen@congty.vn,Nguyễn Văn An,Kinh doanh" });
  const file = h("input", { type: "file", accept: ".csv,text/csv", onchange: async () => {
    if (file.files[0]) ta.value = await file.files[0].text();
  } });
  const result = h("div");
  const go = h("button", { class: "btn primary", type: "button", onclick: async () => {
    go.disabled = true;
    try {
      const r = await api("POST", "/api/employees/import", { csv: ta.value });
      toast(`Đã nhập ${r.imported} nhân viên`);
      result.replaceChildren(
        h("p", {}, `Đã nhập/cập nhật ${r.imported} nhân viên.`),
        r.errors.length ? h("ul", { class: "error" }, r.errors.map((x) => h("li", {}, `Dòng ${x.line}: ${x.error}`))) : null);
      onDone && onDone();
      if (!r.errors.length) closeModal();
    } catch (ex) { fail(ex); } finally { go.disabled = false; }
  } }, "Nhập");
  openModal({
    title: "Nhập nhân viên từ CSV",
    body: [
      h("p", { class: "muted" }, "Mỗi dòng: email,họ tên,phòng ban. Dòng tiêu đề là tuỳ chọn. Email đã có sẽ được cập nhật."),
      h("label", {}, "Chọn file CSV", file),
      h("div", { class: "spacer" }),
      h("label", {}, "hoặc dán nội dung", ta),
      result,
    ],
    footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Đóng"), go],
  });
}

/* ------------------------------------------------------------------ */
/* NHẬT KÝ NHẬP                                                        */
/* ------------------------------------------------------------------ */
async function viewImports(root) {
  const data = await api("GET", "/api/imports?limit=200");
  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Nhật ký nhập dữ liệu"), h("span", { class: "muted" }, `${data.total} lần nhập`)),
    h("p", { class: "muted" }, "Mỗi lần Apps Script / Claude đẩy một lô email vào hệ thống."),
    h("div", { class: "panel table-wrap" },
      data.items.length
        ? h("table", {},
          h("thead", {}, h("tr", {}, h("th", {}, "Thời điểm"), h("th", {}, "Nguồn"), h("th", {}, "Nhận"),
            h("th", {}, "Mới"), h("th", {}, "Trùng"), h("th", {}, "Lỗi"))),
          h("tbody", {}, data.items.map((x) => h("tr", {},
            h("td", { class: "nowrap" }, fmtDateTime(x.at)),
            h("td", {}, x.source ? h("span", { class: "badge" }, x.source) : "—"),
            h("td", {}, x.received),
            h("td", {}, x.inserted ? h("span", { class: "badge ok" }, `+${x.inserted}`) : "0"),
            h("td", { class: "muted" }, x.duplicate),
            h("td", {}, x.failed ? h("span", { class: "badge danger" }, x.failed) : "0")))))
        : h("div", { class: "empty" }, "Chưa có lần nhập nào.")));
}

/* ------------------------------------------------------------------ */
/* LUỒNG HỘI THOẠI                                                     */
/* ------------------------------------------------------------------ */
async function threadView(id) {
  let t;
  try { t = await api("GET", `/api/reports/${id}/thread`); } catch (e) { return fail(e); }
  openModal({
    title: `Luồng hội thoại (${t.count} email)`,
    wide: true,
    body: t.emails.map((e) => h("div", { class: "mt" },
      h("div", {}, h("strong", {}, e.employee_name), h("span", { class: "muted" }, ` · ${fmtDateTime(e.sent_at)} · `),
        h("span", { class: "badge " + STATUS_BADGE[e.status] }, STATUS_LABEL[e.status])),
      h("div", { class: "muted small" }, e.subject),
      h("pre", { class: "body-text" }, e.body_text || "(trống)"))),
    footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Đóng")],
  });
}

/* ------------------------------------------------------------------ */
/* CHỜ DUYỆT                                                           */
/* ------------------------------------------------------------------ */
async function viewPending(root) {
  const selected = new Set();
  const bulkCat = catSelect("khac", { "aria-label": "Nhóm khi giữ" });
  const bulkbar = h("div", { class: "bulkbar", hidden: true });
  const tableBox = h("div", { class: "table-wrap" });
  const countEl = h("span", { class: "muted" });

  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Chờ duyệt"),
      h("div", { class: "actions" }, h("button", { class: "btn", type: "button", onclick: () => load() }, "Tải lại"))),
    h("p", { class: "muted" },
      "Email do Apps Script lấy từ Gmail. Tác vụ định kỳ 15 phút trên Claude Desktop (prompt “tro_ly_dinh_ky”) tự giữ email công việc và loại email không liên quan theo ",
      h("a", { href: "#/rules" }, "quy tắc lọc"), ". Bạn cũng có thể duyệt tay ở đây."),
    h("div", { class: "panel" }, bulkbar, tableBox, h("div", { class: "pager" }, countEl)));

  async function decide(decisions) {
    try {
      const r = await api("POST", "/api/reports/review", { decisions });
      toast(`Giữ ${r.kept} · loại ${r.discarded}` + (r.error ? ` · ${r.error} lỗi` : ""), !!r.error);
      selected.clear();
      setPendingBadge(r.pending_remaining);
      load();
    } catch (e) { fail(e); }
  }

  function renderBulk() {
    bulkbar.hidden = selected.size === 0;
    bulkbar.replaceChildren(
      h("span", {}, `Đã chọn ${selected.size}`),
      bulkCat,
      h("button", { class: "btn sm", type: "button", onclick: () =>
        decide([...selected].map((id) => ({ id, action: "keep", category: bulkCat.value }))) }, "Giữ"),
      h("button", { class: "btn danger sm", type: "button", onclick: () =>
        decide([...selected].map((id) => ({ id, action: "discard", note: "Loại thủ công" }))) }, "Loại bỏ"));
  }

  async function load() {
    tableBox.replaceChildren(h("div", { class: "empty" }, "Đang tải…"));
    let data;
    try { data = await api("GET", "/api/reports" + qs({ status: "pending", limit: 200 })); } catch (e) { return fail(e); }
    setPendingBadge(data.total);
    countEl.textContent = data.total > data.count ? `Hiển thị ${data.count} / ${data.total} email chờ duyệt` : `${data.total} email chờ duyệt`;
    renderBulk();
    if (!data.reports.length) {
      tableBox.replaceChildren(h("div", { class: "empty" }, "Không còn email chờ duyệt 🎉"));
      return;
    }
    const allBox = h("input", { type: "checkbox", "aria-label": "Chọn tất cả",
      checked: data.reports.every((r) => selected.has(r.id)),
      onchange: (e) => { for (const r of data.reports) e.target.checked ? selected.add(r.id) : selected.delete(r.id); load(); } });
    tableBox.replaceChildren(h("table", {},
      h("thead", {}, h("tr", {}, h("th", { class: "check" }, allBox), h("th", {}, "Gửi lúc"), h("th", {}, "Người gửi"),
        h("th", {}, "Tiêu đề / nội dung"), h("th", {}))),
      h("tbody", {}, data.reports.map((r) => {
        const sel = catSelect("khac", { "aria-label": "Nhóm" });
        return h("tr", { class: "clickable", onclick: (e) => { if (!e.target.closest("input,button,select")) reportDetail(r.id, load); } },
          h("td", { class: "check" }, h("input", { type: "checkbox", checked: selected.has(r.id), "aria-label": "Chọn",
            onchange: (e) => { e.target.checked ? selected.add(r.id) : selected.delete(r.id); renderBulk(); } })),
          h("td", { class: "nowrap muted" }, fmtDateTime(r.sent_at)),
          h("td", { class: "emp" }, h("div", {}, r.employee_name),
            r.employee_name !== r.sender_email ? h("div", { class: "muted small" }, r.sender_email) : null),
          h("td", { class: "subject" }, h("div", { class: "title" }, r.subject || "(không tiêu đề)"), h("div", { class: "preview" }, r.preview)),
          h("td", {}, h("div", { class: "review-actions" }, sel,
            h("button", { class: "btn sm", type: "button", onclick: () => decide([{ id: r.id, action: "keep", category: sel.value }]) }, "Giữ"),
            h("button", { class: "btn danger sm", type: "button", onclick: () => decide([{ id: r.id, action: "discard", note: "Loại thủ công" }]) }, "Loại"))));
      }))));
  }
  await load();
}

/* ------------------------------------------------------------------ */
/* QUY TẮC LỌC                                                         */
/* ------------------------------------------------------------------ */
async function viewRules(root) {
  const data = await api("GET", "/api/rules");
  const rulesTa = h("textarea", { rows: 18, class: "mono", value: data.filter_rules });
  const catsTa = h("textarea", { rows: 12, class: "mono",
    value: data.categories.map((c) => `${c.code} | ${c.name}`).join("\n") });
  const save = h("button", { class: "btn primary", type: "button", onclick: async () => {
    const categories = catsTa.value.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
      const [code, ...rest] = l.split("|");
      return { code: code.trim(), name: rest.join("|").trim() || code.trim() };
    });
    save.disabled = true;
    try {
      const r = await api("PUT", "/api/rules", { filter_rules: rulesTa.value, categories });
      state.cats = r.categories;
      catsTa.value = r.categories.map((c) => `${c.code} | ${c.name}`).join("\n");
      toast("Đã lưu quy tắc lọc");
    } catch (e) { fail(e); } finally { save.disabled = false; }
  } }, "Lưu quy tắc");

  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Quy tắc lọc"),
      h("div", { class: "actions" },
        h("button", { class: "btn", type: "button", onclick: () => { rulesTa.value = data.default_rules; } }, "Dùng quy tắc mặc định"),
        save)),
    h("p", { class: "muted" }, "Claude đọc quy tắc này mỗi lần lọc email chờ duyệt (tool get_pending_emails). ",
      "Bạn cũng có thể nói với Claude: “từ nay giữ mọi email từ @doitac.vn” — Claude sẽ tự cập nhật bằng update_filter_rules."),
    h("div", { class: "grid two-col" },
      h("div", { class: "panel panel-pad" }, h("h2", {}, "Tiêu chí giữ / loại"), rulesTa),
      h("div", { class: "panel panel-pad" }, h("h2", {}, "Nhóm phân loại"),
        h("p", { class: "muted small" }, "Mỗi dòng: mã | mô tả. Mã viết không dấu, ví dụ: khach_hang | Khách hàng, đối tác. ",
          "Nhóm “bao_cao_ngay” dùng để kiểm tra ai đã nộp báo cáo."),
        catsTa)));
}

boot();

/* ------------------------------------------------------------------ */
/* LỊCH SỬ TRẢ LỜI CỦA TRỢ LÝ (Zalo)                                   */
/* ------------------------------------------------------------------ */
const REPLY_LABEL = { sent: "Đã trả lời", skipped: "Bỏ qua", claimed: "Đang soạn" };
const REPLY_BADGE = { sent: "ok", skipped: "warn", claimed: "primary" };
const replyFilter = { q: "", conversation_id: "", status: "", asker: "", date_from: "", date_to: "", offset: 0, limit: 50 };

function fmtMinutes(m) {
  if (m == null) return "—";
  if (m < 1) return "< 1 phút";
  if (m < 60) return `${Math.round(m)} phút`;
  const hrs = Math.floor(m / 60);
  const mins = Math.round(m % 60);
  return mins ? `${hrs} giờ ${mins} phút` : `${hrs} giờ`;
}
function replyBadge(r) {
  if (r.status === "claimed" && r.stale) return h("span", { class: "badge danger", title: "Đã nhận nhưng chưa ghi kết quả quá 30 phút" }, "Dở dang");
  return h("span", { class: "badge " + (REPLY_BADGE[r.status] || "") }, REPLY_LABEL[r.status] || r.status);
}
const clip = (s, n = 160) => (s && s.length > n ? s.slice(0, n).trimEnd() + "…" : s || "");

async function viewReplies(root) {
  const f = replyFilter;
  const today = state.me.today;
  const convs = (await api("GET", "/api/zalo/conversations")).conversations;
  const statsBox = h("div", {});
  const tableBox = h("div", { class: "table-wrap" });
  const pager = h("div", { class: "pager" });
  const set = (k) => (e) => { f[k] = e.target.value; f.offset = 0; reload(); };

  const toolbar = h("div", { class: "toolbar" },
    h("label", { class: "field grow" }, "Tìm câu hỏi / câu trả lời (không cần dấu)",
      h("input", { type: "search", value: f.q, placeholder: "vd: doanh so, chua nop…", oninput: debounce(set("q")) })),
    h("label", { class: "field" }, "Hội thoại",
      h("select", { onchange: set("conversation_id") }, h("option", { value: "" }, "Tất cả"),
        convs.map((c) => h("option", { value: c.id, selected: String(c.id) === String(f.conversation_id) }, c.name)))),
    h("label", { class: "field" }, "Người hỏi",
      h("input", { type: "search", value: f.asker, placeholder: "tên", oninput: debounce(set("asker")) })),
    h("label", { class: "field" }, "Trạng thái",
      h("select", { onchange: set("status") }, h("option", { value: "" }, "Tất cả"),
        Object.entries(REPLY_LABEL).map(([v, l]) => h("option", { value: v, selected: v === f.status }, l)))),
    h("label", { class: "field" }, "Từ ngày", h("input", { type: "date", value: f.date_from, max: today, onchange: set("date_from") })),
    h("label", { class: "field" }, "Đến ngày", h("input", { type: "date", value: f.date_to, max: today, onchange: set("date_to") })),
    h("button", { class: "btn", type: "button", onclick: () => {
      Object.assign(f, { q: "", conversation_id: "", status: "", asker: "", date_from: "", date_to: "", offset: 0 });
      route();
    } }, "Xoá lọc"));

  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Lịch sử trả lời của trợ lý"),
      h("div", { class: "muted" }, "Câu hỏi trên Zalo (CEO nhắn riêng, nhóm trợ lý) và câu trả lời trợ lý đã gửi")),
    statsBox,
    h("div", { class: "spacer" }),
    h("div", { class: "panel" }, toolbar, tableBox, pager));

  async function loadStats() {
    const dt = f.date_to || today;
    const df = f.date_from || addDays(dt, -13);
    const st = await api("GET", "/api/replies/stats" + qs({ date_from: df, date_to: dt }));
    const card = (label, value, sub) => h("div", { class: "panel panel-pad card" },
      h("div", { class: "label" }, label), h("div", { class: "value" + (String(value).length > 8 ? " sm" : "") }, value),
      sub ? h("div", { class: "sub" }, sub) : null);
    const rt = st.response_minutes;

    // Biểu đồ theo ngày (tối đa 31 ngày cuối của khoảng)
    const perDay = Object.fromEntries(st.per_day.map((d) => [d.day, d]));
    const days = [];
    for (let d = dt, i = 0; d >= df && i < 31; d = addDays(d, -1), i++) days.unshift(d);
    const total = (x) => (x ? x.sent + x.skipped + x.claimed : 0);
    const max = Math.max(1, ...days.map((d) => total(perDay[d])));
    const bars = h("div", { class: "bars" }, days.map((d) => {
      const x = perDay[d] || { sent: 0, skipped: 0, claimed: 0 };
      const n = total(x);
      const seg = (v, cls) => {
        if (!v) return null;
        const s = h("div", { class: "seg " + cls });
        s.style.height = `${(v / n) * 100}%`;
        return s;
      };
      const stack = h("div", { class: "stack" + (n ? "" : " zero"),
        title: `${fmtDate(d)}: ${x.sent} đã trả lời, ${x.skipped} bỏ qua${x.claimed ? `, ${x.claimed} đang soạn` : ""}` },
      seg(x.claimed, "primary"), seg(x.skipped, "warn"), seg(x.sent, "ok"));
      stack.style.height = `${Math.max(2, (n / max) * 100)}%`;
      const wd = WEEKDAYS[new Date(d + "T00:00:00").getDay()];
      return h("div", { class: "bar clickable", title: "Xem câu hỏi ngày này",
        onclick: () => { Object.assign(f, { date_from: d, date_to: d, offset: 0 }); route(); } },
      h("span", { class: "n" }, n || ""), stack, h("span", { class: "d" }, h("span", { class: "wd" }, wd + " "), d.slice(8)));
    }));
    const pickConv = (id) => (e) => { e.preventDefault(); Object.assign(f, { conversation_id: String(id), offset: 0 }); route(); };
    const pickAsker = (name) => (e) => { e.preventDefault(); Object.assign(f, { asker: name, offset: 0 }); route(); };

    statsBox.replaceChildren(
      h("div", { class: "grid cards four" },
        card("Câu hỏi", st.total, `${fmtDate(df)} → ${fmtDate(dt)}`),
        card("Đã trả lời", st.by_status.sent, st.total ? `${Math.round((st.by_status.sent / st.total) * 100)}% số câu hỏi` : null),
        card("Bỏ qua", st.by_status.skipped, st.by_status.claimed ? `${st.by_status.claimed} câu đang soạn / dở dang` : "Không có câu dở dang"),
        card("Thời gian phản hồi", fmtMinutes(rt.median),
          rt.count ? `trung vị · TB ${fmtMinutes(rt.avg)} · chậm nhất ${fmtMinutes(rt.max)}` : "chưa có dữ liệu")),
      h("div", { class: "grid two-col" },
        h("div", { class: "panel panel-pad" }, h("h2", {}, "Theo ngày"),
          h("div", { class: "legend muted small" },
            h("span", { class: "dot ok" }), "Đã trả lời", h("span", { class: "dot warn" }), "Bỏ qua",
            h("span", { class: "dot primary" }), "Đang soạn"),
          bars),
        h("div", { class: "panel panel-pad" },
          h("h2", {}, "Theo hội thoại"),
          st.by_conversation.length
            ? h("ul", { class: "cat-list" }, st.by_conversation.map((c) => h("li", {},
              h("a", { href: "#/replies", onclick: pickConv(c.id) },
                c.name, h("span", { class: "muted small" }, c.kind === "direct" ? " · nhắn riêng" : " · nhóm")),
              h("span", { class: "nowrap" }, h("span", { class: "badge ok", title: "Đã trả lời" }, c.sent), " ",
                c.skipped ? h("span", { class: "badge warn", title: "Bỏ qua" }, c.skipped) : null))))
            : h("p", { class: "muted" }, "Chưa có câu hỏi nào trong khoảng này."),
          st.top_askers.length ? h("h2", { class: "mt" }, "Người hỏi nhiều nhất") : null,
          st.top_askers.length ? h("ul", { class: "cat-list" }, st.top_askers.map((a) => h("li", {},
            a.asker === "(không rõ)" ? h("span", {}, a.asker) : h("a", { href: "#/replies", onclick: pickAsker(a.asker) }, a.asker),
            h("span", { class: "badge" }, a.total)))) : null)));
  }

  async function loadTable() {
    tableBox.replaceChildren(h("div", { class: "empty" }, "Đang tải…"));
    let data;
    try { data = await api("GET", "/api/replies" + qs(f)); } catch (e) { fail(e); tableBox.replaceChildren(); return; }
    if (!data.replies.length) {
      tableBox.replaceChildren(h("div", { class: "empty" }, "Chưa có câu hỏi nào khớp bộ lọc."));
    } else {
      tableBox.replaceChildren(h("table", {},
        h("thead", {}, h("tr", {}, h("th", {}, "Hỏi lúc"), h("th", {}, "Người hỏi / hội thoại"), h("th", {}, "Câu hỏi → trả lời"),
          h("th", {}, "Trạng thái"), h("th", {}, "Phản hồi sau"))),
        h("tbody", {}, data.replies.map((r) => h("tr", { class: "clickable", onclick: () => replyDetail(r.id) },
          h("td", { class: "nowrap muted" }, fmtDateTime(r.asked_at || r.created_at)),
          h("td", { class: "emp" }, h("div", {}, r.asker || "(không rõ)"), h("div", { class: "muted small" }, r.conversation)),
          h("td", { class: "subject" }, h("div", { class: "title" }, clip(r.question, 200)),
            h("div", { class: "preview" }, r.status === "sent" ? "↳ " + clip(r.reply_text, 220) : (r.note ? "Ghi chú: " + clip(r.note, 200) : ""))),
          h("td", {}, replyBadge(r), r.sources ? h("div", { class: "muted small" }, `${r.sources} nguồn`) : null),
          h("td", { class: "nowrap muted" }, r.status === "sent" ? fmtMinutes(r.response_minutes) : "—"))))));
    }
    const from = data.total ? f.offset + 1 : 0;
    const to = f.offset + data.count;
    pager.replaceChildren(
      h("span", { class: "muted" }, `${from}–${to} / ${data.total} câu hỏi`),
      h("div", { class: "btns" },
        h("select", { onchange: (e) => { f.limit = +e.target.value; f.offset = 0; loadTable(); } },
          [20, 50, 100, 200].map((n) => h("option", { value: n, selected: n === f.limit }, `${n} / trang`))),
        h("button", { class: "btn sm", type: "button", disabled: f.offset === 0, onclick: () => { f.offset = Math.max(0, f.offset - f.limit); loadTable(); } }, "‹ Trước"),
        h("button", { class: "btn sm", type: "button", disabled: to >= data.total, onclick: () => { f.offset += f.limit; loadTable(); } }, "Sau ›")));
  }

  function reload() { loadStats().catch(fail); loadTable(); }
  await Promise.all([loadStats(), loadTable()]);
}

async function replyDetail(id) {
  let r;
  try { r = await api("GET", `/api/replies/${id}`); } catch (e) { return fail(e); }
  const row = (k, v) => (v ? [h("dt", {}, k), h("dd", {}, v)] : []);
  openModal({
    title: `Câu hỏi của ${r.asker || "(không rõ)"}`,
    wide: true,
    body: [
      h("dl", { class: "meta" },
        row("Hội thoại", `${r.conversation} (${r.kind === "direct" ? "nhắn riêng" : "nhóm"})`),
        row("Hỏi lúc", fmtDateTime(r.asked_at)),
        row("Trợ lý nhận lúc", fmtDateTime(r.created_at)),
        row("Trả lời lúc", r.replied_at ? `${fmtDateTime(r.replied_at)} (sau ${fmtMinutes(r.response_minutes)})` : null),
        row("Trạng thái", replyBadge(r)),
        row("Ghi chú", r.note),
        row("Mã", `#${r.id}`)),
      h("h2", { class: "mt" }, "Câu hỏi"),
      h("pre", { class: "body-text" }, r.question),
      h("h2", { class: "mt" }, "Trợ lý trả lời"),
      h("pre", { class: "body-text" }, r.reply_text || (r.status === "skipped" ? "(không trả lời)" : "(chưa có)")),
      r.source_reports.length ? h("h2", { class: "mt" }, `Nguồn email (${r.source_reports.length})`) : null,
      r.source_reports.length ? h("ul", { class: "people" }, r.source_reports.map((s) => h("li", {},
        s.missing ? h("div", { class: "muted" }, `Email #${s.id} (đã bị xoá)`)
          : h("div", { class: "who" }, h("div", {}, s.subject || "(không tiêu đề)"),
            h("div", {}, `${s.employee_name} · ${fmtDate(s.report_date)}${s.summary ? " · " + clip(s.summary, 120) : ""}`)),
        s.missing ? null : h("button", { class: "btn sm", type: "button", onclick: () => reportDetail(s.id) }, "Xem")))) : null,
      r.source_zalo.length ? h("h2", { class: "mt" }, `Nguồn tin Zalo (${r.source_zalo.length})`) : null,
      r.source_zalo.length ? h("ul", { class: "people" }, r.source_zalo.map((s) => h("li", {},
        s.missing ? h("div", { class: "muted" }, `Tin Zalo #${s.id} (đã bị xoá)`)
          : h("div", { class: "who" }, h("div", {}, s.summary || clip(s.text, 200)),
            h("div", {}, `${s.sender || "?"} · ${s.conversation} · ${fmtDateTime(s.sent_at)}`)),
        s.missing ? null : h("button", { class: "btn sm", type: "button", onclick: () => messageDetail(s.id) }, "Xem")))) : null,
    ],
    footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Đóng")],
  });
}

/* ------------------------------------------------------------------ */
/* TIN NHẮN ZALO ĐÃ THU THẬP                                           */
/* ------------------------------------------------------------------ */
const msgFilter = { q: "", conversation_id: "", sender: "", category: "", important: "", has_images: "",
  date_from: "", date_to: "", offset: 0, limit: 50 };
const IMG_STATUS = {
  ok: ["Đã đọc chữ", "ok"], no_text: ["Không có chữ", ""], described: ["Chỉ có mô tả", ""],
  ocr_pending: ["Đang OCR", "primary"], downloading: ["Đang tải", "primary"],
  download_failed: ["Không tải được", "warn"], no_ocr: ["Chưa OCR", "warn"], error: ["Lỗi OCR", "danger"],
};

/** Mở trang tin nhắn đã thu thập với bộ lọc cho sẵn. */
function showMessages(filter) {
  Object.assign(msgFilter, { q: "", conversation_id: "", sender: "", category: "", important: "", has_images: "",
    date_from: "", date_to: "", offset: 0 }, filter);
  closeModal();
  if (location.hash === "#/messages") route(); else location.hash = "#/messages";
}

async function viewMessages(root) {
  const f = msgFilter;
  const today = state.me.today;
  const selected = new Set();
  const convs = (await api("GET", "/api/zalo/conversations")).conversations;
  const statsBox = h("div", {});
  const bulkbar = h("div", { class: "bulkbar", hidden: true });
  const tableBox = h("div", { class: "table-wrap" });
  const pager = h("div", { class: "pager" });
  const set = (k) => (e) => {
    f[k] = e.target.type === "checkbox" ? (e.target.checked ? "1" : "") : e.target.value;
    f.offset = 0;
    selected.clear();
    reload();
  };

  const toolbar = h("div", { class: "toolbar" },
    h("label", { class: "field grow" }, "Tìm nội dung (không cần dấu)",
      h("input", { type: "search", value: f.q, placeholder: "vd: cong no, tien do, hop dong…", oninput: debounce(set("q")) })),
    h("label", { class: "field" }, "Hội thoại",
      h("select", { onchange: set("conversation_id") }, h("option", { value: "" }, "Tất cả"),
        convs.map((c) => h("option", { value: c.id, selected: String(c.id) === String(f.conversation_id) }, c.name)))),
    h("label", { class: "field" }, "Người gửi",
      h("input", { type: "search", value: f.sender, placeholder: "tên", oninput: debounce(set("sender")) })),
    h("label", { class: "field" }, "Nhóm", catSelect(f.category, { onchange: set("category") }, true)),
    h("label", { class: "field" }, "Từ ngày", h("input", { type: "date", value: f.date_from, max: today, onchange: set("date_from") })),
    h("label", { class: "field" }, "Đến ngày", h("input", { type: "date", value: f.date_to, max: today, onchange: set("date_to") })),
    h("label", { class: "check-label field" }, h("input", { type: "checkbox", checked: !!f.important, onchange: set("important") }), "Chỉ tin quan trọng"),
    h("label", { class: "check-label field" }, h("input", { type: "checkbox", checked: !!f.has_images, onchange: set("has_images") }), "Có ảnh"),
    h("button", { class: "btn", type: "button", onclick: () => showMessages({}) }, "Xoá lọc"));

  root.append(
    h("div", { class: "page-head" },
      h("div", {}, h("h1", {}, "Tin nhắn Zalo đã thu thập"),
        h("p", { class: "page-sub" }, "Thông tin công việc trợ lý đã lưu từ các hội thoại Zalo đang theo dõi. Tin xã giao / không liên quan không được lưu.")),
      h("div", { class: "actions" }, h("a", { class: "btn", href: "#/zalo" }, "Cấu hình hội thoại"))),
    statsBox,
    h("div", { class: "spacer" }),
    h("div", { class: "panel" }, toolbar, bulkbar, tableBox, pager));

  async function loadStats() {
    const dt = f.date_to || today;
    const df = f.date_from || addDays(dt, -13);
    const st = await api("GET", "/api/zalo/messages/stats" + qs({ date_from: df, date_to: dt, conversation_id: f.conversation_id }));
    const card = (label, value, sub) => h("div", { class: "panel panel-pad card" },
      h("div", { class: "label" }, label), h("div", { class: "value" }, value), sub ? h("div", { class: "sub" }, sub) : null);

    const perDay = Object.fromEntries(st.per_day.map((d) => [d.day, d]));
    const days = [];
    for (let d = dt, i = 0; d >= df && i < 31; d = addDays(d, -1), i++) days.unshift(d);
    const max = Math.max(1, ...days.map((d) => (perDay[d] ? perDay[d].total : 0)));
    const bars = h("div", { class: "bars" }, days.map((d) => {
      const x = perDay[d] || { total: 0, important: 0 };
      const seg = (v, cls) => {
        if (!v) return null;
        const s = h("div", { class: "seg " + cls });
        s.style.height = `${(v / x.total) * 100}%`;
        return s;
      };
      const stack = h("div", { class: "stack" + (x.total ? "" : " zero"),
        title: `${fmtDate(d)}: ${x.total} tin${x.important ? `, ${x.important} quan trọng` : ""}` },
      seg(x.important, "warn"), seg(x.total - x.important, "primary"));
      stack.style.height = `${Math.max(2, (x.total / max) * 100)}%`;
      const wd = WEEKDAYS[new Date(d + "T00:00:00").getDay()];
      return h("div", { class: "bar clickable", title: "Xem tin ngày này",
        onclick: () => { Object.assign(f, { date_from: d, date_to: d, offset: 0 }); route(); } },
      h("span", { class: "n" }, x.total || ""), stack, h("span", { class: "d" }, h("span", { class: "wd" }, wd + " "), d.slice(8)));
    }));
    const pick = (patch) => (e) => { e.preventDefault(); Object.assign(f, patch, { offset: 0 }); route(); };
    const catMax = Math.max(1, ...st.by_category.map((c) => c.total));

    statsBox.replaceChildren(
      h("div", { class: "grid cards four" },
        card("Tin đã thu thập", st.total.toLocaleString("vi-VN"), `${fmtDate(df)} → ${fmtDate(dt)}`),
        card("Tin quan trọng", st.important, st.total ? `${Math.round((st.important / st.total) * 100)}% · vướng mắc / gấp / cần CEO quyết` : "vướng mắc / gấp / cần CEO quyết"),
        card("Hội thoại có tin", st.conversations, `${st.senders} người gửi khác nhau`),
        card("Ảnh trong tin", st.images, "bảng tính, chứng từ… (đọc chữ bằng OCR / Claude)")),
      h("div", { class: "grid two-col" },
        h("div", { class: "panel panel-pad" }, h("h2", {}, "Theo ngày"),
          h("div", { class: "legend muted small" }, h("span", { class: "dot primary" }), "Tin thường", h("span", { class: "dot warn" }), "Quan trọng"),
          bars,
          st.by_category.length ? h("h2", { class: "mt" }, "Theo nhóm") : null,
          st.by_category.length ? h("ul", { class: "cat-list" }, st.by_category.map((c) => {
            const mini = h("div", { class: "mini" }, h("span"));
            mini.firstChild.style.width = `${(c.total / catMax) * 100}%`;
            return h("li", {}, h("div", { class: "bar-cell" },
              h("a", { href: "#/messages", title: catName(c.code), onclick: pick({ category: c.code }) }, catLabel(c.code)), mini),
            h("span", { class: "badge" }, c.total));
          })) : null),
        h("div", { class: "panel panel-pad" },
          h("h2", {}, "Theo hội thoại"),
          st.by_conversation.length
            ? h("ul", { class: "cat-list" }, st.by_conversation.map((c) => h("li", {},
              h("a", { href: "#/messages", onclick: pick({ conversation_id: String(c.id) }), title: c.last_at ? `Tin gần nhất ${fmtDateTime(c.last_at)}` : null },
                c.name, h("span", { class: "muted small" }, c.kind === "direct" ? " · nhắn riêng" : " · nhóm")),
              h("span", { class: "nowrap" }, h("span", { class: "badge" }, c.total), " ",
                c.important ? h("span", { class: "badge warn", title: "Quan trọng" }, c.important) : null))))
            : h("p", { class: "muted" }, "Chưa có tin nào trong khoảng này."),
          st.top_senders.length ? h("h2", { class: "mt" }, "Người gửi nhiều nhất") : null,
          st.top_senders.length ? h("ul", { class: "cat-list" }, st.top_senders.map((s) => h("li", {},
            s.sender === "(không rõ)" ? h("span", {}, s.sender) : h("a", { href: "#/messages", onclick: pick({ sender: s.sender }) }, s.sender),
            h("span", { class: "badge" }, s.total)))) : null)));
  }

  function renderBulk() {
    bulkbar.hidden = selected.size === 0;
    bulkbar.replaceChildren(
      h("span", {}, `Đã chọn ${selected.size} tin`),
      h("button", { class: "btn danger sm", type: "button", onclick: async () => {
        if (!(await confirmBox("Xoá tin nhắn", `Xoá hẳn ${selected.size} tin đã chọn khỏi dữ liệu của trợ lý? Không thể hoàn tác (tin gốc trên Zalo không bị ảnh hưởng).`))) return;
        try {
          const r = await api("POST", "/api/zalo/messages/delete", { ids: [...selected] });
          toast(`Đã xoá ${r.deleted} tin`);
          selected.clear();
          reload();
        } catch (e) { fail(e); }
      } }, "Xoá đã chọn"),
      h("button", { class: "btn ghost sm", type: "button", onclick: () => { selected.clear(); loadTable(); } }, "Bỏ chọn"));
  }

  async function loadTable() {
    tableBox.replaceChildren(h("div", { class: "empty" }, "Đang tải…"));
    let data;
    try { data = await api("GET", "/api/zalo/messages" + qs(f)); } catch (e) { fail(e); tableBox.replaceChildren(); return; }
    renderBulk();
    if (!data.messages.length) {
      tableBox.replaceChildren(h("div", { class: "empty" },
        convs.some((c) => c.mode !== "off") ? "Không có tin nào khớp bộ lọc."
          : h("p", {}, "Chưa theo dõi hội thoại Zalo nào — ", h("a", { href: "#/zalo" }, "thêm hội thoại"), " để trợ lý bắt đầu thu thập.")));
    } else {
      const allBox = h("input", { type: "checkbox", "aria-label": "Chọn tất cả",
        checked: data.messages.every((m) => selected.has(m.id)),
        onchange: (e) => {
          for (const m of data.messages) e.target.checked ? selected.add(m.id) : selected.delete(m.id);
          loadTable();
        } });
      tableBox.replaceChildren(h("table", {},
        h("thead", {}, h("tr", {}, h("th", { class: "check" }, allBox), h("th", {}, "Gửi lúc"), h("th", {}, "Người gửi / hội thoại"),
          h("th", {}, "Nội dung"), h("th", {}, "Nhóm"), h("th", {}, "Thu thập lúc"))),
        h("tbody", {}, data.messages.map((m) => h("tr", { class: "clickable", onclick: (e) => {
          if (e.target.closest("input,button,a")) return;
          messageDetail(m.id, reload);
        } },
          h("td", { class: "check" }, h("input", { type: "checkbox", checked: selected.has(m.id), "aria-label": "Chọn",
            onchange: (e) => { e.target.checked ? selected.add(m.id) : selected.delete(m.id); renderBulk(); } })),
          h("td", { class: "nowrap muted" }, fmtDateTime(m.sent_at)),
          h("td", { class: "emp" }, h("div", {}, m.sender || "(không rõ)"), h("div", { class: "muted small" }, m.conversation)),
          h("td", { class: "subject" },
            h("div", { class: "title" }, m.summary || clip(m.text, 160)),
            m.summary ? h("div", { class: "preview" }, clip(m.text, 220)) : null,
            tagChips(m.tags)),
          h("td", {},
            m.important ? h("span", { class: "badge warn" }, "Quan trọng") : null,
            m.category ? h("span", { class: "badge primary", title: catName(m.category) }, catLabel(m.category)) : null,
            m.images ? h("div", { class: "muted small" }, `${m.images} ảnh`) : null),
          h("td", { class: "nowrap muted" }, fmtDateTime(m.created_at)))))));
    }
    const from = data.total ? f.offset + 1 : 0;
    const to = f.offset + data.count;
    pager.replaceChildren(
      h("span", { class: "muted" }, `${from}–${to} / ${data.total} tin`),
      h("div", { class: "btns" },
        h("select", { onchange: (e) => { f.limit = +e.target.value; f.offset = 0; loadTable(); } },
          [20, 50, 100, 200].map((n) => h("option", { value: n, selected: n === f.limit }, `${n} / trang`))),
        h("button", { class: "btn sm", type: "button", disabled: f.offset === 0, onclick: () => { f.offset = Math.max(0, f.offset - f.limit); loadTable(); } }, "‹ Trước"),
        h("button", { class: "btn sm", type: "button", disabled: to >= data.total, onclick: () => { f.offset += f.limit; loadTable(); } }, "Sau ›")));
  }

  function reload() { loadStats().catch(fail); loadTable(); }
  await Promise.all([loadStats(), loadTable()]);
}

async function messageDetail(id, onChange) {
  let m;
  try { m = await api("GET", `/api/zalo/messages/${id}`); } catch (e) { return fail(e); }
  const row = (k, v) => (v ? [h("dt", {}, k), h("dd", {}, v)] : []);
  const isUrl = (u) => /^https?:\/\//i.test(u || "");
  openModal({
    title: `Tin của ${m.sender || "(không rõ)"} — ${m.conversation}`,
    wide: true,
    body: [
      h("dl", { class: "meta" },
        row("Hội thoại", `${m.conversation} (${m.kind === "direct" ? "nhắn riêng" : "nhóm"})`),
        row("Người gửi", m.sender),
        row("Gửi lúc", fmtDateTime(m.sent_at)),
        row("Thu thập lúc", fmtDateTime(m.created_at)),
        row("Nhóm", m.category ? `${catLabel(m.category)} — ${catName(m.category)}` : null),
        row("Mức độ", m.important ? h("span", { class: "badge warn" }, "Quan trọng") : null),
        row("Tóm tắt", m.summary),
        row("Tags", (m.tags || []).map((t) => "#" + t).join(" ")),
        row("Mã", `#${m.id}`)),
      h("h2", { class: "mt" }, "Nguyên văn"),
      h("pre", { class: "body-text" }, m.text),
      m.images.length ? h("h2", { class: "mt" }, `Ảnh trong tin (${m.images.length})`) : null,
      ...m.images.map((i) => {
        const [label, tone] = IMG_STATUS[i.status] || [i.status, ""];
        return h("details", { class: "attachment mt", open: m.images.length === 1 && !!i.text },
          h("summary", {},
            h("strong", {}, i.description || "Ảnh"),
            h("span", { class: "badge " + tone }, label),
            i.source ? h("span", { class: "muted small" }, i.source === "ocr" ? "đọc bằng OCR" : "Claude đọc") : null,
            isUrl(i.url) ? h("a", { href: i.url, target: "_blank", rel: "noopener noreferrer", class: "small" }, "Mở ảnh gốc") : null),
          i.text ? h("pre", { class: "body-text" }, i.text)
            : h("p", { class: "muted small" }, i.note || (i.status === "ocr_pending" ? "Đang chờ OCR, mở lại sau vài phút." : "Không có chữ đọc được từ ảnh này.")));
      }),
      m.used_in_replies.length ? h("h2", { class: "mt" }, `Trợ lý đã dùng tin này để trả lời (${m.used_in_replies.length})`) : null,
      m.used_in_replies.length ? h("ul", { class: "people" }, m.used_in_replies.map((r) => h("li", {},
        h("div", { class: "who" }, h("div", {}, clip(r.question, 200)),
          h("div", {}, `${r.asker || "(không rõ)"} · ${fmtDateTime(r.asked_at)}`)),
        h("button", { class: "btn sm", type: "button", onclick: () => replyDetail(r.id) }, "Xem")))) : null,
    ],
    footer: [
      h("button", { class: "btn danger left", type: "button", onclick: async () => {
        if (!(await confirmBox("Xoá tin nhắn", "Xoá hẳn tin này khỏi dữ liệu của trợ lý? Không thể hoàn tác (tin gốc trên Zalo không bị ảnh hưởng)."))) return;
        try {
          await api("POST", "/api/zalo/messages/delete", { ids: [m.id] });
          toast("Đã xoá tin");
          closeModal();
          onChange && onChange();
        } catch (e) { fail(e); }
      } }, "Xoá"),
      h("button", { class: "btn", type: "button", onclick: closeModal }, "Đóng"),
      h("button", { class: "btn primary", type: "button", onclick: () => messageForm(m, onChange) }, "Sửa phân loại"),
    ],
  });
}

function messageForm(m, onSaved) {
  const form = h("form", { class: "form-grid", id: "msg-form" },
    h("label", {}, "Nhóm", catSelect(m.category || "khac", { name: "category" })),
    h("label", { class: "check-label" }, h("input", { type: "checkbox", name: "important", checked: m.important }), "Quan trọng (vướng mắc / gấp / cần CEO quyết)"),
    h("label", { class: "full" }, "Tóm tắt", h("textarea", { name: "summary", rows: 3, class: "short", value: m.summary || "" })),
    h("label", { class: "full" }, "Tags (phân tách dấu phẩy)", h("input", { name: "tags", value: (m.tags || []).join(", ") })));
  const el = (n) => form.elements.namedItem(n);
  const save = h("button", { class: "btn primary", type: "submit", form: "msg-form" }, "Lưu");
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    save.disabled = true;
    try {
      await api("PUT", `/api/zalo/messages/${m.id}`, { category: el("category").value, important: el("important").checked,
        summary: el("summary").value, tags: el("tags").value });
      toast("Đã lưu");
      onSaved && onSaved();
      messageDetail(m.id, onSaved);
    } catch (e) { fail(e); } finally { save.disabled = false; }
  });
  openModal({ title: "Sửa phân loại tin nhắn", body: form,
    footer: [h("button", { class: "btn", type: "button", onclick: () => messageDetail(m.id, onSaved) }, "Huỷ"), save] });
}

/* ------------------------------------------------------------------ */
/* HỘI THOẠI ZALO: trợ lý được trả lời / chỉ đọc / ngừng theo dõi       */
/* ------------------------------------------------------------------ */
const MODE_INFO = {
  reply: { label: "Trợ lý được trả lời", badge: "ok",
    desc: "Trợ lý đọc và TRẢ LỜI khi có người hỏi / @ trợ lý." },
  read: { label: "Chỉ đọc", badge: "primary",
    desc: "Trợ lý đọc, lưu thông tin công việc, không trả lời câu hỏi. Chỉ gửi tin nhắc việc / nhắn hộ theo lệnh CEO (nếu bật nhắn chủ động)." },
  off: { label: "Ngừng theo dõi", badge: "",
    desc: "Trợ lý không mở hội thoại này nữa. Tin đã lưu và lịch sử trả lời vẫn giữ." },
};
const KIND_LABEL = { group: "Nhóm chat", direct: "Nhắn riêng" };
const zaloFilter = { mode: "", q: "" };

const askersList = (s) => (s || "").split(/[,\n]/).map((x) => x.trim()).filter(Boolean);

/** Một câu mô tả việc trợ lý sẽ làm với hội thoại này. */
function modeSentence(mode, kind, askers) {
  if (mode === "off") return "Trợ lý không quét hội thoại này.";
  if (mode === "read") return "Trợ lý đọc tin mới mỗi lượt và lưu thông tin công việc, không trả lời câu hỏi trong hội thoại này.";
  if (kind === "direct") {
    return askers.length
      ? `Trợ lý trả lời khi ${askers.join(" / ")} nhắn hỏi. Người khác nhắn: không trả lời.`
      : "Chưa khai báo người được hỏi — bắt buộc với hội thoại nhắn riêng.";
  }
  return askers.length
    ? `Trợ lý trả lời câu hỏi của ${askers.join(", ")} trong nhóm. Thành viên khác hỏi: không trả lời.`
    : "Trợ lý trả lời câu hỏi của MỌI thành viên trong nhóm (chỉ khi được hỏi / được @), chỉ chia sẻ thông tin công việc chung.";
}

async function viewZalo(root) {
  const f = zaloFilter;
  const countsBox = h("div", { class: "grid cards" });
  const tableBox = h("div", { class: "table-wrap" });
  const rulesBox = h("div", { class: "panel panel-pad" });
  let all = [];

  const search = h("input", { type: "search", value: f.q, placeholder: "Tìm tên hội thoại, ghi chú, người được hỏi…",
    oninput: debounce((e) => { f.q = e.target.value; render(); }, 200) });
  const seg = h("div", { class: "seg-group", role: "group", "aria-label": "Lọc theo chế độ" });

  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Hội thoại Zalo"),
      h("div", { class: "actions" }, h("button", { class: "btn primary", type: "button", onclick: () => zaloForm(null, load) }, "+ Thêm hội thoại"))),
    h("p", { class: "muted" }, "Chọn hội thoại nào trợ lý trả lời câu hỏi, hội thoại nào chỉ đọc. \"Nhắn chủ động\" = trợ lý được gửi tin nhắc việc và tin nhắn hộ khi CEO yêu cầu (mặc định bật cho mọi hội thoại đang theo dõi). Áp dụng ở lượt kế tiếp."),
    countsBox,
    h("div", { class: "spacer" }),
    h("div", { class: "panel" }, h("div", { class: "toolbar" }, seg, h("label", { class: "field grow" }, "Tìm", search)), tableBox),
    h("div", { class: "spacer" }),
    rulesBox);

  async function load() {
    tableBox.replaceChildren(h("div", { class: "empty" }, "Đang tải…"));
    try { all = (await api("GET", "/api/zalo/conversations")).conversations; } catch (e) { fail(e); return; }
    render();
  }

  function render() {
    const by = { reply: 0, read: 0, off: 0 };
    for (const c of all) by[c.mode]++;
    countsBox.replaceChildren(...Object.entries(MODE_INFO).map(([m, info]) =>
      h("button", { type: "button", class: "panel panel-pad card mode-card" + (f.mode === m ? " active" : ""),
        onclick: () => { f.mode = f.mode === m ? "" : m; render(); } },
      h("div", { class: "label" }, h("span", { class: "dot " + (info.badge || "muted") }), info.label),
      h("div", { class: "value" }, by[m]),
      h("div", { class: "sub" }, info.desc))));
    seg.replaceChildren(...[["", `Tất cả (${all.length})`], ["reply", "Được trả lời"], ["read", "Chỉ đọc"], ["off", "Ngừng theo dõi"]]
      .map(([m, l]) => h("button", { type: "button", class: "btn sm" + (f.mode === m ? " primary" : ""),
        "aria-pressed": f.mode === m ? "true" : "false", onclick: () => { f.mode = m; render(); } }, l)));

    const q = (f.q || "").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/đ/gi, "d").toLowerCase();
    const fold = (s) => (s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/đ/gi, "d").toLowerCase();
    const rows = all.filter((c) => (!f.mode || c.mode === f.mode)
      && (!q || fold([c.name, c.note, c.allowed_askers].join(" ")).includes(q)));
    if (!all.length) {
      tableBox.replaceChildren(h("div", { class: "empty" },
        h("p", {}, "Chưa có hội thoại nào."),
        h("button", { class: "btn primary", type: "button", onclick: () => zaloForm(null, load) }, "+ Thêm hội thoại đầu tiên")));
      return;
    }
    if (!rows.length) { tableBox.replaceChildren(h("div", { class: "empty" }, "Không có hội thoại nào khớp bộ lọc.")); return; }
    tableBox.replaceChildren(h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "Hội thoại"), h("th", {}, "Chế độ"), h("th", {}, "Ai được hỏi trợ lý"),
        h("th", {}, "Nhắn chủ động"), h("th", {}, "Tin đã lưu"), h("th", {}, "Đã trả lời"), h("th", {}, "Quét gần nhất"), h("th", {}))),
      h("tbody", {}, rows.map((c) => h("tr", { class: "clickable", onclick: (e) => { if (!e.target.closest("button")) zaloForm(c, load); } },
        h("td", { class: "subject" }, h("div", { class: "title" }, c.name),
          h("div", { class: "preview" }, KIND_LABEL[c.kind] + (c.note ? " · " + clip(c.note, 120) : ""))),
        h("td", {}, h("span", { class: "badge " + MODE_INFO[c.mode].badge }, MODE_INFO[c.mode].label)),
        h("td", { class: "small" }, c.mode !== "reply" ? h("span", { class: "muted" }, "—")
          : askersList(c.allowed_askers).length ? askersList(c.allowed_askers).join(", ")
            : h("span", { class: "badge warn", title: "Mọi thành viên nhóm đều hỏi được trợ lý" }, "Mọi thành viên")),
        h("td", {}, c.mode === "off" ? h("span", { class: "muted" }, "—")
          : h("span", { class: "badge " + (c.notify ? "ok" : ""), title: "Nhắc việc, nhắn hộ theo lệnh CEO" }, c.notify ? "Bật" : "Tắt")),
        h("td", { class: "muted" }, c.saved_messages
          ? h("a", { href: "#/messages", title: "Xem tin đã thu thập",
            onclick: (e) => { e.preventDefault(); showMessages({ conversation_id: String(c.id) }); } }, c.saved_messages) : 0),
        h("td", { class: "muted nowrap" }, c.questions ? `${c.replies_sent}/${c.questions}` : "—"),
        h("td", { class: "muted nowrap" }, c.last_scanned_at ? fmtDateTime(c.last_scanned_at) : "Chưa quét"),
        h("td", { class: "actions" },
          h("button", { class: "btn sm", type: "button", onclick: () => zaloForm(c, load) }, "Sửa"),
          h("button", { class: "btn danger sm", type: "button", onclick: () => deleteConversation(c, load) }, "Xoá")))))));
  }

  async function loadRules() {
    const data = await api("GET", "/api/zalo/rules");
    const ta = h("textarea", { rows: 20, class: "mono", value: data.rules, "aria-label": "Quy tắc Zalo" });
    const save = h("button", { class: "btn primary", type: "button", onclick: async () => {
      save.disabled = true;
      try { await api("PUT", "/api/zalo/rules", { rules: ta.value }); toast("Đã lưu quy tắc Zalo"); } catch (e) { fail(e); } finally { save.disabled = false; }
    } }, "Lưu quy tắc");
    rulesBox.replaceChildren(
      h("div", { class: "page-head" }, h("h2", {}, "Quy tắc thu thập & trả lời trên Zalo"),
        h("div", { class: "actions" },
          h("button", { class: "btn", type: "button", onclick: () => { ta.value = data.default_rules; toast("Đã điền quy tắc mặc định — bấm Lưu để áp dụng"); } }, "Khôi phục mặc định"),
          save)),
      h("p", { class: "muted small" }, "Trợ lý đọc quy tắc này mỗi lượt: tin nào cần lưu, trả lời thế nào, thông tin gì không được chia sẻ trong nhóm."),
      ta);
  }

  await Promise.all([load(), loadRules().catch(fail)]);
}

function zaloForm(c, onSaved) {
  const isEdit = !!(c && c.id);
  const v = c || { kind: "group", mode: "read" };
  const radio = (name, value, checked, title, desc) => h("label", { class: "option" },
    h("input", { type: "radio", name, value, checked }),
    h("span", {}, h("strong", {}, title), desc ? h("span", { class: "muted small" }, desc) : null));

  const askersTa = h("textarea", { name: "allowed_askers", rows: 3, class: "short", value: askersList(v.allowed_askers).join("\n"),
    placeholder: "Mỗi dòng một tên, đúng tên hiển thị trên Zalo\nvd: Doãn Quốc Thái" });
  const askersHint = h("span", { class: "muted small" });
  const askersRow = h("label", { class: "full" }, "Ai được hỏi trợ lý", askersTa, askersHint);
  const summary = h("div", { class: "mode-summary full", role: "status" });

  const form = h("form", { class: "form-grid", id: "zalo-form" },
    h("label", { class: "full" }, "Tên hội thoại *",
      h("input", { name: "name", required: true, maxLength: 200, value: v.name || "", placeholder: "vd: Trợ lý CEO TLC VIỆT NAM" }),
      h("span", { class: "muted small" }, "Gõ đúng tên hiển thị trên Zalo Web — trợ lý dùng tên này để tìm hội thoại.")),
    h("fieldset", { class: "full options two" }, h("legend", {}, "Loại"),
      radio("kind", "group", v.kind !== "direct", "Nhóm chat", null),
      radio("kind", "direct", v.kind === "direct", "Nhắn riêng (1-1)", null)),
    h("fieldset", { class: "full options" }, h("legend", {}, "Chế độ"),
      ...Object.entries(MODE_INFO).map(([m, info]) => radio("mode", m, (v.mode || "read") === m, info.label, info.desc))),
    askersRow,
    h("label", { class: "check-label full", id: "notify-row" }, h("input", { name: "notify", type: "checkbox", checked: v.notify !== false }),
      "Cho trợ lý chủ động nhắn trong hội thoại này: nhắc việc được giao ở đây, nhắn hộ khi CEO yêu cầu"),
    h("label", { class: "full" }, "Ghi chú cho trợ lý",
      h("textarea", { name: "note", rows: 3, class: "short", value: v.note || "", placeholder: "Nhóm này là gì, gồm ai, cần chú ý thông tin gì, xưng hô thế nào" })),
    summary);

  const el = (n) => form.elements.namedItem(n);
  function update() {
    const mode = el("mode").value;
    const kind = el("kind").value;
    const askers = askersList(askersTa.value);
    askersRow.hidden = mode !== "reply";
    form.querySelector("#notify-row").hidden = mode === "off";
    askersTa.required = mode === "reply" && kind === "direct";
    askersHint.textContent = kind === "direct"
      ? "Bắt buộc: tên hiển thị của CEO. Chỉ người này nhắn mới được trả lời."
      : "Để trống = mọi thành viên trong nhóm đều hỏi được trợ lý.";
    summary.className = "mode-summary full " + (mode === "reply" ? (kind === "direct" && !askers.length ? "danger" : "ok") : mode === "read" ? "primary" : "");
    summary.textContent = modeSentence(mode, kind, askers);
  }
  form.addEventListener("input", update);
  form.addEventListener("change", update);
  update();

  const save = h("button", { class: "btn primary", type: "submit", form: "zalo-form" }, isEdit ? "Lưu" : "Thêm");
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const mode = el("mode").value;
    const payload = { name: el("name").value, kind: el("kind").value, mode, note: el("note").value, notify: el("notify").checked,
      allowed_askers: mode === "reply" ? askersList(askersTa.value) : (isEdit ? askersList(v.allowed_askers) : []) };
    save.disabled = true;
    try {
      if (isEdit) await api("PUT", `/api/zalo/conversations/${c.id}`, payload);
      else await api("POST", "/api/zalo/conversations", payload);
      toast(isEdit ? "Đã lưu hội thoại" : "Đã thêm hội thoại");
      closeModal();
      onSaved && onSaved();
    } catch (ex) { fail(ex); } finally { save.disabled = false; }
  });
  openModal({
    title: isEdit ? "Sửa hội thoại Zalo" : "Thêm hội thoại Zalo",
    body: form,
    footer: [
      isEdit ? h("button", { class: "btn danger left", type: "button", onclick: () => deleteConversation(c, onSaved) }, "Xoá") : null,
      h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save],
  });
  if (!isEdit) setTimeout(() => el("name").focus(), 50);
}

async function deleteConversation(c, onDone) {
  const parts = [];
  if (c.saved_messages) parts.push(`${c.saved_messages} tin đã lưu`);
  if (c.questions) parts.push(`${c.questions} câu hỏi trong lịch sử trả lời`);
  const msg = `Xoá hẳn hội thoại "${c.name}"${parts.length ? " cùng " + parts.join(" và ") : ""}? Không thể hoàn tác.`
    + (parts.length ? " Muốn giữ dữ liệu thì chọn chế độ \"Ngừng theo dõi\" thay vì xoá." : "");
  if (!(await confirmBox("Xoá hội thoại", msg))) return;
  try {
    await api("DELETE", `/api/zalo/conversations/${c.id}`);
    toast("Đã xoá hội thoại");
    onDone && onDone();
  } catch (e) { fail(e); }
}

/* ------------------------------------------------------------------ */
/* CÔNG VIỆC & NHẮC VIỆC                                               */
/* ------------------------------------------------------------------ */
const TASK_TYPE = {
  giao_viec: "Giao việc", sep_can_lam: "CEO cần làm", cho_phan_hoi: "Chờ phản hồi",
  tro_ly_lam: "Trợ lý làm", nhac_hen: "Nhắc hẹn",
};
const TASK_TYPE_DESC = {
  giao_viec: "Giao cho nhân viên — trợ lý nhắc người làm, báo CEO khi trễ",
  sep_can_lam: "CEO cần làm / duyệt / quyết định — nhắc CEO",
  cho_phan_hoi: "Đang chờ người khác trả lời — nhắc CEO theo dõi",
  tro_ly_lam: "Giao cho trợ lý — tới giờ trợ lý tự làm rồi gửi kết quả",
  nhac_hen: "Nhắc lịch / hẹn đúng giờ",
};
const TASK_STATUS = { open: ["Đang mở", "primary"], in_progress: ["Đang làm", "warn"], done: ["Xong", "ok"], cancelled: ["Đã huỷ", ""] };
const TASK_SOURCE = { zalo: "Zalo", email: "Email", ceo: "Lệnh CEO", admin: "Trang quản trị" };
const TASK_EVENT = {
  created: "Ghi nhận", updated: "Sửa", reminded: "Nhắc", sent: "Đã gửi tin", escalated: "Báo CEO quá hạn",
  progress: "Tiến độ", done: "Xong", cancelled: "Huỷ", reopened: "Mở lại", note: "Ghi chú", job_due: "Tới giờ làm",
};
const OUTBOX_KIND = { reply: "Trả lời", relay: "Nhắn hộ", reminder: "Nhắc việc", overdue: "Báo quá hạn", digest: "Điểm việc", job: "Kết quả việc", report: "Báo cáo định kỳ" };
const OUTBOX_STATUS = {
  queued: ["Chờ gửi", "primary"], sending: ["Đang gửi", "warn"], sent: ["Đã gửi", "ok"],
  failed: ["Lỗi", "danger"], cancelled: ["Đã huỷ", ""], expired: ["Quá hạn gửi", ""],
};
const WEEKDAY_OPTS = [[1, "T2"], [2, "T3"], [3, "T4"], [4, "T5"], [5, "T6"], [6, "T7"], [7, "CN"]];
const taskFilter = { status: "active", type: "", q: "", assignee: "", offset: 0, limit: 50 };
const outboxFilter = { status: "pending", offset: 0, limit: 50 };

function taskStatusBadge(t) {
  if (t.overdue) return h("span", { class: "badge danger" }, "Quá hạn");
  const [l, c] = TASK_STATUS[t.status] || [t.status, ""];
  return h("span", { class: "badge " + c }, l);
}
function outboxBadge(o) {
  const [l, c] = OUTBOX_STATUS[o.status] || [o.status, ""];
  return h("span", { class: "badge " + c, title: o.error || null }, l);
}
function statCard(label, value, tone, sub, onclick, active) {
  return h("button", { type: "button", class: "panel panel-pad card mode-card" + (active ? " active" : ""), onclick },
    h("div", { class: "label" }, h("span", { class: "dot " + (tone || "muted") }), label),
    h("div", { class: "value" }, value ?? 0),
    sub ? h("div", { class: "sub" }, sub) : null);
}
function pagerFor(box, f, total, reload) {
  const from = total ? f.offset + 1 : 0;
  const to = Math.min(f.offset + f.limit, total);
  box.replaceChildren(h("span", { class: "muted" }, `${from}–${to} / ${total}`),
    h("div", { class: "btns" },
      h("button", { class: "btn sm", type: "button", disabled: f.offset <= 0, onclick: () => { f.offset = Math.max(0, f.offset - f.limit); reload(); } }, "‹ Trước"),
      h("button", { class: "btn sm", type: "button", disabled: to >= total, onclick: () => { f.offset += f.limit; reload(); } }, "Sau ›")));
}

async function viewTasks(root) {
  const f = taskFilter;
  const statsBox = h("div", { class: "grid cards" });
  const tableBox = h("div", { class: "table-wrap" });
  const pager = h("div", { class: "pager" });
  const settingsBox = h("div", { class: "panel panel-pad" });
  const seg = h("div", { class: "seg-group", role: "group", "aria-label": "Lọc theo trạng thái" });
  const set = (k) => (e) => { f[k] = e.target.value; f.offset = 0; load(); };
  const SEGS = [["active", "Đang mở"], ["overdue", "Quá hạn"], ["needs_confirm", "Cần xác nhận"], ["done", "Đã xong"],
    ["cancelled", "Đã huỷ"], ["all", "Tất cả"]];
  const pick = (v) => { f.status = v; f.offset = 0; renderSeg(); load(); };
  function renderSeg() {
    seg.replaceChildren(...SEGS.map(([v, l]) => h("button", { type: "button", class: "btn sm" + (f.status === v ? " primary" : ""),
      "aria-pressed": f.status === v ? "true" : "false", onclick: () => pick(v) }, l)));
  }
  renderSeg();
  const toolbar = h("div", { class: "toolbar" }, seg,
    h("label", { class: "field" }, "Loại", h("select", { onchange: set("type") }, h("option", { value: "" }, "Tất cả"),
      Object.entries(TASK_TYPE).map(([v, l]) => h("option", { value: v, selected: v === f.type, title: TASK_TYPE_DESC[v] }, l)))),
    h("label", { class: "field" }, "Người làm", h("input", { type: "search", value: f.assignee, placeholder: "tên", oninput: debounce(set("assignee")) })),
    h("label", { class: "field grow" }, "Tìm việc (không cần dấu)",
      h("input", { type: "search", value: f.q, placeholder: "vd: bao gia hoa phat", oninput: debounce(set("q")) })));

  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Công việc & nhắc việc"),
      h("div", { class: "actions" }, h("button", { class: "btn primary", type: "button", onclick: () => taskForm(null, load) }, "+ Thêm việc"))),
    h("p", { class: "muted" }, "Việc trợ lý ghi nhận từ nhóm Zalo, email và lệnh của CEO. Máy chủ tự nhắc theo hạn (trước hạn, sáng ngày đến hạn), "
      + "báo CEO việc quá hạn, gửi điểm việc buổi sáng và tổng kết cuối ngày. CEO nhắn \"xong #id\", \"dời #id sang thứ 6\" để cập nhật."),
    statsBox,
    h("div", { class: "panel" }, toolbar, tableBox, pager),
    h("div", { class: "spacer" }),
    settingsBox);

  async function load() {
    tableBox.replaceChildren(h("div", { class: "empty" }, "Đang tải…"));
    const params = { type: f.type, q: f.q, assignee: f.assignee, limit: f.limit, offset: f.offset };
    if (f.status === "needs_confirm") Object.assign(params, { status: "active", needs_confirm: 1 });
    else params.status = f.status;
    let data;
    try { data = await api("GET", "/api/tasks" + qs(params)); } catch (e) { fail(e); return; }
    const s = data.stats;
    statsBox.replaceChildren(
      statCard("Đang mở", s.active, "primary", "Chưa xong", () => pick("active"), f.status === "active"),
      statCard("Quá hạn", s.overdue, s.overdue ? "danger" : "ok", "Đã báo CEO sau 30 phút", () => pick("overdue"), f.status === "overdue"),
      statCard("Đến hạn hôm nay", s.due_today, s.due_today ? "warn" : "muted", "Trong số việc đang mở", () => pick("active")),
      statCard("Cần xác nhận", s.needs_confirm, s.needs_confirm ? "warn" : "muted", "Chưa rõ người / hạn — chưa nhắc", () => pick("needs_confirm"), f.status === "needs_confirm"),
      statCard("Xong 7 ngày qua", s.done_7d, "ok", null, () => pick("done"), f.status === "done"),
      statCard("Tin chờ gửi", s.outbox_pending, s.outbox_failed ? "danger" : "muted",
        s.outbox_failed ? `${s.outbox_failed} tin gửi lỗi` : "Hàng đợi gửi lên Zalo", () => { location.hash = "#/outbox"; }));
    pagerFor(pager, f, data.total, load);
    if (!data.tasks.length) {
      tableBox.replaceChildren(h("div", { class: "empty" }, f.status === "active" && !f.q && !f.type && !f.assignee
        ? "Chưa có việc nào đang mở. Trợ lý tự ghi nhận khi sếp giao việc trong nhóm Zalo / email, hoặc bấm “+ Thêm việc”."
        : "Không có việc nào khớp bộ lọc."));
      return;
    }
    tableBox.replaceChildren(h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "#"), h("th", {}, "Việc"), h("th", {}, "Người làm"), h("th", {}, "Hạn"),
        h("th", {}, "Nhắc"), h("th", {}, "Trạng thái"), h("th", {}))),
      h("tbody", {}, data.tasks.map((t) => h("tr", { class: "clickable", onclick: (e) => { if (!e.target.closest("button")) taskDetail(t.id, load); } },
        h("td", { class: "muted nowrap" }, `#${t.id}`),
        h("td", { class: "subject" },
          h("div", { class: "title" }, t.priority === "high" ? h("span", { class: "badge danger" }, "Gấp") : null, " ", t.title),
          h("div", { class: "preview" }, [TASK_TYPE[t.type] || t.type, TASK_SOURCE[t.source] || t.source,
            t.conversation ? "nhóm " + t.conversation : null, t.assigner ? "giao bởi " + t.assigner : null].filter(Boolean).join(" · "))),
        h("td", {}, t.assignee || h("span", { class: "muted" }, "—"),
          t.needs_confirm ? h("div", {}, h("span", { class: "badge warn" }, "Cần xác nhận")) : null),
        h("td", { class: "nowrap" + (t.overdue ? " danger-text" : "") }, t.due_at ? t.due_label : h("span", { class: "muted" }, t.due_text || "—")),
        h("td", { class: "muted nowrap small" }, t.remind_count ? `${t.remind_count} lần` : "",
          t.next_remind_at && (t.status === "open" || t.status === "in_progress")
            ? h("div", {}, "Tiếp: " + fmtDateTime(t.next_remind_at)) : null),
        h("td", {}, taskStatusBadge(t)),
        h("td", { class: "actions" },
          t.status === "open" || t.status === "in_progress"
            ? h("button", { class: "btn sm", type: "button", onclick: () => setTaskStatus(t, "done", load) }, "Xong") : null,
          h("button", { class: "btn sm", type: "button", onclick: () => taskForm(t, load) }, "Sửa")))))));
  }

  await Promise.all([load(), taskSettings(settingsBox).catch(fail)]);
}

async function setTaskStatus(t, status, onDone) {
  try {
    await api("PUT", `/api/tasks/${t.id}`, { status, note: status === "done" ? "Đánh dấu xong trên trang quản trị" : null });
    toast(status === "done" ? `Đã đánh dấu xong #${t.id}` : `Đã cập nhật #${t.id}`);
    onDone && onDone();
  } catch (e) { fail(e); }
}

async function taskDetail(id, onChange) {
  let t;
  try { t = await api("GET", `/api/tasks/${id}`); } catch (e) { return fail(e); }
  const row = (k, v) => (v ? [h("dt", {}, k), h("dd", {}, v)] : []);
  const active = t.status === "open" || t.status === "in_progress";
  const reload = () => { onChange && onChange(); taskDetail(id, onChange); };
  openModal({
    title: `#${t.id} ${t.title}`,
    wide: true,
    body: [
      h("dl", { class: "meta" },
        row("Loại", TASK_TYPE_DESC[t.type] || t.type),
        row("Trạng thái", h("span", {}, taskStatusBadge(t), t.needs_confirm ? h("span", { class: "badge warn" }, " Cần xác nhận") : null,
          t.priority === "high" ? h("span", { class: "badge danger" }, " Gấp") : null)),
        row("Người làm", t.assignee ? `${t.assignee}${t.mentions.length ? "  (@ " + t.mentions.join(", ") + ")" : ""}` : null),
        row("Người giao", t.assigner),
        row("Hạn", t.due_at ? `${t.due_label} — ${fmtDateTime(t.due_at)}${t.due_text ? ` (“${t.due_text}”)` : ""}` : t.due_text),
        row("Nơi giao", t.conversation),
        row("Nơi nhắc", t.remind_conversation || (t.type === "giao_viec" && t.conversation ? t.conversation : "Chat riêng với CEO")),
        row("Nguồn", TASK_SOURCE[t.source] || t.source),
        row("Mốc nhắc còn lại", active && t.remind_plan.length ? t.remind_plan.map(fmtDateTime).join(", ") : null),
        row("Đã nhắc", t.remind_count ? `${t.remind_count} lần, gần nhất ${fmtDateTime(t.last_reminded_at)}` : null),
        row("Báo CEO quá hạn", t.escalated_at ? fmtDateTime(t.escalated_at) : null),
        row("Xong lúc", t.done_at ? `${fmtDateTime(t.done_at)}${t.done_note ? " — " + t.done_note : ""}` : null),
        row("Ghi nhận lúc", fmtDateTime(t.created_at))),
      t.detail ? h("h2", { class: "mt" }, "Chi tiết") : null,
      t.detail ? h("pre", { class: "body-text" }, t.detail) : null,
      t.source_zalo ? h("h2", { class: "mt" }, "Tin Zalo gốc") : null,
      t.source_zalo ? h("ul", { class: "people" }, h("li", {},
        h("div", { class: "who" }, h("div", {}, clip(t.source_zalo.text, 300)),
          h("div", {}, `${t.source_zalo.sender || "?"} · ${t.source_zalo.conversation} · ${fmtDateTime(t.source_zalo.sent_at)}`)),
        h("button", { class: "btn sm", type: "button", onclick: () => messageDetail(t.source_zalo.id) }, "Xem"))) : null,
      t.source_report ? h("h2", { class: "mt" }, "Email gốc") : null,
      t.source_report ? h("ul", { class: "people" }, h("li", {},
        h("div", { class: "who" }, h("div", {}, t.source_report.subject || "(không tiêu đề)"),
          h("div", {}, `${t.source_report.sender_name || t.source_report.sender_email} · ${fmtDateTime(t.source_report.sent_at)}`)),
        h("button", { class: "btn sm", type: "button", onclick: () => reportDetail(t.source_report.id) }, "Xem"))) : null,
      t.source_request ? h("h2", { class: "mt" }, "Lệnh trên Zalo") : null,
      t.source_request ? h("pre", { class: "body-text" },
        `${t.source_request.asker} (${t.source_request.conversation}, ${fmtDateTime(t.source_request.asked_at)}):\n${t.source_request.question}`) : null,
      h("h2", { class: "mt" }, "Lịch sử"),
      h("div", { class: "table-wrap" }, h("table", {},
        h("thead", {}, h("tr", {}, h("th", {}, "Lúc"), h("th", {}, "Việc"), h("th", {}, "Ai"), h("th", {}, "Chi tiết"))),
        h("tbody", {}, t.events.map((e) => h("tr", {},
          h("td", { class: "nowrap muted" }, fmtDateTime(e.at)), h("td", { class: "nowrap" }, TASK_EVENT[e.type] || e.type),
          h("td", { class: "muted" }, e.actor || ""), h("td", {}, e.detail || "")))))),
      t.messages.length ? h("h2", { class: "mt" }, `Tin đã gửi lên Zalo (${t.messages.length})`) : null,
      t.messages.length ? h("ul", { class: "people" }, t.messages.map((o) => h("li", {},
        h("div", { class: "who" }, h("div", {}, clip(o.text, 240)),
          h("div", {}, `${OUTBOX_KIND[o.kind] || o.kind} · ${o.conversation} · ${fmtDateTime(o.sent_at || o.send_after)}`)),
        outboxBadge(o)))) : null,
    ],
    footer: [
      h("button", { class: "btn danger left", type: "button", onclick: async () => {
        if (!(await confirmBox("Xoá việc", `Xoá hẳn việc #${t.id} “${t.title}” cùng lịch sử nhắc? Muốn giữ lịch sử thì chọn Huỷ việc.`))) return;
        try { await api("DELETE", `/api/tasks/${t.id}`); toast("Đã xoá việc"); closeModal(); onChange && onChange(); } catch (e) { fail(e); }
      } }, "Xoá"),
      active ? h("button", { class: "btn", type: "button", onclick: async () => { await setTaskStatus(t, "cancelled"); reload(); } }, "Huỷ việc") : null,
      !active ? h("button", { class: "btn", type: "button", onclick: async () => { await setTaskStatus(t, "open"); reload(); } }, "Mở lại") : null,
      h("button", { class: "btn", type: "button", onclick: () => taskForm(t, onChange) }, "Sửa"),
      active ? h("button", { class: "btn primary", type: "button", onclick: async () => { await setTaskStatus(t, "done"); reload(); } }, "Đánh dấu xong") : null,
    ],
  });
}

async function taskForm(t, onSaved) {
  const isEdit = !!(t && t.id);
  const v = t || { type: "giao_viec", priority: "normal" };
  let convs = [];
  try { convs = (await api("GET", "/api/zalo/conversations")).conversations.filter((c) => c.watch); } catch (e) { fail(e); }
  const convSelect = (name, value, onlyNotify, emptyLabel) => h("select", { name },
    h("option", { value: "" }, emptyLabel),
    convs.filter((c) => !onlyNotify || c.notify).map((c) => h("option", { value: c.name, selected: c.name === value }, c.name)));
  const form = h("form", { class: "form-grid", id: "task-form" },
    h("label", { class: "full" }, "Việc gì *", h("input", { name: "title", required: true, maxLength: 300, value: v.title || "",
      placeholder: "vd: Gửi báo giá đèn LED cho Hoà Phát" })),
    h("label", {}, "Loại", h("select", { name: "type" },
      Object.entries(TASK_TYPE).map(([k, l]) => h("option", { value: k, selected: k === v.type, title: TASK_TYPE_DESC[k] }, l)))),
    h("label", {}, "Ưu tiên", h("select", { name: "priority" },
      h("option", { value: "normal", selected: v.priority !== "high" }, "Bình thường"),
      h("option", { value: "high", selected: v.priority === "high" }, "Gấp"))),
    h("label", {}, "Người làm", h("input", { name: "assignee", value: v.assignee || "", placeholder: "vd: Dũng, Hướng" }),
      h("span", { class: "muted small" }, "Tên như trên Zalo; nhiều người cách dấu phẩy. Khớp cột Tên Zalo của nhân viên để @ đúng người.")),
    h("label", {}, "Người giao", h("input", { name: "assigner", value: v.assigner || "" })),
    h("label", {}, "Hạn / giờ hẹn", h("input", { name: "due_at", type: "datetime-local", value: toLocalInput(v.due_at) })),
    h("label", {}, "Hạn (nguyên văn)", h("input", { name: "due_text", value: v.due_text || "", placeholder: "vd: trước 5h chiều thứ 6" })),
    h("label", {}, "Nơi giao việc", convSelect("conversation", v.conversation, false, "(không có)")),
    h("label", {}, "Nhắc trong hội thoại", convSelect("remind_in", v.remind_conversation, true, "(tự chọn: nơi giao / chat CEO)")),
    isEdit ? h("label", {}, "Trạng thái", h("select", { name: "status" },
      Object.entries(TASK_STATUS).map(([k, [l]]) => h("option", { value: k, selected: k === v.status }, l)))) : null,
    h("label", { class: "check-label" + (isEdit ? "" : " full") }, h("input", { name: "needs_confirm", type: "checkbox", checked: !!v.needs_confirm }),
      "Cần xác nhận (chưa nhắc)"),
    h("label", { class: "full" }, "Chi tiết", h("textarea", { name: "detail", rows: 3, class: "short", value: v.detail || "" })),
    isEdit ? h("label", { class: "full" }, "Ghi chú cập nhật (lưu vào lịch sử)", h("input", { name: "note", placeholder: "vd: Dũng báo đã gửi lúc 16h" })) : null);
  const el = (n) => form.elements.namedItem(n);
  const save = h("button", { class: "btn primary", type: "submit", form: "task-form" }, isEdit ? "Lưu" : "Thêm");
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const payload = {
      title: el("title").value, type: el("type").value, priority: el("priority").value,
      assignee: el("assignee").value, assigner: el("assigner").value, due_at: fromLocalInput(el("due_at").value),
      due_text: el("due_text").value, conversation: el("conversation").value || null, remind_in: el("remind_in").value || null,
      needs_confirm: el("needs_confirm").checked, detail: el("detail").value,
    };
    if (isEdit) Object.assign(payload, { status: el("status").value, note: el("note").value || null });
    save.disabled = true;
    try {
      const res = isEdit ? await api("PUT", `/api/tasks/${t.id}`, payload) : await api("POST", "/api/tasks", payload);
      toast(isEdit ? `Đã lưu việc #${res.id}` : `Đã thêm việc #${res.id}`);
      closeModal();
      onSaved && onSaved();
    } catch (ex) { fail(ex); } finally { save.disabled = false; }
  });
  openModal({
    title: isEdit ? `Sửa việc #${t.id}` : "Thêm việc",
    wide: true,
    body: form,
    footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save],
  });
  setTimeout(() => el("title").focus(), 50);
}

async function taskSettings(box) {
  const [data, convData] = await Promise.all([api("GET", "/api/tasks/settings"), api("GET", "/api/zalo/conversations")]);
  const p = data.policy;
  const directs = convData.conversations.filter((c) => c.kind === "direct" && c.watch);
  const num = (name, label, hint) => h("label", {}, label, h("input", { name, type: "number", min: 0, value: p[name] }),
    hint ? h("span", { class: "muted small" }, hint) : null);
  const time = (name, label, hint) => h("label", {}, label, h("input", { name, type: "time", value: p[name] || "" }),
    hint ? h("span", { class: "muted small" }, hint) : null);
  const form = h("form", { class: "form-grid", id: "task-settings" },
    h("label", { class: "check-label full" }, h("input", { name: "enabled", type: "checkbox", checked: p.enabled }),
      "Bật tự động nhắc việc (tắt: vẫn ghi nhận việc, vẫn nhắn hộ theo lệnh CEO)"),
    h("label", {}, "Nhắc trước hạn (phút)", h("input", { name: "before_minutes", value: (p.before_minutes || []).join(", ") }),
      h("span", { class: "muted small" }, "Nhiều mốc cách dấu phẩy, vd 1440, 120 = trước 1 ngày và trước 2 tiếng")),
    time("morning_time", "Giờ nhắc sáng ngày đến hạn"),
    h("label", { class: "check-label" }, h("input", { name: "morning_of_due", type: "checkbox", checked: p.morning_of_due }),
      "Nhắc buổi sáng ngày đến hạn"),
    num("max_reminders", "Tối đa số lần nhắc mỗi việc"),
    num("nhac_hen_before_minutes", "Nhắc hẹn trước giờ hẹn (phút)"),
    num("overdue_after_minutes", "Báo CEO khi quá hạn (phút)", "Quá hạn bao lâu mà chưa ai báo xong"),
    time("quiet_start", "Không làm phiền từ"),
    time("quiet_end", "đến"),
    h("fieldset", { class: "full options" }, h("legend", {}, "Ngày không nhắc tự động"),
      h("div", { class: "seg-group" }, WEEKDAY_OPTS.map(([d, l]) => h("label", { class: "check-label" },
        h("input", { type: "checkbox", name: "qd", value: d, checked: (p.quiet_weekdays || []).includes(d) }), l)))),
    time("daily_digest_time", "Điểm việc buổi sáng gửi CEO", "Để trống = tắt"),
    time("evening_digest_time", "Tổng kết cuối ngày gửi CEO", "Để trống = tắt"),
    num("max_per_conversation_per_hour", "Tối đa tin chủ động / hội thoại / giờ", "Chống Zalo hạn chế tài khoản"),
    num("expire_minutes", "Bỏ tin nhắc chưa gửi được sau (phút)", "Vd máy chạy extension bị tắt"),
    num("scan_interval_minutes", "Quét việc trong tin mới, tối đa 1 lần / (phút)",
      "Có tin Zalo / email mới thì gọi routine ghi nhận việc được giao. 0 = tắt"),
    h("label", {}, "Ai gửi tin trong hàng đợi", h("select", { name: "outbox_sender" },
      h("option", { value: "extension", selected: p.outbox_sender === "extension" }, "Chrome extension"),
      h("option", { value: "claude", selected: p.outbox_sender === "claude" }, "Claude in Chrome (routine Trợ lý sự kiện tự gõ trên Zalo Web — @ đúng người)"))),
    h("label", {}, "Hội thoại nhận nhắc của CEO", h("select", { name: "ceo_conversation" },
      h("option", { value: "" }, `(tự động${data.ceo_conversation ? ": " + data.ceo_conversation : ""})`),
      directs.map((c) => h("option", { value: c.name, selected: c.name === p.ceo_conversation }, c.name)))),
    h("label", { class: "full" }, "Người được ra lệnh nhắn hộ / giao việc cho trợ lý (ngoài CEO)",
      h("textarea", { name: "commanders", rows: 2, class: "short", value: (p.commanders || []).join("\n"), placeholder: "Mỗi dòng một tên hiển thị trên Zalo" }),
      h("span", { class: "muted small" }, `Hiện tại: ${data.commanders.join(", ") || "chưa có — khai báo hội thoại nhắn riêng với CEO (bật trả lời) ở tab Nhóm Zalo"}`)),
    h("div", { class: "full muted small" },
      `Bộ hẹn giờ: ${data.scheduler ? "đang chạy" : "đang tắt (TASK_SCHEDULER=0)"} · Gọi routine (việc của trợ lý, quét việc): `
      + (data.routine_webhook ? "đã cấu hình" : "CHƯA cấu hình ROUTINE_WEBHOOK_URL — không có lượt định kỳ thì việc của trợ lý và quét việc sẽ không chạy")),
    h("div", { class: "full" },
      h("div", { class: "page-head" }, h("strong", {}, "Hướng dẫn dán vào ô Instructions của routine Claude"),
        h("button", { class: "btn sm", type: "button", onclick: async () => {
          try { await navigator.clipboard.writeText(data.routine_instructions); toast("Đã sao chép"); } catch (e) { fail(e); }
        } }, "Sao chép")),
      h("pre", { class: "body-text small" }, data.routine_instructions)),
    h("label", { class: "full" }, "Quy tắc nhận diện việc & nhắn hộ (trợ lý đọc mỗi lượt)",
      h("textarea", { name: "rules", rows: 16, class: "mono", value: data.rules })));
  const el = (n) => form.elements.namedItem(n);
  const save = h("button", { class: "btn primary", type: "submit", form: "task-settings" }, "Lưu cài đặt");
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const policy = {
      enabled: el("enabled").checked, morning_of_due: el("morning_of_due").checked,
      before_minutes: el("before_minutes").value, morning_time: el("morning_time").value,
      quiet_start: el("quiet_start").value, quiet_end: el("quiet_end").value,
      quiet_weekdays: [...form.querySelectorAll('input[name="qd"]:checked')].map((x) => Number(x.value)),
      daily_digest_time: el("daily_digest_time").value, evening_digest_time: el("evening_digest_time").value,
      outbox_sender: el("outbox_sender").value, ceo_conversation: el("ceo_conversation").value,
      commanders: el("commanders").value,
    };
    for (const k of ["max_reminders", "nhac_hen_before_minutes", "overdue_after_minutes", "max_per_conversation_per_hour", "expire_minutes",
      "scan_interval_minutes"]) {
      policy[k] = Number(el(k).value);
    }
    save.disabled = true;
    try {
      await api("PUT", "/api/tasks/settings", { policy, rules: el("rules").value });
      toast("Đã lưu cài đặt nhắc việc");
      taskSettings(box).catch(fail);
    } catch (e) { fail(e); } finally { save.disabled = false; }
  });
  box.replaceChildren(
    h("div", { class: "page-head" }, h("h2", {}, "Cài đặt nhắc việc"),
      h("div", { class: "actions" },
        h("button", { class: "btn", type: "button", onclick: () => { el("rules").value = data.default_rules; toast("Đã điền quy tắc mặc định — bấm Lưu để áp dụng"); } }, "Quy tắc mặc định"),
        save)),
    form);
}

async function viewOutbox(root) {
  const f = outboxFilter;
  const tableBox = h("div", { class: "table-wrap" });
  const pager = h("div", { class: "pager" });
  const seg = h("div", { class: "seg-group", role: "group", "aria-label": "Lọc theo trạng thái" });
  const SEGS = [["pending", "Chờ gửi"], ["sent", "Đã gửi"], ["failed", "Lỗi"], ["expired", "Quá hạn gửi"], ["cancelled", "Đã huỷ"], ["", "Tất cả"]];
  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Hàng đợi gửi lên Zalo")),
    h("p", { class: "muted" }, "Mọi tin trợ lý gửi lên Zalo: trả lời, nhắn hộ theo lệnh CEO, nhắc việc, báo quá hạn, điểm việc. "
      + "Chrome extension lấy tin bằng POST /api/outbox/claim và báo kết quả bằng POST /api/outbox/{id}/result. Lỗi thì tự thử lại tối đa 3 lần."),
    h("div", { class: "panel" }, h("div", { class: "toolbar" }, seg), tableBox, pager));

  async function load() {
    seg.replaceChildren(...SEGS.map(([v, l]) => h("button", { type: "button", class: "btn sm" + (f.status === v ? " primary" : ""),
      onclick: () => { f.status = v; f.offset = 0; load(); } }, l)));
    tableBox.replaceChildren(h("div", { class: "empty" }, "Đang tải…"));
    let data;
    try { data = await api("GET", "/api/outbox" + qs({ status: f.status, limit: f.limit, offset: f.offset })); } catch (e) { fail(e); return; }
    pagerFor(pager, f, data.total, load);
    if (!data.items.length) { tableBox.replaceChildren(h("div", { class: "empty" }, "Không có tin nào.")); return; }
    tableBox.replaceChildren(h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "#"), h("th", {}, "Hội thoại"), h("th", {}, "Loại"), h("th", {}, "Nội dung"),
        h("th", {}, "Yêu cầu bởi"), h("th", {}, "Thời gian"), h("th", {}, "Trạng thái"), h("th", {}))),
      h("tbody", {}, data.items.map((o) => h("tr", { class: "clickable", onclick: (e) => { if (!e.target.closest("button")) outboxDetail(o); } },
        h("td", { class: "muted nowrap" }, `#${o.id}`),
        h("td", {}, o.conversation),
        h("td", { class: "nowrap" }, OUTBOX_KIND[o.kind] || o.kind),
        h("td", { class: "subject" }, h("div", { class: "preview" }, clip(o.text, 160)),
          o.mentions.length ? h("div", { class: "small muted" }, "@ " + o.mentions.join(", ")) : null),
        h("td", { class: "small" }, o.requested_by || ""),
        h("td", { class: "nowrap small muted" }, o.sent_at ? "Gửi " + fmtDateTime(o.sent_at) : "Hẹn " + fmtDateTime(o.send_after)),
        h("td", {}, outboxBadge(o), o.error ? h("div", { class: "small muted" }, clip(o.error, 80)) : null),
        h("td", { class: "actions" },
          o.status === "queued" || o.status === "sending" ? h("button", { class: "btn sm", type: "button", onclick: async () => {
            try { await api("POST", `/api/outbox/${o.id}/cancel`, {}); toast("Đã huỷ tin"); load(); } catch (e) { fail(e); }
          } }, "Huỷ") : null,
          ["failed", "expired", "cancelled"].includes(o.status) ? h("button", { class: "btn sm", type: "button", onclick: async () => {
            try { await api("POST", `/api/outbox/${o.id}/retry`, {}); toast("Đã đưa lại vào hàng đợi"); load(); } catch (e) { fail(e); }
          } }, "Gửi lại") : null))))));
  }

  function outboxDetail(o) {
    const row = (k, v) => (v ? [h("dt", {}, k), h("dd", {}, v)] : []);
    openModal({
      title: `Tin #${o.id} — ${OUTBOX_KIND[o.kind] || o.kind}`,
      body: [
        h("dl", { class: "meta" },
          row("Hội thoại", o.conversation), row("Trạng thái", outboxBadge(o)), row("Yêu cầu bởi", o.requested_by),
          row("@", o.mentions.join(", ")), row("Hẹn gửi", fmtDateTime(o.send_after)), row("Đã gửi", fmtDateTime(o.sent_at)),
          row("Số lần thử", String(o.attempts)), row("Lỗi", o.error), row("Việc liên quan", o.task_ids.map((x) => "#" + x).join(", "))),
        h("pre", { class: "body-text" }, o.text)],
      footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Đóng")],
    });
  }
  await load();
}

/* ------------------------------------------------------------------ */
/* LỊCH TỰ ĐỘNG (báo cáo định kỳ gửi CEO)                              */
/* ------------------------------------------------------------------ */
const RUN_STATUS = {
  pending: ["Chờ gọi routine", "primary"], fired: ["Đang chạy", "warn"], done: ["Đã gửi", "ok"],
  skipped: ["Bỏ qua", ""], failed: ["Lỗi", "danger"], expired: ["Không có kết quả", "danger"],
};
const runFilter = { schedule_id: "", status: "", offset: 0, limit: 30 };

function runBadge(r) {
  const [l, c] = RUN_STATUS[r.status] || [r.status, ""];
  return h("span", { class: "badge " + c, title: r.error || r.note || null }, l);
}
function weekdaysLabel(days) {
  const s = [...days].sort((a, b) => a - b).join(",");
  if (s === "1,2,3,4,5") return "T2–T6";
  if (s === "1,2,3,4,5,6") return "T2–T7";
  if (s === "1,2,3,4,5,6,7") return "Hằng ngày";
  return days.map((d) => (WEEKDAY_OPTS.find(([v]) => v === d) || [d, d])[1]).join(", ");
}

async function viewSchedules(root) {
  const statsBox = h("div", { class: "grid cards" });
  const warnBox = h("div");
  const tableBox = h("div", { class: "table-wrap" });
  const runsBox = h("div", { class: "table-wrap" });
  const runsPager = h("div", { class: "pager" });
  const runsToolbar = h("div", { class: "toolbar" });
  let data = null;

  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Lịch tự động"),
      h("div", { class: "actions" }, h("button", { class: "btn primary", type: "button", onclick: () => scheduleForm(null, data, load) }, "+ Thêm lịch"))),
    h("p", { class: "muted" }, "Báo cáo định kỳ trợ lý gửi CEO trên Zalo. Tới giờ, máy chủ (hoặc Chrome extension trên máy CEO) gọi routine Claude qua API (",
      h("code", {}, "[SỰ KIỆN: lich_dinh_ky]"), "); routine tra cứu email + Zalo + việc, soạn báo cáo và gửi qua hàng đợi. "
      + "CEO cũng có thể nhắn trợ lý: “lịch nào đang chạy”, “mỗi sáng 7h45 gửi anh điểm tin”, “tắt cảnh báo”."),
    warnBox, statsBox,
    h("div", { class: "panel" }, tableBox),
    h("div", { class: "spacer" }),
    h("div", { class: "panel" },
      h("div", { class: "panel-pad" }, h("div", { class: "page-head" }, h("h2", {}, "Các lượt chạy"),
        h("div", { class: "actions" }, h("button", { class: "btn sm", type: "button", onclick: () => loadRuns() }, "Tải lại")))),
      runsToolbar, runsBox, runsPager));

  async function load() {
    tableBox.replaceChildren(h("div", { class: "empty" }, "Đang tải…"));
    try { data = await api("GET", "/api/schedules"); } catch (e) { fail(e); return; }
    const s = data.stats;
    const warns = [];
    const wk = data.worker || {};
    if (wk.mode === "none") warns.push("Chưa có ai gọi routine cho lịch: bật “Lịch tự động” trong Chrome extension Zalo → Claude (Maria) (dán Fire URL + token routine), hoặc đặt ROUTINE_WEBHOOK_URL / ROUTINE_WEBHOOK_TOKEN trên máy chủ."
      + (wk.extension_last_seen ? ` Extension lấy lượt lần cuối: ${fmtDateTime(wk.extension_last_seen)}.` : ""));
    if (!data.scheduler) warns.push("Bộ hẹn giờ đang tắt (TASK_SCHEDULER=0) — lịch không tự chạy.");
    if (!data.ceo_conversation) warns.push("Chưa có hội thoại nhắn riêng với CEO (bật trả lời + nhắn chủ động) ở tab Nhóm Zalo — lịch gửi CEO chưa có nơi nhận.");
    warnBox.replaceChildren(...warns.map((w) => h("div", { class: "notice" }, w)));
    statsBox.replaceChildren(
      statCard("Lịch đang bật", `${s.enabled}/${s.total}`, s.enabled ? "ok" : "muted", data.ceo_conversation ? "Gửi CEO: " + data.ceo_conversation : "Chưa có chat CEO"),
      statCard("Lượt chạy 7 ngày", s.runs_7d, "primary", null, () => { runFilter.status = ""; runFilter.offset = 0; loadRuns(); }),
      statCard("Lỗi / không kết quả 7 ngày", s.failed_7d, s.failed_7d ? "danger" : "ok", null, () => { runFilter.status = "failed"; runFilter.offset = 0; loadRuns(); }),
      statCard("Đang chạy", s.open, s.open ? "warn" : "muted", "Đã gọi routine, chưa báo xong", () => { runFilter.status = "open"; runFilter.offset = 0; loadRuns(); }),
      statCard("Gọi routine", wk.mode === "server" ? "Máy chủ" : wk.mode === "extension" ? "Extension" : "Chưa có",
        wk.mode === "none" ? "danger" : "ok",
        wk.mode === "server" ? "ROUTINE_WEBHOOK_URL" : wk.extension_last_seen ? "Extension: " + fmtDateTime(wk.extension_last_seen) : "Extension chưa kết nối"));
    if (!data.schedules.length) {
      tableBox.replaceChildren(h("div", { class: "empty" }, "Chưa có lịch nào — bấm “+ Thêm lịch”."));
      return;
    }
    tableBox.replaceChildren(h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "Bật"), h("th", {}, "Lịch"), h("th", {}, "Giờ"), h("th", {}, "Ngày"),
        h("th", {}, "Gửi vào"), h("th", {}, "Lần tới"), h("th", {}, "Gần nhất"), h("th", {}))),
      h("tbody", {}, data.schedules.map((x) => h("tr", {},
        h("td", {}, h("input", { type: "checkbox", checked: x.enabled, title: x.enabled ? "Tắt lịch" : "Bật lịch", onchange: async (e) => {
          try {
            await api("PUT", `/api/schedules/${x.id}`, { enabled: e.target.checked });
            toast(e.target.checked ? `Đã bật “${x.name}”` : `Đã tắt “${x.name}”`);
            load();
          } catch (ex) { e.target.checked = !e.target.checked; fail(ex); }
        } })),
        h("td", { class: "subject" }, h("div", { class: "title" }, `#${x.id} ${x.name}`),
          h("div", { class: "preview" }, [x.preset_name, x.skip_if_empty ? "không có gì mới thì không gửi" : null,
            x.instructions ? "có yêu cầu riêng" : null].filter(Boolean).join(" · "))),
        h("td", { class: "nowrap" }, x.times.join(", ")),
        h("td", { class: "nowrap" }, weekdaysLabel(x.weekdays)),
        h("td", {}, x.target || h("span", { class: "danger-text" }, "chưa có"), x.target_is_ceo ? h("div", { class: "small muted" }, "chat CEO") : null),
        h("td", { class: "nowrap small" }, x.next_run ? fmtDateTime(x.next_run) : h("span", { class: "muted" }, "—")),
        h("td", { class: "small" }, x.last_run ? [runBadge(x.last_run), h("div", { class: "muted nowrap" }, fmtDateTime(x.last_run.slot))] : h("span", { class: "muted" }, "chưa chạy")),
        h("td", { class: "actions nowrap" },
          h("button", { class: "btn sm", type: "button", title: "Chạy ngay một lượt (gửi thật cho CEO)", onclick: async (e) => {
            e.target.disabled = true;
            try {
              const r = await api("POST", `/api/schedules/${x.id}/run`, {});
              toast(r.warning || `Đã gọi routine (lượt #${r.id}) — kết quả về Zalo sau ít phút`, !!r.warning);
              load(); loadRuns();
            } catch (ex) { fail(ex); } finally { e.target.disabled = false; }
          } }, "Chạy ngay"),
          h("button", { class: "btn sm", type: "button", onclick: () => scheduleForm(x, data, load) }, "Sửa")))))));
    runsToolbar.replaceChildren(
      h("label", { class: "field" }, "Lịch", h("select", { onchange: (e) => { runFilter.schedule_id = e.target.value; runFilter.offset = 0; loadRuns(); } },
        h("option", { value: "" }, "Tất cả"),
        data.schedules.map((x) => h("option", { value: x.id, selected: String(x.id) === String(runFilter.schedule_id) }, `#${x.id} ${x.name}`)))),
      h("label", { class: "field" }, "Trạng thái", h("select", { onchange: (e) => { runFilter.status = e.target.value; runFilter.offset = 0; loadRuns(); } },
        h("option", { value: "" }, "Tất cả"),
        h("option", { value: "open", selected: runFilter.status === "open" }, "Đang chạy / chờ"),
        Object.entries(RUN_STATUS).filter(([k]) => !["pending", "fired"].includes(k))
          .map(([k, [l]]) => h("option", { value: k, selected: runFilter.status === k }, l)))));
  }

  async function loadRuns() {
    runsBox.replaceChildren(h("div", { class: "empty" }, "Đang tải…"));
    let res;
    try { res = await api("GET", "/api/schedules/runs" + qs(runFilter)); } catch (e) { fail(e); return; }
    pagerFor(runsPager, runFilter, res.total, loadRuns);
    if (!res.runs.length) { runsBox.replaceChildren(h("div", { class: "empty" }, "Chưa có lượt chạy nào.")); return; }
    runsBox.replaceChildren(h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "#"), h("th", {}, "Giờ chạy"), h("th", {}, "Lịch"), h("th", {}, "Kiểu"),
        h("th", {}, "Trạng thái"), h("th", {}, "Tin đã gửi"), h("th", {}, "Ghi chú"))),
      h("tbody", {}, res.runs.map((r) => h("tr", { class: "clickable", onclick: () => runDetail(r.id, () => { load(); loadRuns(); }) },
        h("td", { class: "muted nowrap" }, `#${r.id}`),
        h("td", { class: "nowrap" }, fmtDateTime(r.slot)),
        h("td", {}, r.schedule_name),
        h("td", { class: "small muted" }, r.source === "manual" ? "Chạy tay" : "Theo lịch"),
        h("td", {}, runBadge(r), r.attempts > 1 ? h("div", { class: "small muted" }, `gọi ${r.attempts} lần`) : null),
        h("td", { class: "small" }, r.outbox_ids.length ? String(r.outbox_ids.length) : "—"),
        h("td", { class: "small" }, clip(r.error || r.note || "", 120)))))));
  }

  await load();
  await loadRuns();
}

async function runDetail(id, onChange) {
  let r;
  try { r = await api("GET", `/api/schedules/runs/${id}`); } catch (e) { return fail(e); }
  const row = (k, v) => (v ? [h("dt", {}, k), h("dd", {}, v)] : []);
  const open = r.status === "pending" || r.status === "fired";
  openModal({
    title: `Lượt #${r.id} — ${r.schedule_name}`,
    wide: true,
    body: [
      h("dl", { class: "meta" },
        row("Trạng thái", runBadge(r)), row("Giờ chạy", fmtDateTime(r.slot)),
        row("Kiểu", r.source === "manual" ? "Chạy tay" : "Theo lịch"),
        row("Dữ liệu từ", r.since ? fmtDateTime(r.since) : null),
        row("Gọi routine", r.fired_at ? `${fmtDateTime(r.fired_at)} (${r.attempts} lần${r.fired_by ? ", qua " + (r.fired_by === "server" ? "máy chủ" : r.fired_by) : ""})` : null),
        row("Phiên Claude", r.session_url ? h("a", { href: r.session_url, target: "_blank", rel: "noopener" }, "Mở phiên") : null),
        row("Kết thúc", r.finished_at ? fmtDateTime(r.finished_at) : null),
        row("Ghi chú", r.note), row("Lỗi", r.error)),
      h("h2", { class: "mt" }, `Tin đã gửi (${r.messages.length})`),
      r.messages.length ? r.messages.map((o) => [
        h("div", { class: "small muted" }, `${o.conversation} · `, outboxBadge(o), ` · ${fmtDateTime(o.sent_at || o.send_after)}`),
        h("pre", { class: "body-text" }, o.text)]) : h("p", { class: "muted" }, "Chưa có tin nào."),
    ],
    footer: [
      open ? h("button", { class: "btn danger left", type: "button", onclick: async () => {
        try { await api("POST", `/api/schedules/runs/${r.id}/close`, {}); toast("Đã đóng lượt"); closeModal(); onChange && onChange(); } catch (e) { fail(e); }
      } }, "Đóng lượt (đánh dấu lỗi)") : null,
      h("button", { class: "btn", type: "button", onclick: closeModal }, "Đóng"),
    ],
  });
}

async function scheduleForm(x, data, onSaved) {
  const isEdit = !!(x && x.id);
  const presets = (data && data.presets) || [];
  const pmap = Object.fromEntries(presets.map((p) => [p.code, p]));
  const first = pmap.diem_tin_sang || presets[0] || { code: "custom", times: ["08:00"], weekdays: [1, 2, 3, 4, 5], skip_if_empty: false, name: "" };
  const v = x || { preset: first.code, name: first.name, times: first.times, weekdays: first.weekdays, skip_if_empty: first.skip_if_empty, enabled: true };
  let convs = [];
  try { convs = (await api("GET", "/api/zalo/conversations")).conversations.filter((c) => c.watch && c.notify); } catch (e) { fail(e); }
  const desc = h("p", { class: "muted small full" }, (pmap[v.preset] || {}).desc || "");
  const form = h("form", { class: "form-grid", id: "schedule-form" },
    h("label", {}, "Loại lịch", h("select", { name: "preset", onchange: (e) => {
      const p = pmap[e.target.value];
      if (!p) return;
      desc.textContent = p.desc;
      if (!isEdit) {
        el("name").value = p.name;
        el("times").value = p.times.join(", ");
        el("skip_if_empty").checked = p.skip_if_empty;
        for (const cb of form.querySelectorAll('input[name="wd"]')) cb.checked = p.weekdays.includes(Number(cb.value));
      }
    } }, presets.map((p) => h("option", { value: p.code, selected: p.code === v.preset }, p.name)))),
    h("label", {}, "Tên lịch", h("input", { name: "name", maxLength: 120, value: v.name || "" })),
    desc,
    h("label", {}, "Giờ chạy", h("input", { name: "times", required: true, value: (v.times || []).join(", "), placeholder: "vd 07:45 hoặc 10:00, 14:00" }),
      h("span", { class: "muted small" }, "Nhiều giờ cách dấu phẩy, dạng HH:MM")),
    h("label", {}, "Gửi vào", h("select", { name: "conversation" },
      h("option", { value: "" }, `Chat riêng với CEO${data && data.ceo_conversation ? " (" + data.ceo_conversation + ")" : ""}`),
      convs.filter((c) => !(data && c.name === data.ceo_conversation)).map((c) => h("option", { value: c.name, selected: !x?.target_is_ceo && c.name === x?.target }, c.name)))),
    h("fieldset", { class: "full options" }, h("legend", {}, "Ngày chạy"),
      h("div", { class: "seg-group" }, WEEKDAY_OPTS.map(([d, l]) => h("label", { class: "check-label" },
        h("input", { type: "checkbox", name: "wd", value: d, checked: (v.weekdays || []).includes(d) }), l)))),
    h("label", { class: "check-label" }, h("input", { name: "skip_if_empty", type: "checkbox", checked: !!v.skip_if_empty }),
      "Không có gì mới thì không gửi"),
    h("label", { class: "check-label" }, h("input", { name: "enabled", type: "checkbox", checked: v.enabled !== false }), "Bật lịch"),
    h("label", { class: "full" }, "Yêu cầu thêm cho trợ lý (bắt buộc với lịch Tuỳ chỉnh)",
      h("textarea", { name: "instructions", rows: 4, class: "short", maxLength: 4000, value: v.instructions || "",
        placeholder: "vd: Tổng hợp doanh số và vướng mắc của các NPP miền Bắc từ email + nhóm Zalo kinh doanh trong ngày" })));
  const el = (n) => form.elements.namedItem(n);
  const save = h("button", { class: "btn primary", type: "submit", form: "schedule-form" }, isEdit ? "Lưu" : "Thêm");
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const payload = {
      preset: el("preset").value, name: el("name").value, times: el("times").value,
      weekdays: [...form.querySelectorAll('input[name="wd"]:checked')].map((c) => Number(c.value)),
      conversation: el("conversation").value, skip_if_empty: el("skip_if_empty").checked,
      enabled: el("enabled").checked, instructions: el("instructions").value,
    };
    if (!payload.weekdays.length) { toast("Chọn ít nhất một ngày chạy", true); return; }
    save.disabled = true;
    try {
      const res = isEdit ? await api("PUT", `/api/schedules/${x.id}`, payload) : await api("POST", "/api/schedules", payload);
      toast(res.warning || (isEdit ? `Đã lưu lịch #${res.id}` : `Đã thêm lịch #${res.id}`), !!res.warning);
      closeModal();
      onSaved && onSaved();
    } catch (e) { fail(e); } finally { save.disabled = false; }
  });
  openModal({
    title: isEdit ? `Sửa lịch #${x.id}` : "Thêm lịch tự động",
    wide: true,
    body: form,
    footer: [
      isEdit ? h("button", { class: "btn danger left", type: "button", onclick: async () => {
        if (!(await confirmBox("Xoá lịch", `Xoá lịch #${x.id} “${x.name}” cùng lịch sử các lượt chạy? Muốn giữ lịch sử thì chỉ cần tắt lịch.`))) return;
        try { await api("DELETE", `/api/schedules/${x.id}`); toast("Đã xoá lịch"); onSaved && onSaved(); } catch (e) { fail(e); }
      } }, "Xoá") : null,
      h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save],
  });
}

/* ------------------------------------------------------------------ */
/* TÀI KHOẢN (chỉ admin)                                               */
/* ------------------------------------------------------------------ */
async function viewUsers(root) {
  const tableBox = h("div", { class: "table-wrap" });
  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Tài khoản"),
      h("div", { class: "actions" }, h("button", { class: "btn primary", type: "button", onclick: () => userForm(null, load) }, "+ Thêm tài khoản"))),
    h("p", { class: "muted" }, "Người dùng đăng nhập cùng trang với quản trị viên và dùng được mọi chức năng, trừ trang Tài khoản này."),
    h("div", { class: "panel" }, tableBox));

  async function load() {
    let list;
    try { list = await api("GET", "/api/users"); } catch (e) { return fail(e); }
    tableBox.replaceChildren(h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "Họ tên"), h("th", {}, "Tên đăng nhập"), h("th", {}, "Vai trò"),
        h("th", {}, "Đăng nhập gần nhất"), h("th", {}, "Trạng thái"), h("th", {}))),
      h("tbody", {}, list.map((u) => {
        const admin = u.role === "admin";
        return h("tr", {},
          h("td", {}, h("strong", {}, u.name)),
          h("td", { class: "mono" }, u.username),
          h("td", {}, h("span", { class: "badge " + (admin ? "primary" : "") }, admin ? "Quản trị viên" : "Người dùng")),
          h("td", { class: "nowrap muted" }, u.last_login_at ? fmtDateTime(u.last_login_at) : "Chưa đăng nhập"),
          h("td", {}, h("label", { class: "check-label" },
            !admin && h("input", { type: "checkbox", checked: !!u.active, onchange: async (ev) => {
              try {
                await api("PUT", `/api/users/${u.id}`, { active: ev.target.checked });
                toast(ev.target.checked ? `Đã mở khoá ${u.username}` : `Đã khoá ${u.username}`);
                load();
              } catch (ex) { ev.target.checked = !ev.target.checked; fail(ex); }
            } }),
            h("span", { class: "badge " + (u.active ? "ok" : "danger") }, u.active ? "Hoạt động" : "Đã khoá"))),
          h("td", { class: "actions" },
            !admin && h("button", { class: "btn sm", type: "button", onclick: () => userForm(u, load) }, "Sửa"),
            !admin && h("button", { class: "btn danger sm", type: "button", onclick: async () => {
              if (!(await confirmBox("Xoá tài khoản", `Xoá tài khoản ${u.username} (${u.name})? Người này sẽ bị đăng xuất ngay. Dữ liệu email, Zalo không bị ảnh hưởng.`))) return;
              try { await api("DELETE", `/api/users/${u.id}`); toast("Đã xoá tài khoản"); load(); } catch (ex) { fail(ex); }
            } }, "Xoá")));
      }))));
  }
  await load();
}

function userForm(u, onSaved) {
  const isEdit = !!u;
  const v = u || {};
  const pw = h("input", { type: "password", name: "password", autocomplete: "new-password", minLength: 8, maxLength: 128, required: !isEdit });
  const err = h("p", { class: "error full", role: "alert", hidden: true });
  const form = h("form", { class: "form-grid", id: "user-form" },
    h("label", { class: "full" }, "Họ tên *", h("input", { name: "name", required: true, maxLength: 100, autocomplete: "off", value: v.name || "" })),
    h("label", { class: "full" }, "Tên đăng nhập *",
      h("input", { name: "username", required: true, minLength: 3, maxLength: 64, autocomplete: "off", autocapitalize: "none", spellcheck: false,
        value: v.username || "", disabled: isEdit, placeholder: "vd: an.nguyen" }),
      h("span", { class: "muted small" }, isEdit ? "Không đổi được tên đăng nhập." : "Chữ không dấu, số và . _ - @ ; không phân biệt hoa thường.")),
    h("label", { class: "full" }, isEdit ? "Đặt lại mật khẩu (để trống = giữ nguyên)" : "Mật khẩu ban đầu * (ít nhất 8 ký tự)", pw,
      isEdit ? h("span", { class: "muted small" }, "Ít nhất 8 ký tự. Đặt lại xong, người này bị đăng xuất khỏi mọi máy.") : null),
    h("label", { class: "check-label full" }, h("input", { type: "checkbox", onchange: (e) => { pw.type = e.target.checked ? "text" : "password"; } }), "Hiện mật khẩu"),
    err);
  const save = h("button", { class: "btn primary", type: "submit", form: "user-form" }, isEdit ? "Lưu" : "Tạo tài khoản");
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    err.hidden = true;
    const el = (n) => form.elements.namedItem(n);
    const payload = { name: el("name").value };
    if (pw.value) payload.password = pw.value;
    if (!isEdit) payload.username = el("username").value;
    save.disabled = true;
    try {
      if (isEdit) await api("PUT", `/api/users/${u.id}`, payload);
      else await api("POST", "/api/users", payload);
      toast(isEdit ? "Đã lưu tài khoản" : "Đã tạo tài khoản");
      closeModal();
      onSaved && onSaved();
    } catch (ex) { err.textContent = ex.message; err.hidden = false; } finally { save.disabled = false; }
  });
  openModal({
    title: isEdit ? "Sửa tài khoản" : "Thêm tài khoản",
    body: form,
    footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save],
  });
  setTimeout(() => form.elements.namedItem("name").focus(), 50);
}

/* ------------------------------------------------------------------ */
/* HƯỚNG DẪN SỬ DỤNG                                                   */
/* ------------------------------------------------------------------ */
async function viewGuide(root) {
  const editing = isAdmin() && !!state.guideEdit;
  const data = await api("GET", editing ? "/api/guide/edit" : "/api/guide");

  // Đánh số chương / mục theo những gì vai trò này thấy
  const num = {};
  data.chapters.forEach((ch, i) => {
    num[ch.id] = String(i + 1);
    (ch.sections || []).forEach((s, j) => { num[s.id] = `${i + 1}.${j + 1}`; });
  });
  const goTo = (id) => (e) => {
    e.preventDefault();
    document.getElementById("g-" + id).scrollIntoView({ behavior: "smooth", block: "start" });
  };
  /** **đậm**, [[mục]], [chữ](#/trang) -> phần tử DOM */
  const inline = (text) => text.split(/(\*\*[^*]+\*\*|\[\[[\w-]+\]\]|\[[^\]]+\]\((?:#\/\w+|https?:\/\/[^\s()]+)\))/).map((t) => {
    let m;
    if ((m = t.match(/^\*\*(.+)\*\*$/))) return h("strong", {}, m[1]);
    if ((m = t.match(/^\[\[([\w-]+)\]\]$/))) return num[m[1]] ? h("a", { href: "#/guide", onclick: goTo(m[1]) }, `mục ${num[m[1]]}`) : "(mục đã ẩn)";
    if ((m = t.match(/^\[([^\]]+)\]\((#\/\w+)\)$/))) return h("a", { href: m[2] }, m[1]);
    if ((m = t.match(/^\[([^\]]+)\]\((https?:.+)\)$/))) return h("a", { href: m[2], target: "_blank", rel: "noopener noreferrer" }, m[1]);
    return t;
  });

  const infoBox = h("div", {});
  function renderInfo(info) {
    infoBox.replaceChildren(
      h("div", { class: "table-wrap" }, h("table", {}, h("tbody", {},
        h("tr", {}, h("td", {}, "Địa chỉ trang"), h("td", {}, location.origin)),
        h("tr", {}, h("td", {}, "Tài khoản của bạn"), h("td", {}, state.me.username || state.me.name)),
        info.map((x) => h("tr", {}, h("td", {}, x.label), h("td", {}, x.value || h("span", { class: "muted" }, "(chưa điền)"))))))),
      isAdmin() ? h("button", { class: "btn sm", type: "button", onclick: () => editInfo(info) }, "Sửa thông tin") : "");
  }
  function editInfo(info) {
    const form = h("form", { class: "form-grid", id: "info-form" },
      info.map((x) => h("label", { class: "full" }, x.label, h("input", { name: x.key, maxLength: 200, value: x.value }))),
      h("p", { class: "muted small full" }, "Mọi tài khoản đăng nhập đều xem được. Không ghi mật khẩu ở đây."));
    const save = h("button", { class: "btn primary", type: "submit", form: "info-form" }, "Lưu");
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      save.disabled = true;
      try {
        const r = await api("PUT", "/api/guide/info", Object.fromEntries(new FormData(form)));
        renderInfo(r.info);
        closeModal();
        toast("Đã lưu thông tin");
      } catch (ex) { fail(ex); } finally { save.disabled = false; }
    });
    openModal({ title: "Thông tin truy cập", body: form,
      footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save] });
  }

  /* ----- Chỉnh sửa (admin): mỗi thao tác lưu ngay toàn bộ hướng dẫn ----- */
  const plain = (x) => ({ id: x.id, title: x.title, role: x.role, text: x.text, ...(x.sections ? { sections: x.sections.map(plain) } : {}) });
  async function saveGuide(msg) {
    await api("PUT", "/api/guide", { version: data.version, chapters: data.chapters.map(plain) });
    toast(msg);
    await reloadGuide();
  }
  async function reloadGuide() {
    const y = window.scrollY;
    await viewGuide(root);
    window.scrollTo(0, y);
  }
  /** Sửa danh sách rồi lưu; lỗi thì trả danh sách về như cũ. */
  async function change(list, fn, msg) {
    const before = [...list];
    fn();
    try { await saveGuide(msg); } catch (e) { list.splice(0, list.length, ...before); throw e; }
  }
  async function restore() {
    if (!(await confirmBox("Khôi phục mặc định", "Bỏ mọi chỉnh sửa và quay về nội dung hướng dẫn gốc? Không thể hoàn tác.", "Khôi phục"))) return;
    try { await api("DELETE", "/api/guide"); toast("Đã khôi phục nội dung mặc định"); await reloadGuide(); } catch (e) { fail(e); }
  }
  function tools(x, list) {
    const i = list.indexOf(x);
    const btn = (label, title, onclick, attrs = {}) => h("button", { class: "btn sm", type: "button", title, "aria-label": title, onclick, ...attrs }, label);
    const move = (d) => () => change(list, () => { list.splice(i, 1); list.splice(i + d, 0, x); }, "Đã chuyển vị trí").catch(fail);
    return h("div", { class: "guide-tools" },
      btn("Sửa", `Sửa ${x.title}`, () => edit(x, list)),
      btn("↑", "Chuyển lên", move(-1), { disabled: i === 0 }),
      btn("↓", "Chuyển xuống", move(1), { disabled: i === list.length - 1 }),
      btn("Xoá", `Xoá ${x.title}`, async () => {
        const n = (x.sections || []).length;
        if (!(await confirmBox("Xoá khỏi hướng dẫn", `Xoá “${x.title}”${n ? ` cùng ${n} mục bên trong` : ""}? Không thể hoàn tác.`))) return;
        change(list, () => list.splice(i, 1), "Đã xoá").catch(fail);
      }, { class: "btn danger sm", disabled: list === data.chapters && list.length === 1 }),
      x.role === "admin" ? h("span", { class: "badge warn" }, "Chỉ admin thấy") : null);
  }

  function edit(x, list) {
    const isChapter = list === data.chapters;
    const title = h("input", { required: true, maxLength: 150, value: x ? x.title : "" });
    const role = h("select", {}, h("option", { value: "" }, "Mọi người"), h("option", { value: "admin" }, "Chỉ admin"));
    role.value = (x && x.role) || "";
    const ta = h("textarea", { value: x ? x.text : "", maxLength: 50000, "aria-label": "Nội dung", onpaste: (e) => {
      const img = [...e.clipboardData.files].find((f) => f.type.startsWith("image/"));
      if (img) { e.preventDefault(); upload(img); }
    } });
    const box = h("div", { class: "ed-preview guide-ch" });
    const err = h("p", { class: "error", role: "alert", hidden: true });
    const now = () => JSON.stringify([title.value, role.value, ta.value]);
    const initial = now();

    let seq = 0;
    async function render() {
      const n = ++seq;
      try {
        const r = await api("POST", "/api/guide/preview", { text: ta.value });
        if (n !== seq) return;
        fig = 0;
        box.replaceChildren(...r.blocks.map((b) => {
          if (b.kind === "info") return h("p", { class: "muted" }, "[Bảng Thông tin truy cập]");
          const el = block(b);
          // Trong ô xem trước: không mở liên kết / phóng ảnh (sẽ đóng mất hộp đang sửa)
          el.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); }, true);
          return el;
        }));
        if (!r.blocks.length) box.append(h("p", { class: "muted" }, "Bản xem trước hiện ở đây."));
      } catch (e) { fail(e); }
    }
    const later = debounce(render, 300);
    ta.addEventListener("input", later);

    /** Chèn qua execCommand để giữ được Ctrl+Z. */
    function insert(text, selectFrom, selectLen) {
      ta.focus();
      const at = ta.selectionStart;
      if (!document.execCommand("insertText", false, text)) { ta.setRangeText(text, at, ta.selectionEnd, "end"); later(); }
      if (selectLen) ta.setSelectionRange(at + selectFrom, at + selectFrom + selectLen);
    }
    const sel = () => ta.value.slice(ta.selectionStart, ta.selectionEnd);
    function wrap(a, b, sample) { const t = sel() || sample; insert(a + t + b, a.length, t.length); }
    /** Thêm khối mới trên dòng riêng. */
    function addBlock(text) {
      const before = ta.value.slice(0, ta.selectionStart);
      const gap = !before || before.endsWith("\n\n") ? "" : before.endsWith("\n") ? "\n" : "\n\n";
      insert(gap + text + "\n");
    }
    /** Thêm ký hiệu vào đầu các dòng đang chọn. */
    function prefix(mark) {
      const s = ta.value.lastIndexOf("\n", ta.selectionStart - 1) + 1;
      let e = ta.value.indexOf("\n", Math.max(ta.selectionEnd - (ta.selectionEnd > ta.selectionStart ? 1 : 0), s));
      if (e < 0) e = ta.value.length;
      const out = ta.value.slice(s, e).split("\n").map((l, i) => mark(i) + l.replace(/^(\d+[.)]|[-•*]|##)\s+/, "")).join("\n");
      ta.setSelectionRange(s, e);
      insert(out);
    }
    async function upload(file) {
      if (file.size > 10 * 1024 * 1024) return toast("Ảnh tối đa 10 MB", true);
      try {
        const bytes = new Uint8Array(await file.arrayBuffer());
        let bin = "";
        for (let i = 0; i < bytes.length; i += 32768) bin += String.fromCharCode(...bytes.subarray(i, i + 32768));
        const r = await api("POST", "/api/guide/images", { data: btoa(bin) });
        if (box.isConnected) addBlock(`![Chú thích ảnh](${r.name})`);
      } catch (e) { fail(e); }
    }
    const file = h("input", { type: "file", accept: "image/png,image/jpeg,image/webp", hidden: true, onchange: () => {
      if (file.files[0]) upload(file.files[0]);
      file.value = "";
    } });
    const b = (label, hint, onclick) => h("button", { class: "btn sm", type: "button", title: hint, onclick }, label);
    const pick = (label, options, onpick) => {
      const s = h("select", { "aria-label": label, onchange: () => { onpick(s.value); s.value = ""; } },
        h("option", { value: "" }, label), options.map(([v, t]) => h("option", { value: v }, t)));
      return s;
    };
    const refs = data.chapters.flatMap((ch) => [ch, ...(ch.sections || [])]);
    const bar = h("div", { class: "ed-bar" },
      b("Đậm", "In đậm chữ đang chọn", () => wrap("**", "**", "chữ đậm")),
      b("Tiêu đề", "Tiêu đề nhỏ", () => prefix(() => "## ")),
      b("1. 2. 3.", "Danh sách có số", () => prefix((i) => `${i + 1}. `)),
      b("• Chấm", "Danh sách chấm", () => prefix(() => "- ")),
      b("Bảng", "Chèn bảng", () => addBlock("| Cột 1 | Cột 2 |\n| Nội dung | Nội dung |")),
      pick("Ghi chú…", [["xanh", "Xanh: thông tin"], ["vàng", "Vàng: lưu ý"], ["đỏ", "Đỏ: cẩn thận"]], (v) => addBlock(`!${v} Lưu ý: nội dung`)),
      b("Ảnh", "Tải ảnh lên (hoặc dán ảnh vào ô soạn)", () => file.click()),
      b("Liên kết", "Liên kết trang web", () => wrap("[", "](https://)", "chữ hiển thị")),
      pick("Tới mục…", refs.map((r) => [r.id, `${num[r.id]}. ${r.title}`]), (v) => insert(`[[${v}]]`)),
      file);

    const save = h("button", { class: "btn primary", type: "submit", form: "guide-form" }, "Lưu");
    const form = h("form", { id: "guide-form" },
      h("div", { class: "ed-top" }, h("label", {}, "Tên *", title), h("label", {}, "Ai được xem", role)),
      h("div", { class: "ed" }, h("div", {}, bar, ta), h("div", {}, box)),
      err);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      err.hidden = true;
      save.disabled = true;
      const part = { ...(x || {}), title: title.value, role: role.value || null, text: ta.value };
      if (isChapter && !x) part.sections = [];
      try {
        await change(list, () => { if (x) list.splice(list.indexOf(x), 1, part); else list.push(part); }, "Đã lưu hướng dẫn");
        closeModal();
      } catch (ex) {
        err.textContent = ex.message;
        err.hidden = false;
      } finally { save.disabled = false; }
    });
    openModal({
      title: x ? `Sửa: ${x.title}` : isChapter ? "Thêm chương" : "Thêm mục",
      wide: true, body: form,
      footer: [h("button", { class: "btn", type: "button", onclick: askClose }, "Huỷ"), save],
    });
    modal.style.width = "min(1200px, calc(100vw - 24px))";
    state.unsaved = () => now() !== initial;
    render();
    setTimeout(() => { ta.setSelectionRange(0, 0); ta.scrollTop = 0; (x ? ta : title).focus(); }, 50);
  }

  let fig = 0;
  const block = (b) => {
    if (b.kind === "p") return h("p", {}, inline(b.text));
    if (b.kind === "h") return h("h4", {}, b.text);
    if (b.kind === "ol" || b.kind === "ul") return h(b.kind, {}, b.items.map((t) => h("li", {}, inline(t))));
    if (b.kind === "note") return h("div", { class: "guide-note " + b.tone }, b.title ? h("strong", {}, b.title + ": ") : null, inline(b.text));
    if (b.kind === "table") {
      return h("div", { class: "table-wrap" }, h("table", {},
        h("thead", {}, h("tr", {}, b.head.map((t) => h("th", {}, t)))),
        h("tbody", {}, b.rows.map((r) => h("tr", {}, r.map((t) => h("td", {}, inline(t))))))));
    }
    if (b.kind === "img") {
      const src = `/api/guide/images/${b.name}`;
      const caption = `Hình ${++fig}${b.caption ? ". " + b.caption : ""}`;
      return h("figure", {},
        h("img", { width: b.width, height: b.height, src, alt: b.caption, loading: "lazy", title: "Bấm để phóng to",
          onclick: () => openModal({ title: caption, wide: true, body: h("img", { class: "guide-zoom", src, alt: b.caption }) }) }),
        h("figcaption", {}, caption));
    }
    if (b.kind === "info") { renderInfo(data.info); return infoBox; }
    return null;
  };

  const tocLinks = {};
  const toc = h("nav", { class: "panel guide-toc", "aria-label": "Mục lục" }, data.chapters.flatMap((ch) => [
    tocLinks[ch.id] = h("a", { class: "ch", href: "#/guide", onclick: goTo(ch.id) }, `${num[ch.id]}. ${ch.title}`),
    ...(ch.sections || []).map((s) => (tocLinks[s.id] = h("a", { class: "sec", href: "#/guide", onclick: goTo(s.id) }, `${num[s.id]}. ${s.title}`))),
  ]));
  const heads = [];
  const head = (tag, x) => { const el = h(tag, { id: "g-" + x.id }, `${num[x.id]}. ${x.title}`); heads.push([x.id, el]); return el; };
  const body = h("div", { class: "guide-body" }, data.chapters.map((ch) => h("article", { class: "panel guide-ch" },
    head("h2", ch), editing ? tools(ch, data.chapters) : null, ch.blocks.map(block),
    (ch.sections || []).map((s) => h("section", {}, head("h3", s), editing ? tools(s, ch.sections) : null, s.blocks.map(block))),
    editing ? h("button", { class: "btn guide-add", type: "button", onclick: () => edit(null, ch.sections) }, "+ Thêm mục vào chương này") : null)),
  editing ? h("button", { class: "btn guide-add", type: "button", onclick: () => edit(null, data.chapters) }, "+ Thêm chương") : null);

  root.replaceChildren(
    h("div", { class: "page-head" },
      h("div", {}, h("h1", {}, "Hướng dẫn sử dụng"),
        h("p", { class: "page-sub" }, "Cách cấu hình và sử dụng trợ lý hằng ngày")),
      h("div", { class: "actions" },
        editing && data.customized ? h("button", { class: "btn danger", type: "button", onclick: restore }, "Khôi phục mặc định") : null,
        isAdmin() ? h("button", { class: "btn" + (editing ? " primary" : ""), type: "button", onclick: () => { state.guideEdit = !editing; route(); } },
          editing ? "Xong" : "Chỉnh sửa") : null,
        editing ? null : h("button", { class: "btn", type: "button", onclick: () => {
        for (const im of body.querySelectorAll("img")) im.loading = "eager";
        Promise.all([...body.querySelectorAll("img")].map((im) => im.decode().catch(() => {}))).then(() => window.print());
      } }, "In / lưu PDF"))),
    h("div", { class: "guide" }, toc, body));

  // Tô đậm mục đang đọc trong mục lục
  const mark = () => {
    if (!root.contains(body)) { window.removeEventListener("scroll", mark); return; }
    if (!heads.length) return;
    let cur = heads[0][0];
    for (const [id, el] of heads) if (el.getBoundingClientRect().top < 120) cur = id;
    for (const [id, a] of Object.entries(tocLinks)) a.classList.toggle("on", id === cur);
  };
  window.addEventListener("scroll", mark, { passive: true });
  mark();
}
