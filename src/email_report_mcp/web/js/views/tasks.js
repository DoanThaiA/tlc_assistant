/* Công việc, nhắc việc và hàng đợi gửi tin. */
import {
  $, api, closeModal, confirmBox, debounce, fail, fmtDateTime, fromLocalInput, h, isAdmin, openModal, qs,
  toLocalInput, toast,
} from "../core.js";
import { messageDetail } from "./messages.js";
import { clip } from "./replies.js";
import { reportDetail } from "./reports.js";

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
export const WEEKDAY_OPTS = [[1, "T2"], [2, "T3"], [3, "T4"], [4, "T5"], [5, "T6"], [6, "T7"], [7, "CN"]];
/* Nhóm việc: [mã, nhãn, loại việc có trong nhóm, loại chọn sẵn khi thêm việc]. Nhóm nào gồm việc nào: tasks/store.py SCOPES */
const SCOPES = [
  ["mine", "Việc của tôi", ["sep_can_lam", "nhac_hen"], "sep_can_lam"],
  ["given", "Việc đã giao", ["giao_viec", "tro_ly_lam", "nhac_hen"], "giao_viec"],
  ["waiting", "Chờ phản hồi", ["cho_phan_hoi"], "cho_phan_hoi"],
  ["all", "Tất cả", Object.keys(TASK_TYPE), "giao_viec"],
];
const SCOPE_NOTE = {
  mine: "Việc chờ CEO duyệt, quyết và lịch hẹn cần nhắc CEO.",
  given: "Việc giao cho nhân viên, cho trợ lý, và lời nhắc gửi vào nhóm.",
  waiting: "Đang chờ khách, đối tác, ngân hàng trả lời. Người ghi ở cột Người làm là người theo dõi.",
  all: "Mọi việc trợ lý ghi nhận.",
};
const taskFilter = { scope: null, status: "active", type: "", q: "", assignee: "", offset: 0, limit: 50 };
const outboxFilter = { status: "pending", offset: 0, limit: 50 };

function taskStatusBadge(t) {
  if (t.overdue) return h("span", { class: "badge danger" }, "Quá hạn");
  const [l, c] = TASK_STATUS[t.status] || [t.status, ""];
  return h("span", { class: "badge " + c }, l);
}
export function outboxBadge(o) {
  const [l, c] = OUTBOX_STATUS[o.status] || [o.status, ""];
  return h("span", { class: "badge " + c, title: o.error || null }, l);
}
export function statCard(label, value, tone, sub, onclick, active) {
  return h("button", { type: "button", class: "panel panel-pad card mode-card" + (active ? " active" : ""), onclick },
    h("div", { class: "label" }, h("span", { class: "dot " + (tone || "muted") }), label),
    h("div", { class: "value" }, value ?? 0),
    sub ? h("div", { class: "sub" }, sub) : null);
}
export function pagerFor(box, f, total, reload) {
  const from = total ? f.offset + 1 : 0;
  const to = Math.min(f.offset + f.limit, total);
  box.replaceChildren(h("span", { class: "muted" }, `${from}–${to} / ${total}`),
    h("div", { class: "btns" },
      h("button", { class: "btn sm", type: "button", disabled: f.offset <= 0, onclick: () => { f.offset = Math.max(0, f.offset - f.limit); reload(); } }, "‹ Trước"),
      h("button", { class: "btn sm", type: "button", disabled: to >= total, onclick: () => { f.offset += f.limit; reload(); } }, "Sau ›")));
}

export async function viewTasks(root) {
  const f = taskFilter;
  f.scope ??= isAdmin() ? "mine" : "all";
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
  const scopeBox = h("div", { class: "seg-group", role: "group", "aria-label": "Nhóm việc" });
  const scopeNote = h("p", { class: "muted small" });
  const typeSelect = h("select", { onchange: set("type") });
  const typeField = h("label", { class: "field" }, "Loại", typeSelect);
  const assigneeInput = h("input", { type: "search", value: f.assignee, placeholder: "tên", oninput: debounce(set("assignee")) });
  const assigneeField = h("label", { class: "field" }, "Người làm", assigneeInput);
  const pickScope = (v) => { Object.assign(f, { scope: v, type: "", assignee: "", offset: 0 }); assigneeInput.value = ""; renderScope(); load(); };
  function renderScope(counts) {
    scopeBox.replaceChildren(...SCOPES.map(([v, l]) => h("button", { type: "button", class: "btn" + (f.scope === v ? " primary" : ""),
      "aria-pressed": f.scope === v ? "true" : "false", onclick: () => pickScope(v) },
    v === "mine" && !isAdmin() ? "Việc của CEO" : l, counts ? h("span", { class: "seg-n" }, counts[v]) : null)));
    if (counts) return;
    const types = SCOPES.find(([v]) => v === f.scope)[2];
    scopeNote.textContent = SCOPE_NOTE[f.scope];
    typeField.hidden = types.length < 2;
    assigneeField.hidden = f.scope === "mine";
    typeSelect.replaceChildren(h("option", { value: "" }, "Tất cả"),
      ...types.map((v) => h("option", { value: v, selected: v === f.type, title: TASK_TYPE_DESC[v] }, TASK_TYPE[v])));
  }
  renderScope();
  const toolbar = h("div", { class: "toolbar" }, seg,
    typeField, assigneeField,
    h("label", { class: "field grow" }, "Tìm việc (không cần dấu)",
      h("input", { type: "search", value: f.q, placeholder: "vd: bao gia hoa phat", oninput: debounce(set("q")) })));

  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Công việc & nhắc việc"),
      h("div", { class: "actions" }, h("button", { class: "btn primary", type: "button", onclick: () => taskForm({ type: SCOPES.find(([v]) => v === f.scope)[3], priority: "normal" }, load) }, "+ Thêm việc"))),
    h("p", { class: "muted" }, "Việc trợ lý ghi nhận từ nhóm Zalo, email và lệnh của CEO. Máy chủ tự nhắc theo hạn (trước hạn, sáng ngày đến hạn), "
      + "báo CEO việc quá hạn, gửi điểm việc buổi sáng và tổng kết cuối ngày. CEO nhắn \"xong #id\", \"dời #id sang thứ 6\" để cập nhật."),
    scopeBox, scopeNote,
    statsBox,
    h("div", { class: "panel" }, toolbar, tableBox, pager),
    h("div", { class: "spacer" }),
    settingsBox);

  async function load() {
    tableBox.replaceChildren(h("div", { class: "empty" }, "Đang tải…"));
    const params = { scope: f.scope === "all" ? "" : f.scope, type: f.type, q: f.q, assignee: f.assignee, limit: f.limit, offset: f.offset };
    if (f.status === "needs_confirm") Object.assign(params, { status: "active", needs_confirm: 1 });
    else params.status = f.status;
    let data;
    try { data = await api("GET", "/api/tasks" + qs(params)); } catch (e) { fail(e); return; }
    const s = data.stats;
    renderScope(s.by_scope);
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
        ? f.scope === "mine" ? "Không có việc nào chờ CEO." : f.scope === "waiting" ? "Không chờ ai trả lời." : "Chưa có việc nào đang mở. Trợ lý tự ghi nhận khi sếp giao việc trong nhóm Zalo / email, hoặc bấm “+ Thêm việc”."
        : "Không có việc nào khớp bộ lọc."));
      return;
    }
    tableBox.replaceChildren(h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "#"), h("th", {}, "Việc"), f.scope === "mine" ? null : h("th", {}, "Người làm"), h("th", {}, "Hạn"),
        h("th", {}, "Nhắc"), h("th", {}, "Trạng thái"), h("th", {}))),
      h("tbody", {}, data.tasks.map((t) => h("tr", { class: "clickable", onclick: (e) => { if (!e.target.closest("button")) taskDetail(t.id, load); } },
        h("td", { class: "muted nowrap" }, `#${t.id}`),
        h("td", { class: "subject" },
          h("div", { class: "title" }, t.priority === "high" ? h("span", { class: "badge danger" }, "Gấp") : null, " ", t.title),
          f.scope === "mine" && t.needs_confirm ? h("span", { class: "badge warn" }, "Cần xác nhận") : null,
          h("div", { class: "preview" }, [TASK_TYPE[t.type] || t.type, TASK_SOURCE[t.source] || t.source,
            t.conversation ? "nhóm " + t.conversation : null, t.assigner ? (t.type === "sep_can_lam" ? `${t.assigner} trình` : "giao bởi " + t.assigner) : null].filter(Boolean).join(" · "))),
        f.scope === "mine" ? null : h("td", {}, t.assignee || h("span", { class: "muted" }, "—"),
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

export async function taskDetail(id, onChange) {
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

export async function taskForm(t, onSaved) {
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
      "Có tin Zalo / email mới thì trợ lý ghi nhận việc được giao. 0 = tắt"),
    h("label", {}, "Ai gửi tin trong hàng đợi", h("select", { name: "outbox_sender" },
      h("option", { value: "extension", selected: p.outbox_sender === "extension" }, "Chrome extension"),
      h("option", { value: "claude", selected: p.outbox_sender === "claude" }, "Claude in Chrome (chỉ khi còn lượt định kỳ trên máy)"))),
    h("label", {}, "Hội thoại nhận nhắc của CEO", h("select", { name: "ceo_conversation" },
      h("option", { value: "" }, `(tự động${data.ceo_conversation ? ": " + data.ceo_conversation : ""})`),
      directs.map((c) => h("option", { value: c.name, selected: c.name === p.ceo_conversation }, c.name)))),
    h("label", { class: "full" }, "Người được ra lệnh nhắn hộ / giao việc cho trợ lý (ngoài CEO)",
      h("textarea", { name: "commanders", rows: 2, class: "short", value: (p.commanders || []).join("\n"), placeholder: "Mỗi dòng một tên hiển thị trên Zalo" }),
      h("span", { class: "muted small" }, `Hiện tại: ${data.commanders.join(", ") || "chưa có — khai báo hội thoại nhắn riêng với CEO (bật trả lời) ở tab Nhóm Zalo"}`)),
    h("div", { class: "full muted small" },
      `Bộ hẹn giờ: ${data.scheduler ? "đang chạy" : "đang tắt (TASK_SCHEDULER=0)"} · Trợ lý tự động (việc của trợ lý, quét việc): `
      + (data.routine_webhook ? "đang bật" : "đang tắt. Đặt ASSISTANT_AUTOMATION=1 hoặc ROUTINE_WEBHOOK_URL để việc của trợ lý và quét việc tự chạy")),
    h("details", { class: "full" }, h("summary", {}, "Chỉ dùng khi nối routine Claude bên ngoài"),
      h("div", { class: "page-head" }, h("strong", {}, "Hướng dẫn dán vào ô Instructions"),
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

export async function viewOutbox(root) {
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
