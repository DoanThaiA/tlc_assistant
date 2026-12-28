/* Khách hàng và đối tác: ai cần xử lý trước, vì sao, và mọi thứ về một khách ở một chỗ. */
import { askAssistant } from "../ask.js";
import { api, closeModal, debounce, fail, fmtDate, h, openModal, qs, state, toast } from "../core.js";
import { icon } from "../icons.js";
import { openSource } from "../markdown.js";
import { deleteButton, employeeNames, moneyInput, onSubmit, reasonText, section, segments, vnd } from "../ui.js";
import { meetingForm } from "./meetings.js";
import { taskForm } from "./tasks.js";

const TONE = { red: "danger", amber: "warn", green: "ok" };
const filter = { level: "", kind: "", q: "", quiet: "" };
const upper = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const dm = (iso) => fmtDate(iso).slice(0, 5);
const pct = (v) => `${String(v).replace(".", ",")}%`;
function ago(iso) {
  if (!iso) return "chưa thấy";
  const n = Math.round((new Date(state.me.today) - new Date(iso.slice(0, 10))) / 864e5);
  return n <= 0 ? "hôm nay" : n === 1 ? "hôm qua" : `${n} ngày trước`;
}

export async function viewCustomers(root) {
  const levels = h("div");
  const kind = h("select", { "aria-label": "Loại khách", onchange: (e) => { filter.kind = e.target.value; load(); } });
  const table = h("div", { class: "table-wrap" });
  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Khách hàng"),
      h("div", { class: "actions" }, h("button", { class: "btn", type: "button", onclick: () => askAssistant("Khách hàng nào quan trọng nhất đang có vấn đề?") }, icon("spark"), "Nhận định chung"),
        h("button", { class: "btn primary", type: "button", onclick: () => customerForm(null, load) }, icon("plus"), "Thêm khách"))),
    h("div", { class: "panel" },
      h("div", { class: "toolbar" }, levels, h("div", { class: "field" }, kind),
        h("label", { class: "check-label" }, h("input", { type: "checkbox", checked: !!filter.quiet, onchange: (e) => { filter.quiet = e.target.checked ? 1 : ""; load(); } }), "Lâu chưa liên hệ"),
        h("div", { class: "grow" }),
        h("div", { class: "field" }, h("input", { type: "search", value: filter.q, placeholder: "Tên khách, vùng, người phụ trách", "aria-label": "Tìm khách hàng", oninput: debounce((e) => { filter.q = e.target.value.trim(); load(); }) }))),
      table));

  async function load() {
    let d;
    try { d = await api("GET", "/api/customers" + qs(filter)); } catch (e) { fail(e); return; }
    const all = Object.values(d.counts).reduce((a, b) => a + b, 0);
    levels.replaceChildren(segments([["", "Tất cả", all], ...Object.entries(d.levels).map(([k, l]) => [k, l, d.counts[k]])], filter.level, (k) => { filter.level = k; load(); }, "Lọc theo mức"));
    kind.replaceChildren(h("option", { value: "" }, "Mọi loại"), ...Object.entries(d.kinds).map(([k, l]) => h("option", { value: k, selected: k === filter.kind }, l)));
    table.replaceChildren(d.customers.length ? h("table", { class: "clients" },
      h("thead", {}, h("tr", {}, h("th", {}, "Khách"), h("th", {}, "Tình trạng"), h("th", { class: "num" }, "Doanh số tháng"), h("th", { class: "num" }, "Nợ quá hạn"), h("th", {}, "Trao đổi gần nhất"), h("th", {}, "Phụ trách"))),
      h("tbody", {}, d.customers.map((c) => h("tr", { class: "clickable", onclick: () => customerDetail(c.id, load) },
        h("td", {}, h("button", { type: "button", class: "linkish strong" }, c.name), h("div", { class: "muted small" }, [c.kind_name, c.region].filter(Boolean).join(", "))),
        h("td", { class: "why" }, h("span", { class: "badge " + TONE[c.level] }, c.level_name), h("div", { class: "muted small" }, reasonText(c))),
        h("td", { class: "num" }, vnd(c.monthly_sales), c.sales_share_pct ? h("div", { class: "muted small" }, pct(c.sales_share_pct)) : null),
        h("td", { class: "num" + (c.debt_overdue ? " danger-text" : "") }, c.debt_overdue ? vnd(c.debt_overdue) : "", c.debt_overdue && c.debt_days ? h("div", { class: "muted small" }, `${c.debt_days} ngày`) : null),
        h("td", { class: "nowrap" }, upper(ago(c.last_contact))), h("td", {}, c.owner || "")))))
      : h("div", { class: "empty" }, all ? "Không có khách nào khớp bộ lọc." : "Chưa có khách nào. Thêm khách lớn trước; email, tin Zalo và việc có nhắc tên khách sẽ tự gom vào hồ sơ."));
  }
  await load();
}

/* ----- Hồ sơ một khách ----- */
export async function customerDetail(id, onChange) {
  let c;
  try { c = await api("GET", `/api/customers/${id}`); } catch (e) { fail(e); return; }
  const stat = (label, value, sub, tone) => h("div", {}, h("span", { class: "muted small" }, label), h("b", { class: tone || null }, value), sub ? h("span", { class: "muted small" }, sub) : null);
  const news = [...c.emails.map((x) => ["email", x.id, x.sent_at, x.summary || x.subject, x.employee_name]),
    ...c.zalo.map((x) => ["zalo", x.id, x.sent_at, x.summary || x.text.slice(0, 200), `${x.sender}, nhóm ${x.conversation}`])].sort((a, b) => b[2].localeCompare(a[2])).slice(0, 8);
  const open = (kind, x, label) => h("button", { type: "button", class: "src", onclick: () => openSource(kind, x) }, label);
  openModal({
    title: c.name,
    wide: true,
    body: [
      h("p", { class: "client-state" }, h("span", { class: "badge " + TONE[c.level] }, c.level_name), " ", reasonText(c) || "Không có gì đáng lo."),
      h("div", { class: "mini-stats" },
        c.monthly_sales ? stat(c.kind === "ncc" ? "Mua mỗi tháng" : "Doanh số mỗi tháng", vnd(c.monthly_sales), c.sales_share_pct ? `${pct(c.sales_share_pct)} doanh thu` : null) : null,
        c.debt_overdue != null ? stat("Nợ quá hạn", c.debt_overdue ? vnd(c.debt_overdue) : "Không có", c.debt_overdue && c.debt_days ? `${c.debt_days} ngày` : null, c.debt_overdue ? "danger-text" : null) : null,
        c.credit_limit ? stat("Hạn mức nợ", vnd(c.credit_limit), c.finance_day ? `số liệu ${dm(c.finance_day)}` : null) : null,
        stat("Trao đổi gần nhất", upper(ago(c.last_contact))), stat("Phụ trách", c.owner || "Chưa có", c.contact ? `Bên khách: ${c.contact}` : null)),
      c.note ? h("p", { class: "goal-note" }, c.note) : null,
      section("Việc đang mở", c.tasks.length ? h("ul", { class: "task-rows" }, c.tasks.map((t) => h("li", {}, h("button", { type: "button", onclick: () => openSource("task", t.id) },
        h("span", { class: "task-main" }, h("b", {}, t.title), h("span", { class: "muted small" }, t.type === "sep_can_lam" ? "Chờ CEO quyết" : t.assignee || "")),
        h("span", { class: "due" + (t.overdue ? " late" : "") }, t.due_label ? (t.overdue ? "Quá hạn " : "") + t.due_label : "Chưa có hạn"))))) : null),
      section("Diễn biến mới nhất", news.length ? h("ul", { class: "facts" }, news.map(([k, x, at, text, who]) => h("li", {}, text, " ", open(k, x, `${who}, ${dm(at)}`)))) : null),
      section("Ca Hotline đang mở", c.cases.length ? h("ul", { class: "facts" }, c.cases.slice(0, 5).map((x) => h("li", {}, `${x.product}: ${x.issue} `, open("zalo", x.source_zalo_id, "Xem tin")))) : null),
      section("Đơn hàng gần đây trong CRM", c.orders.length ? h("ul", { class: "facts" }, c.orders.map((x) => h("li", {}, `${dm(x.day)}: ${vnd(x.amount)}, ${x.items || x.ref}${x.status === "cancelled" ? " (đã huỷ)" : ""}`))) : null),
      section("Cơ hội đang mở trong CRM", c.deals.length ? h("ul", { class: "facts" }, c.deals.map((x) => h("li", {}, `${x.name}: ${vnd(x.amount)}${x.close_day ? `, dự kiến chốt ${dm(x.close_day)}` : ""}`))) : null),
      section("Tiền sắp thu, chi", c.cash.length ? h("ul", { class: "facts" }, c.cash.map((x) => h("li", {}, `${dm(x.day)}: ${x.kind === "in" ? "thu" : "chi"} ${vnd(x.amount)}, ${x.label}${x.certain ? "" : " (chưa chắc)"}`))) : null),
      section("Đã quyết", c.decisions.length ? h("ul", { class: "facts" }, c.decisions.map((d) => h("li", {}, `${dm(d.decided_at)}: `, open("journal", d.id, d.title)))) : null),
      section("Cuộc họp", c.meetings.length ? h("ul", { class: "facts" }, c.meetings.map((m) => h("li", {}, `${dm(m.start_at)}: `, open("meeting", m.id, m.title)))) : null),
    ],
    footer: [
      deleteButton(`/api/customers/${id}`, "Xoá khách", `Xoá “${c.name}” khỏi danh sách? Email, tin Zalo và việc liên quan vẫn còn.`, onChange),
      h("button", { class: "btn", type: "button", onclick: () => customerForm(c, onChange) }, "Sửa"),
      h("button", { class: "btn", type: "button", onclick: () => taskForm({ type: "giao_viec", priority: "normal", assignee: c.owner || "", detail: `Khách: ${c.name}` }, onChange) }, "Giao việc"),
      h("button", { class: "btn", type: "button", onclick: () => meetingForm({ title: `Gặp ${c.name}`, customer_id: c.id }, onChange) }, "Đặt lịch gặp"),
      h("button", { class: "btn primary", type: "button", onclick: () => { closeModal(); askAssistant(`Tình hình ${c.name} thế nào, tôi nên làm gì tiếp?`); } }, icon("spark"), "Hỏi trợ lý"),
    ],
  });
}

async function customerForm(c, onSaved) {
  const v = c || { kind: "npp" };
  let names, kinds;
  try { [names, kinds] = await Promise.all([employeeNames(), api("GET", "/api/customers").then((d) => d.kinds)]); } catch (e) { fail(e); return; }
  const sales = moneyInput("monthly_sales", v.monthly_sales);
  const debt = moneyInput("debt_overdue", v.debt_overdue);
  const limit = moneyInput("credit_limit", v.credit_limit);
  const form = h("form", { class: "form-grid", id: "client-form" },
    h("label", {}, "Tên khách *", h("input", { name: "name", required: true, maxLength: 120, value: v.name || "", placeholder: "vd: NPP Thành Công" })),
    h("label", {}, "Loại", h("select", { name: "kind" }, Object.entries(kinds).map(([k, l]) => h("option", { value: k, selected: k === v.kind }, l)))),
    h("label", { class: "full" }, "Tên hay gọi trong email, Zalo", h("input", { name: "aliases", value: (v.aliases || []).filter((a) => a !== v.name).join(", "), placeholder: "vd: Thành Công, NPP TC" }),
      h("span", { class: "muted small" }, "Cách nhau dấu phẩy, viết đúng chữ hoa. Trợ lý dựa vào đây để gom email và tin nhắn.")),
    h("label", {}, "Vùng", h("input", { name: "region", value: v.region || "", placeholder: "vd: Miền Trung" })),
    h("label", {}, "Người phụ trách", h("select", { name: "owner" }, h("option", { value: "" }, "(chưa có)"), [...new Set([...names, ...(v.owner ? [v.owner] : [])])].map((n) => h("option", { value: n, selected: n === v.owner }, n)))),
    h("label", {}, "Người liên hệ bên khách", h("input", { name: "contact", value: v.contact || "" })),
    h("label", {}, "Doanh số mỗi tháng", sales), h("label", {}, "Nợ quá hạn", debt),
    h("label", {}, "Quá hạn lâu nhất (ngày)", h("input", { type: "number", min: 0, name: "debt_days", value: v.debt_days ?? "" })),
    h("label", {}, "Hạn mức nợ", limit),
    h("label", { class: "full" }, "Ghi chú", h("textarea", { name: "note", class: "short", value: v.note || "" })));
  const save = h("button", { class: "btn primary", type: "submit", form: "client-form" }, c ? "Lưu" : "Thêm khách");
  onSubmit(form, save, async (f) => {
    const val = (n) => f.namedItem(n).value;
    const body = { ...Object.fromEntries(["name", "kind", "aliases", "region", "owner", "contact", "note"].map((n) => [n, val(n)])) };
    const cash = { monthly_sales: sales.amount(), debt_overdue: debt.amount(), credit_limit: limit.amount(), debt_days: val("debt_days") === "" ? null : Number(val("debt_days")) };
    if (Object.entries(cash).some(([k, x]) => x !== (v[k] ?? null))) Object.assign(body, cash);   // chỉ gửi khi đổi, để giữ ngày của số liệu cũ
    await api(c ? "PUT" : "POST", c ? `/api/customers/${c.id}` : "/api/customers", body);
    toast(c ? "Đã lưu khách" : "Đã thêm khách");
    closeModal();
    if (onSaved) onSaved();
  });
  openModal({ title: c ? `Sửa: ${c.name}` : "Thêm khách", wide: true, body: form, footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save] });
}
