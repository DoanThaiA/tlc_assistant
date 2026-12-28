/* Sổ CEO: quyết định kèm kỳ vọng và ngày nhìn lại, ghi chú, điều trợ lý phải luôn nhớ. */
import { askAssistant } from "../ask.js";
import { addDays, api, closeModal, debounce, fail, fmtDate, h, openModal, qs, state, toast } from "../core.js";
import { icon } from "../icons.js";
import { openSource } from "../markdown.js";
import { customerSelect, deleteButton, onSubmit, segments } from "../ui.js";

const KINDS = { decision: "Quyết định", note: "Ghi chú", remember: "Dặn trợ lý" };
const RATINGS = [["good", "Đúng như kỳ vọng", "ok"], ["mixed", "Đạt một phần", "warn"], ["bad", "Không như kỳ vọng", "danger"]];
const PLACE = {
  decision: "vd: Chỉ giao hàng cho Thành Công khi trả tiền trước",
  note: "vd: Hỏi Mai về kế hoạch mở miền Tây",
  remember: "vd: Báo cáo doanh số luôn kèm bảng so với tháng trước",
};
const EXPLAIN = {
  decision: "Ghi lại vì sao và mong đợi gì. Tới ngày nhìn lại, trợ lý nhắc anh/chị chấm kết quả.",
  note: "Ý nghĩ cần giữ lại. Hỏi trợ lý “tôi đã ghi gì về…” để tìm.",
  remember: "Trợ lý áp dụng điều này trong mọi hội thoại mới.",
};
const ratingBadge = (x) => { const r = RATINGS.find(([k]) => k === x.rating); return r ? h("span", { class: "badge " + r[2] }, r[1]) : null; };

export async function viewJournal(root) {
  const filter = { kind: "", q: "" };
  const due = h("div");
  const list = h("div");
  const tabs = h("div");
  const search = h("input", { type: "search", placeholder: "Tìm trong sổ", "aria-label": "Tìm trong sổ", oninput: debounce((e) => { filter.q = e.target.value.trim(); load(); }) });
  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Sổ CEO"),
      h("p", { class: "muted" }, "Việc chờ quyết mà anh/chị duyệt qua trợ lý được tự ghi vào đây.")),
    quickAdd(() => load()), due,
    h("div", { class: "panel" }, h("div", { class: "toolbar" }, tabs, h("div", { class: "grow" }), h("div", { class: "field" }, search)), list));

  async function load() {
    let d, late;
    try { [d, late] = await Promise.all([api("GET", "/api/journal" + qs(filter)), api("GET", "/api/journal?due=1")]); } catch (e) { fail(e); return; }
    const all = Object.values(d.counts).reduce((a, b) => a + b, 0);
    tabs.replaceChildren(segments([["", "Tất cả", all], ...Object.entries(KINDS).map(([k, l]) => [k, l, d.counts[k] || 0])], filter.kind, (k) => { filter.kind = k; load(); }, "Lọc theo loại"));
    due.replaceChildren(late.items.length ? h("section", { class: "panel review" },
      h("header", { class: "sec-head" }, h("h2", {}, "Tới lúc nhìn lại"), h("span", { class: "sec-count" }, late.items.length)),
      h("ul", {}, late.items.map((x) => h("li", {},
        h("div", {}, h("button", { type: "button", class: "linkish strong", onclick: () => journalDetail(x.id, load) }, x.title),
          h("p", {}, `Quyết ngày ${fmtDate(x.decided_at)}. ${x.expected ? `Mong đợi: ${x.expected}` : ""}`)),
        h("div", { class: "review-actions" }, RATINGS.map(([k, l]) => h("button", { class: "btn sm", type: "button", onclick: () => rate(x, k, load) }, l)),
          h("button", { class: "btn sm ghost", type: "button", onclick: () => askAssistant(`Quyết định “${x.title}” ngày ${fmtDate(x.decided_at)} đến nay kết quả thế nào?`) }, "Hỏi trợ lý")))))) : "");
    list.replaceChildren(d.items.length ? h("ul", { class: "entries" }, d.items.map((x) => h("li", {},
      h("button", { type: "button", onclick: () => journalDetail(x.id, load) },
        h("span", { class: "entry-day" }, fmtDate(x.decided_at)),
        h("span", { class: "entry-main" }, h("b", {}, x.title), x.detail ? h("span", { class: "muted" }, x.detail.split("\n")[0]) : null,
          x.outcome ? h("span", { class: "muted" }, `Kết quả: ${x.outcome}`) : null),
        h("span", { class: "entry-side" }, ratingBadge(x) || (x.kind === "decision" ? h("span", { class: "badge" + (x.due_review ? " warn" : "") }, x.review_at ? `Nhìn lại ${fmtDate(x.review_at).slice(0, 5)}` : "Chưa hẹn nhìn lại") : h("span", { class: "badge" }, KINDS[x.kind])))))))
      : h("div", { class: "empty" }, filter.q || filter.kind ? "Không có mục nào khớp." : "Sổ đang trống. Ghi quyết định đầu tiên ở ô phía trên."));
  }
  await load();
}

function quickAdd(done) {
  let kind = "decision";
  const title = h("input", { name: "title", required: true, maxLength: 500, autocomplete: "off", "aria-label": "Nội dung" });
  const hint = h("p", { class: "muted small" });
  const more = h("div", { class: "form-grid" },
    h("label", {}, "Vì sao", h("input", { name: "detail", maxLength: 1000, placeholder: "vd: Nợ quá hạn đã vượt hạn mức" })),
    h("label", {}, "Mong đợi kết quả gì", h("input", { name: "expected", maxLength: 1000, placeholder: "vd: Nợ về dưới 1 tỷ trong một tháng" })));
  const review = h("select", { name: "review", "aria-label": "Ngày nhìn lại" }, [[14, "Nhìn lại sau 2 tuần"], [30, "Nhìn lại sau 1 tháng"], [90, "Nhìn lại sau 3 tháng"], [0, "Không cần nhìn lại"]].map(([v, l]) => h("option", { value: v }, l)));
  const save = h("button", { class: "btn primary", type: "submit" }, "Ghi vào sổ");
  const form = h("form", { class: "panel panel-pad quick" },
    segments(Object.entries(KINDS), kind, (k) => { kind = k; draw(); title.focus(); }, "Loại ghi"), title, more, h("div", { class: "quick-end" }, hint, review, save));
  function draw() {
    title.placeholder = PLACE[kind];
    hint.textContent = EXPLAIN[kind];
    more.hidden = review.hidden = kind !== "decision";
  }
  onSubmit(form, save, async (f) => {
    const body = { kind, title: title.value };
    if (kind === "decision") {
      const n = Number(review.value);
      Object.assign(body, { detail: f.namedItem("detail").value, expected: f.namedItem("expected").value, review_at: n ? addDays(state.me.today, n) : null });
    }
    await api("POST", "/api/journal", body);
    form.reset();
    toast(kind === "remember" ? "Trợ lý đã nhớ" : "Đã ghi vào sổ");
    done();
  });
  draw();
  return form;
}

/** Chấm kết quả một quyết định. */
function rate(x, rating, done) {
  const label = RATINGS.find(([k]) => k === rating)[1];
  const note = h("textarea", { class: "short", value: x.outcome || "", placeholder: "Kết quả thật ra sao, lần sau làm khác điều gì", "aria-label": "Kết quả thật" });
  openModal({
    title: label,
    body: h("div", {}, h("p", {}, h("b", {}, x.title)), x.expected ? h("p", { class: "muted" }, `Mong đợi lúc quyết: ${x.expected}`) : null, note),
    footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"),
      h("button", { class: "btn primary", type: "button", onclick: async () => {
        try { await api("PUT", `/api/journal/${x.id}`, { rating, outcome: note.value }); toast("Đã lưu kết quả"); closeModal(); if (done) done(); } catch (e) { fail(e); }
      } }, "Lưu kết quả")],
  });
  setTimeout(() => note.focus(), 50);
}

export async function journalDetail(id, onChange) {
  let x;
  try { x = await api("GET", `/api/journal/${id}`); } catch (e) { fail(e); return; }
  const row = (k, v) => (v ? [h("dt", {}, k), h("dd", {}, v)] : []);
  const src = (kind, sid, label) => h("button", { type: "button", class: "src", onclick: () => openSource(kind, sid) }, label);
  openModal({
    title: x.title,
    body: [h("dl", { class: "meta" }, row("Loại", KINDS[x.kind]), row("Ngày", fmtDate(x.decided_at)), row("Khách", x.customer && src("customer", x.customer_id, x.customer)),
      row("Mong đợi", x.expected), row("Nhìn lại", x.review_at && fmtDate(x.review_at)), row("Kết quả", x.rating && h("span", {}, ratingBadge(x), x.outcome ? ` ${x.outcome}` : "")),
      row("Nguồn", (x.source_task_id || x.source_report_id) && h("span", {}, x.source_task_id ? src("task", x.source_task_id, `Việc #${x.source_task_id}`) : null, " ", x.source_report_id ? src("email", x.source_report_id, "Email gốc") : null))),
      x.detail ? h("pre", { class: "body-text" }, x.detail) : null,
      x.kind === "decision" ? h("div", { class: "rate-row" }, h("span", { class: "muted" }, x.rating ? "Chấm lại:" : "Kết quả thế nào?"), RATINGS.map(([k, l]) => h("button", { class: "btn sm", type: "button", onclick: () => rate(x, k, onChange) }, l))) : null],
    footer: [deleteButton(`/api/journal/${id}`, "Xoá khỏi sổ", `Xoá “${x.title}” khỏi sổ?`, onChange),
      h("button", { class: "btn", type: "button", onclick: () => entryForm(x, onChange) }, "Sửa"),
      h("button", { class: "btn primary", type: "button", onclick: closeModal }, "Đóng")],
  });
}

async function entryForm(x, onSaved) {
  let clients;
  try { clients = await customerSelect(x.customer_id); } catch (e) { fail(e); return; }
  const decision = x.kind === "decision";
  const form = h("form", { class: "form-grid", id: "entry-form" },
    h("label", { class: "full" }, "Nội dung *", h("input", { name: "title", required: true, maxLength: 500, value: x.title })),
    h("label", { class: "full" }, decision ? "Vì sao" : "Chi tiết", h("textarea", { name: "detail", class: "short", value: x.detail || "" })),
    decision ? h("label", { class: "full" }, "Mong đợi kết quả gì", h("textarea", { name: "expected", class: "short", value: x.expected || "" })) : null,
    h("label", {}, "Ngày", h("input", { type: "date", name: "decided_at", value: x.decided_at })),
    decision ? h("label", {}, "Ngày nhìn lại", h("input", { type: "date", name: "review_at", value: x.review_at || "" })) : null,
    h("label", {}, "Khách hàng", clients));
  const save = h("button", { class: "btn primary", type: "submit", form: "entry-form" }, "Lưu");
  onSubmit(form, save, async (f) => {
    const val = (n) => f.namedItem(n).value;
    const body = { title: val("title"), detail: val("detail"), decided_at: val("decided_at"), customer_id: Number(clients.value) || null };
    if (decision) Object.assign(body, { expected: val("expected"), review_at: val("review_at") || null });
    await api("PUT", `/api/journal/${x.id}`, body);
    toast("Đã lưu");
    closeModal();
    if (onSaved) onSaved();
  });
  openModal({ title: "Sửa mục trong sổ", body: form, footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save] });
}
