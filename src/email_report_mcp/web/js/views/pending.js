/* Email chờ lọc. */
import { $, api, catSelect, fail, fmtDateTime, h, qs, setPendingBadge, toast } from "../core.js";
import { reportDetail } from "./reports.js";

export async function viewPending(root) {
  const selected = new Set();
  const bulkCat = catSelect("khac", { "aria-label": "Nhóm khi giữ" });
  const bulkbar = h("div", { class: "bulkbar", hidden: true });
  const tableBox = h("div", { class: "table-wrap" });
  const countEl = h("span", { class: "muted" });

  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Email chờ lọc"),
      h("div", { class: "actions" }, h("button", { class: "btn", type: "button", onclick: () => load() }, "Tải lại"))),
    h("p", { class: "muted" },
      "Email mới từ Gmail chờ ở đây. Trợ lý giữ email công việc và loại email không liên quan theo ",
      h("a", { href: "#/rules" }, "quy tắc lọc"), ". Bảo trợ lý “lọc email đang chờ”, hoặc duyệt tay từng email."),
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
