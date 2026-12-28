/* Email đã lưu: tìm, xem, sửa, luồng trao đổi. */
import {
  $, STATUS_BADGE, STATUS_LABEL, api, catLabel, catName, catSelect, closeModal, confirmBox, debounce, fail,
  fmtDate, fmtDateTime, fromLocalInput, h, loadMeta, openModal, qs, route, state, tagChips, toLocalInput,
  toast,
} from "../core.js";

export const reportFilter = { q: "", date_from: "", date_to: "", employee: "", source: "", status: "kept", category: "", offset: 0, limit: 50 };

export async function viewReports(root) {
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

export async function reportDetail(id, onChange) {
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
