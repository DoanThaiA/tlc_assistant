/* Khung ứng dụng: đăng nhập, thanh điều hướng, chuyển trang. */
import {
  $, api, closeModal, fail, fmtDate, h, hooks, initials, isAdmin, loadMeta, openModal, route, state, toast,
} from "./core.js";
import { icon } from "./icons.js";
import { viewChat } from "./views/chat.js";
import { viewCustomers } from "./views/customers.js";
import { viewZalo } from "./views/conversations.js";
import { viewOverview } from "./views/data.js";
import { viewScenarios } from "./views/scenarios.js";
import { viewFlow } from "./views/flow.js";
import { viewEmployees } from "./views/employees.js";
import { viewGuide } from "./views/guide.js";
import { viewHome } from "./views/home.js";
import { viewInsights } from "./views/insights.js";
import { viewJournal } from "./views/journal.js";
import { viewMeetings } from "./views/meetings.js";
import { viewMessages } from "./views/messages.js";
import { viewPending } from "./views/pending.js";
import { viewReplies } from "./views/replies.js";
import { viewReports } from "./views/reports.js";
import { viewRules } from "./views/rules.js";
import { viewSchedules } from "./views/schedules.js";
import { viewSources } from "./views/sources.js";
import { viewZaloSim } from "./views/zalosim.js";
import { viewOutbox, viewTasks } from "./views/tasks.js";
import { viewUsers } from "./views/users.js";

/* id: { label, icon, view, admin: chỉ quản trị viên, ceo: dữ liệu riêng của CEO (cũng chỉ quản trị viên), demo: chỉ khi chạy demo, full: trang chiếm trọn chiều cao } */
const PAGES = {
  home: { label: "Bàn điều hành", icon: "home", view: viewHome, ceo: true },
  chat: { label: "Trợ lý AI", icon: "spark", view: viewChat, full: true },
  meetings: { label: "Lịch họp", icon: "calendar", view: viewMeetings, ceo: true },
  tasks: { label: "Việc & nhắc việc", icon: "task", view: viewTasks },
  insights: { label: "Rủi ro & dự báo", icon: "radar", view: viewInsights, ceo: true },
  customers: { label: "Khách hàng", icon: "building", view: viewCustomers, ceo: true },
  journal: { label: "Sổ CEO", icon: "note", view: viewJournal, ceo: true },
  schedules: { label: "Lịch tự động", icon: "clock", view: viewSchedules },
  sources: { label: "Kết nối dữ liệu", icon: "plug", view: viewSources, ceo: true },
  scenarios: { label: "Kịch bản demo", icon: "play", view: viewScenarios, demo: true },
  flow: { label: "Cách hoạt động", icon: "refresh", view: viewFlow, demo: true },
  zalosim: { label: "Zalo mô phỏng", icon: "phone", view: viewZaloSim, demo: true, full: true },
  pending: { label: "Email chờ lọc", icon: "inbox", view: viewPending },
  reports: { label: "Email đã lưu", icon: "mail", view: viewReports },
  messages: { label: "Tin Zalo", icon: "chatlines", view: viewMessages },
  replies: { label: "Trợ lý trả lời", icon: "reply", view: viewReplies },
  outbox: { label: "Hàng đợi gửi", icon: "send", view: viewOutbox },
  zalo: { label: "Nhóm Zalo", icon: "chat", view: viewZalo },
  rules: { label: "Quy tắc lọc", icon: "filter", view: viewRules },
  employees: { label: "Nhân viên", icon: "people", view: viewEmployees },
  users: { label: "Tài khoản", icon: "key", view: viewUsers, admin: true },
  overview: { label: "Tình trạng dữ liệu", icon: "pulse", view: viewOverview },
  guide: { label: "Hướng dẫn sử dụng", icon: "book", view: viewGuide },
};
const GROUPS = [
  { pages: ["home", "chat", "meetings", "tasks", "insights", "customers", "journal", "schedules", "sources"] },
  { label: "Trình bày", pages: ["scenarios", "flow", "zalosim"] },
  { label: "Kho dữ liệu", pages: ["pending", "reports", "messages", "replies", "outbox"], fold: true },
  { label: "Cài đặt", pages: ["zalo", "rules", "employees", "users", "overview", "guide"], fold: true },
];
const allowed = (p) => !((p.admin || p.ceo) && !isAdmin()) && !(p.demo && !state.me.demo);

/* ------------------------------------------------------------------ */
/* Điều hướng                                                          */
/* ------------------------------------------------------------------ */
function setNav(open) {
  $("#app").classList.toggle("nav-open", open);
  $("#menu-btn").setAttribute("aria-expanded", open ? "true" : "false");
}

function buildNav() {
  $("#tabs").replaceChildren(...GROUPS.flatMap(({ label, pages, fold }) => {
    const links = pages.filter((id) => allowed(PAGES[id])).map((id) => h("a", { href: "#/" + id, dataset: { view: id } },
      icon(PAGES[id].icon), h("span", {}, PAGES[id].label),
      id === "pending" ? h("span", { class: "count", id: "pending-count", hidden: true }) : null));
    if (!links.length) return [];
    if (fold) return [h("details", { class: "nav-fold" }, h("summary", { class: "nav-group" }, label, icon("right")), links)];
    return label ? [h("div", { class: "nav-group" }, label), ...links] : links;
  }));
}

function showPage() {
  let id = (location.hash.match(/^#\/(\w+)/) || [])[1];
  if (id === "imports") id = "overview";   // trang cũ đã gộp; hướng dẫn do admin tự sửa có thể còn liên kết
  if (!Object.hasOwn(PAGES, id || "") || !allowed(PAGES[id])) id = allowed(PAGES.home) ? "home" : "tasks";
  const page = PAGES[id];
  hooks.leave.splice(0).forEach((fn) => fn());
  closeModal();          // bấm Back khi hộp thoại đang mở: không để nó nằm lại trên trang khác
  setNav(false);
  for (const a of document.querySelectorAll("#tabs a")) {
    const on = a.dataset.view === id;
    a.classList.toggle("active", on);
    if (on) { a.setAttribute("aria-current", "page"); const f = a.closest("details"); if (f) f.open = true; } else a.removeAttribute("aria-current");
  }
  document.title = `${page.label} · Trợ lý CEO`;
  window.scrollTo(0, 0);
  // Mỗi trang có khung riêng: trang cũ tải chậm không chèn nhầm vào trang mới
  const root = h("div", { class: "page" + (page.full ? " full" : "") });
  $("#view").replaceChildren(root);
  $("#view").classList.toggle("flush", !!page.full);
  page.view(root).catch(fail);
}

/* ------------------------------------------------------------------ */
/* Đăng nhập, tài khoản                                                */
/* ------------------------------------------------------------------ */
function showLogin() {
  closeModal();
  $("#app").hidden = true;
  $("#login").hidden = false;
  const f = $("#login-form").elements;
  f.namedItem(f.namedItem("username").value ? "password" : "username").focus();
}

/** Hết phiên / đăng xuất: tải lại trang để không còn dữ liệu của tài khoản trước trong bộ nhớ. */
function signedOut() {
  if (state.me) location.reload(); else showLogin();
}

async function login(e) {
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
}

function changePassword() {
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
}

async function boot() {
  try {
    state.me = await api("GET", "/api/me");
  } catch (e) {
    if (e.status !== 401) fail(e);
    return;
  }
  const me = state.me;
  for (const el of document.querySelectorAll("[data-company]")) el.textContent = me.company;
  $("#account-name").textContent = me.name || me.username;
  $("#account-name").title = me.username;
  $("#account-role").textContent = me.demo ? "CEO · dữ liệu mẫu" : isAdmin() ? "Quản trị viên" : "Người dùng";
  $("#account-avatar").textContent = initials(me.name || me.username);
  $("#change-password").hidden = !me.can_change_password;
  $("#logout").hidden = me.demo || !me.auth_enabled;
  $("#today-label").textContent = `Hôm nay ${fmtDate(me.today)}`;
  buildNav();
  $("#login").hidden = true;
  $("#app").hidden = false;
  try { await loadMeta(); } catch (e) { fail(e); }
  route();
}

Object.assign(hooks, { route: showPage, unauthorized: signedOut });
$("#login-form").addEventListener("submit", login);
$("#logout").addEventListener("click", async () => {
  try { await api("POST", "/api/logout", {}); } catch { /* bỏ qua */ }
  signedOut();
});
$("#change-password").addEventListener("click", changePassword);
$("#menu-btn").addEventListener("click", () => setNav(!$("#app").classList.contains("nav-open")));
$("#scrim").addEventListener("click", () => setNav(false));
document.addEventListener("keydown", (e) => { if (e.key === "Escape") setNav(false); });
window.addEventListener("hashchange", () => { if (!$("#app").hidden) route(); });
boot();
