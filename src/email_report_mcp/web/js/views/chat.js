/* Trợ lý AI: hội thoại trực tiếp, thấy từng bước tra cứu, thẻ biểu đồ / việc / thư nháp, và thẻ chờ duyệt trước khi hành động. */
import { chart } from "../charts.js";
import { $, api, closeModal, confirmBox, debounce, fail, h, hooks, isAdmin, openModal, qs, state, toast } from "../core.js";
import { icon } from "../icons.js";
import { markdown, openSource } from "../markdown.js";
import { canListen, hasVietnameseVoice, listen, speak } from "../speech.js";
import { exportButtons } from "../ui.js";
import { taskDetail } from "./tasks.js";

const IDEAS = [
  ["trend", "Nắm tình hình", ["Hôm nay có gì cần chú ý?", "Rủi ro lớn nhất hiện nay là gì?", "Tháng này có đạt mục tiêu doanh thu không?"]],
  ["search", "Đào sâu một chuyện", ["Vì sao doanh số miền Trung giảm?", "SunEye 22W lỗi ra sao?", "Công nợ quá hạn đang nằm ở ai?"]],
  ["calendar", "Họp và quyết định", ["Lịch hôm nay của tôi có gì?", "Chuẩn bị cuộc họp với NPP Thành Công", "Quyết định nào tới lúc nhìn lại?"]],
  ["radar", "Thử trước khi quyết", ["Nếu giãn khoản Minh Phát 2 tuần thì sao?", "Nếu ngừng bán cho Thành Công thì ảnh hưởng thế nào?", "Dòng tiền 4 tuần tới thế nào?"]],
  ["bolt", "Giao việc, nhắn tin", ["Giao Long gửi bảng công nợ miền Trung trước 17h ngày mai", "Nhắn nhóm Kinh doanh: gửi kế hoạch tuần trước 10h sáng mai", "Mỗi sáng 7h gửi anh điểm tin công nợ"]],
  ["task", "Chuẩn bị, dọn việc", ["Chuẩn bị nội dung họp giao ban", "Lọc email đang chờ", "Hôm qua ai chưa nộp báo cáo?"]],
];
const STAFF_IDEAS = [   // tài khoản thường: không gợi ý câu hỏi về dữ liệu riêng của CEO
  ["trend", "Nắm tình hình", ["Việc nào quá hạn?", "Hôm qua ai chưa nộp báo cáo?"]],
  ["search", "Đào sâu một chuyện", ["SunEye 22W lỗi ra sao?", "Ca Hotline nào chưa ai phản hồi?"]],
  ["task", "Dọn việc", ["Lọc email đang chờ"]],
];
const APPROVE = {
  send_zalo: "Gửi tin", create_tasks: "Ghi việc", update_task: "Cập nhật việc", filter_emails: "Lọc email",
  save_report_schedule: "Đặt lịch", save_business_metrics: "Lưu số liệu", save_meeting: "Đồng ý", save_meeting_minutes: "Lưu biên bản",
  save_journal: "Ghi vào sổ", save_customer: "Lưu khách", save_cash_plan: "Lưu kế hoạch",
};
const ACTION_ICON = { send_zalo: "send", create_tasks: "task", update_task: "task", filter_emails: "inbox", save_report_schedule: "clock", save_business_metrics: "trend",
  save_meeting: "calendar", save_meeting_minutes: "note", save_journal: "note", save_customer: "building", save_cash_plan: "trend" };

/* ------------------------------------------------------------------ */
/* Thẻ hiển thị                                                        */
/* ------------------------------------------------------------------ */
async function copy(text, label = "Đã sao chép") {
  try { await navigator.clipboard.writeText(text); toast(label); } catch { toast("Trình duyệt không cho sao chép", true); }
}

function tasksCard(card) {
  return h("div", { class: "card-box" },
    h("h3", {}, card.title || "Công việc"),
    h("ul", { class: "task-rows" }, card.items.map((t) => h("li", {},
      h("button", { type: "button", onclick: () => taskDetail(t.id, () => {}) },
        h("span", { class: "task-main" }, h("b", {}, t.title), h("span", { class: "muted small" }, [t.assignee, `#${t.id}`].filter(Boolean).join(", "))),
        h("span", { class: "due" + (t.overdue ? " late" : "") }, t.due_label ? (t.overdue ? "Quá hạn " : "") + t.due_label : "Chưa có hạn"))))));
}

function emailCard(card) {
  const body = h("textarea", { value: card.body, rows: Math.min(18, card.body.split("\n").length + 2), "aria-label": "Nội dung thư" });
  const subject = h("input", { value: card.subject, "aria-label": "Tiêu đề thư" });
  return h("div", { class: "card-box" },
    h("h3", {}, "Thư nháp"),
    h("div", { class: "mail-line" }, h("span", {}, "Tới"), h("span", {}, card.to || "Chưa có người nhận")),
    h("div", { class: "mail-line" }, h("span", {}, "Tiêu đề"), subject),
    body,
    h("div", { class: "card-actions" },
      h("button", { class: "btn sm primary", type: "button", onclick: () => copy(body.value, "Đã sao chép thư") }, icon("copy"), "Sao chép"),
      h("button", { class: "btn sm", type: "button", onclick: () => {
        location.href = `mailto:${encodeURIComponent(card.to || "")}?subject=${encodeURIComponent(subject.value)}&body=${encodeURIComponent(body.value)}`;
      } }, icon("mail"), "Mở ứng dụng thư")));
}

function meetingsCard(card) {
  return h("div", { class: "card-box" },
    h("h3", {}, card.title || "Lịch họp"),
    h("ul", { class: "task-rows" }, card.items.map((m) => h("li", {}, h("button", { type: "button", onclick: () => openSource("meeting", m.id) },
      h("span", { class: "task-main" }, h("b", {}, m.title), h("span", { class: "muted small" }, [m.place, m.attendees.slice(0, 4).join(", ")].filter(Boolean).join(", "))),
      h("span", { class: "due" + (m.clash ? " late" : "") }, m.when + (m.clash ? ", trùng giờ" : "")))))));
}

function documentCard(card) {
  const body = h("textarea", { value: card.body, rows: Math.min(20, card.body.split("\n").length + 2), "aria-label": "Nội dung văn bản" });
  return h("div", { class: "card-box" }, h("h3", {}, card.subject || "Văn bản nháp"), body,
    h("div", { class: "card-actions" },
      h("button", { class: "btn sm primary", type: "button", onclick: () => copy(body.value, "Đã sao chép văn bản") }, icon("copy"), "Sao chép"),
      exportButtons((format) => ["/api/assistant/export", { format, title: card.subject, text: body.value }])));
}

function cardNode(card) {
  if (card.type === "meetings") return meetingsCard(card);
  if (card.type === "document") return documentCard(card);
  if (card.type === "chart") return h("div", { class: "card-box" }, chart(card));
  if (card.type === "tasks") return tasksCard(card);
  return emailCard(card);
}

/** Tên file khi tải câu trả lời: tên hội thoại đang mở. */
const docTitle = () => $(".chat-title")?.textContent || "Trả lời của trợ lý";

function userNode(item) { return h("div", { class: "msg-user" }, item.text); }

function textNode(item) {
  const read = hasVietnameseVoice() ? h("button", { type: "button", class: "btn ghost sm", onclick: () => {
    read.lastChild.textContent = speak(item.text, () => { read.lastChild.textContent = "Đọc"; }) ? "Dừng" : "Đọc";
  } }, icon("sound"), "Đọc") : null;
  return h("div", { class: "msg-bot" }, markdown(item.text),
    h("div", { class: "msg-tools" },
      h("button", { type: "button", class: "btn ghost sm", onclick: () => copy(item.text.replace(/\]\((email|zalo|task|meeting|customer|journal|page):[\w/]+\)/g, "]")) }, icon("copy"), "Sao chép"),
      item.text.length > 400 ? exportButtons((format) => ["/api/assistant/export", { format, title: docTitle(), text: item.text }], "btn ghost sm") : null, read));
}

function errorNode(item) {
  return h("div", { class: "msg-error" + (item.stopped ? " soft" : "") }, icon(item.stopped ? "stop" : "alert"), h("span", {}, item.text));
}

function stepNode(s) {
  const mark = s.status === "running" ? h("span", { class: "spinner" }) : icon(s.status === "failed" ? "close" : "check");
  return h("li", { class: "step " + s.status }, mark, h("span", {}, s.label, s.note ? h("span", { class: "muted small" }, ` ${s.note}`) : null));
}

/** Thẻ hành động: chưa duyệt thì chưa có gì xảy ra. */
function actionNode(item, onDecide) {
  const v = item.view || {};
  const waiting = item.status === "pending";
  const edit = waiting && v.text != null && (item.editable || []).includes("text")
    ? h("textarea", { value: v.text, rows: Math.min(12, v.text.split("\n").length + 1), "aria-label": "Nội dung, sửa được trước khi duyệt" }) : null;
  const buttons = h("div", { class: "card-actions" });
  if (waiting) {
    const decide = async (approve) => {
      buttons.querySelectorAll("button").forEach((b) => { b.disabled = true; });
      try { await onDecide(item, approve, edit ? { text: edit.value } : undefined); } catch (e) {
        fail(e);
        buttons.querySelectorAll("button").forEach((b) => { b.disabled = false; });
      }
    };
    buttons.append(
      h("button", { class: "btn primary", type: "button", onclick: () => decide(true) }, icon("check"), APPROVE[item.tool] || "Duyệt"),
      h("button", { class: "btn", type: "button", onclick: () => decide(false) }, "Bỏ qua"));
  }
  const END = { done: ["check", "Đã duyệt và thực hiện"], rejected: ["close", "Đã bỏ qua"], skipped: ["close", "Chưa duyệt, không thực hiện"],
    failed: ["alert", "Không thực hiện được"] };
  return h("div", { class: "action " + item.status },
    h("div", { class: "action-head" }, icon(ACTION_ICON[item.tool] || "bolt"), h("b", {}, v.title || "Hành động"),
      waiting ? h("span", { class: "badge warn" }, "Chờ duyệt") : null),
    (v.rows || []).length ? h("dl", {}, v.rows.flatMap(([k, val]) => [h("dt", {}, k), h("dd", {}, val)])) : null,
    edit || (v.text != null ? h("pre", { class: "action-text" }, v.text) : null),
    waiting ? buttons : h("p", { class: "action-end" }, icon(END[item.status][0]), END[item.status][1] + (item.note && item.status === "failed" ? `: ${item.note}` : "")));
}

/* ------------------------------------------------------------------ */
/* Một hội thoại đang mở                                               */
/* ------------------------------------------------------------------ */
class Conversation {
  constructor(log, { onState, onTitle }) {
    this.log = log;
    this.onState = onState;
    this.onTitle = onTitle;
    this.id = null;
    this.nodes = new Map();
    this.steps = new Map();
    this.live = "";
    this.source = null;
  }

  async open(id) {
    const r = await api("GET", `/api/assistant/threads/${id}`);
    this.id = id;
    this.log.replaceChildren();
    r.items.forEach((x) => this.place(x));
    this.onTitle(r.thread);
    if (r.running) this.attach(); else this.idle();
    this.bottom(true);
  }

  async ask(text) {
    const r = await api("POST", "/api/assistant/ask", { text, thread_id: this.id });
    if (this.id == null) { this.id = r.thread.id; this.log.replaceChildren(); history.replaceState(null, "", `#/chat/${this.id}`); }
    this.onTitle(r.thread);
    const items = (await api("GET", `/api/assistant/threads/${this.id}`)).items;
    items.forEach((x) => this.place(x));
    this.attach();
    this.bottom(true);
  }

  attach() {
    this.close();
    this.onState(true);
    this.indicate("Đang đọc câu hỏi");
    const es = this.source = new EventSource(`/api/assistant/threads/${this.id}/stream`);
    es.onmessage = (m) => this.event(JSON.parse(m.data));
    es.onerror = () => { if (es.readyState === EventSource.CLOSED) this.idle(); }; // mất mạng: trình duyệt tự nối lại
  }

  close() { if (this.source) { this.source.close(); this.source = null; } }

  idle() {
    this.close();
    this.indicate(null);
    this.dropLive();
    this.log.querySelectorAll("details.steps").forEach((d) => { d.open = false; });
    this.onState(false);
  }

  event(e) {
    const follow = this.atBottom();
    if (e.type === "done") { this.idle(); this.bottom(follow); return; }
    if (e.type === "thinking") { this.dropLive(); this.indicate("Đang suy nghĩ"); }
    if (e.type === "status") this.indicate(e.text);
    if (e.type === "delta") { this.live += e.text; this.indicate(null); this.drawLive(); }
    if (e.type === "item") {
      if (e.item.kind === "text") this.dropLive();
      this.place(e.item);
      if (e.item.kind === "step" && e.item.status === "running") this.indicate(null);
    }
    this.bottom(follow);
  }

  drawLive() {
    if (this.frame) return;
    this.frame = requestAnimationFrame(() => {
      this.frame = 0;
      if (!this.live) return;
      const follow = this.atBottom();
      const node = h("div", { class: "msg-bot live" }, markdown(this.live));
      if (this.liveNode && this.liveNode.isConnected) this.liveNode.replaceWith(node); else this.log.append(node);
      this.liveNode = node;
      this.bottom(follow);
    });
  }

  dropLive() { this.live = ""; if (this.liveNode) this.liveNode.remove(); this.liveNode = null; }

  indicate(text) {
    if (this.indicator) this.indicator.remove();
    this.indicator = text ? h("div", { class: "thinking" }, h("span", { class: "spinner" }), text) : null;
    if (this.indicator) this.log.append(this.indicator);
  }

  /** Thêm mới hoặc thay đúng chỗ theo id (bước vừa xong, thẻ vừa duyệt). */
  place(item) {
    if (item.kind === "step") { this.placeStep(item); return; }
    const make = { user: userNode, text: textNode, error: errorNode, card: (x) => cardNode(x.card), action: (x) => actionNode(x, (...a) => this.decide(...a)) }[item.kind];
    if (!make) return;
    const old = this.nodes.get(item.id);
    if (old && item.kind !== "action") return; // nội dung đã hiện, không đổi nữa
    const node = make(item);
    if (old) old.replaceWith(node); else this.append(node);
    this.nodes.set(item.id, node);
    if (item.kind === "action") this.drawApproveAll();
  }

  append(node) { if (this.indicator) this.indicator.before(node); else this.log.append(node); }

  placeStep(s) {
    const old = this.steps.get(s.id);
    const row = stepNode(s);
    let group = old && old.closest("details");
    if (old) old.replaceWith(row);
    else {
      const last = this.indicator ? this.indicator.previousElementSibling : this.log.lastElementChild;
      group = last && last.matches("details.steps") ? last : null;
      if (!group) { group = h("details", { class: "steps", open: true }, h("summary", {}), h("ul", {})); this.append(group); }
      group.lastElementChild.append(row);
    }
    this.steps.set(s.id, row);
    const n = group.querySelectorAll(".step").length;
    const busy = group.querySelector(".step.running");
    group.firstElementChild.replaceChildren(busy ? h("span", { class: "spinner" }) : icon("search"), busy ? "Đang tra cứu" : `Đã tra cứu ${n} bước`);
  }

  /** Từ hai thẻ chờ trở lên: một nút duyệt tất cả, đặt ngay dưới thẻ cuối. */
  drawApproveAll() {
    if (this.all) { this.all.remove(); this.all = null; }
    const cards = [...this.log.querySelectorAll(".action.pending")];
    if (cards.length < 2) return;
    this.all = h("div", { class: "approve-all" }, h("button", { class: "btn primary", type: "button", onclick: async (e) => {
      e.target.disabled = true;
      for (const c of cards) if (c.isConnected) { c.querySelector(".btn.primary").click(); await this.settled(c); }
    } }, icon("check"), `Duyệt cả ${cards.length}`));
    cards.at(-1).after(this.all);
  }

  /** Đợi thẻ được thay (đã xử lý) hoặc nút bật lại (lỗi). */
  settled(card) {
    return new Promise((resolve) => {
      const check = () => (!card.isConnected || !card.querySelector(".btn.primary").disabled ? resolve() : setTimeout(check, 60));
      check();
    });
  }

  async decide(item, approve, edits) {
    const r = await api("POST", `/api/assistant/threads/${this.id}/decide`, { item_id: item.id, approve, edits });
    this.place(r.item);
    if (r.running) this.attach();
  }

  async stop() { await api("POST", `/api/assistant/threads/${this.id}/stop`, {}); }

  atBottom() { const s = this.log.parentElement; return s.scrollHeight - s.scrollTop - s.clientHeight < 120; }
  bottom(yes) { if (yes) { const s = this.log.parentElement; s.scrollTop = s.scrollHeight; } }
}

/* ------------------------------------------------------------------ */
/* Trang                                                               */
/* ------------------------------------------------------------------ */
function modeBadge(st) {
  if (st.live) return h("span", { class: "badge ok", title: `Mức suy nghĩ: ${st.effort}` }, `Đang dùng ${st.model}`);
  return h("button", { class: "badge warn", type: "button", onclick: () => openModal({
    title: "Chế độ mô phỏng, chưa nối AI",
    body: h("div", { class: "md" },
      h("p", {}, "Trợ lý đang tra cứu thật trên dữ liệu, nhưng câu trả lời ghép theo khuôn có sẵn, chỉ hiểu các kiểu câu hỏi quen thuộc. Phần duyệt, giao việc, gửi tin, lịch chạy như thật."),
      h("p", {}, "Muốn hỏi tự do, nối Claude trên máy chủ: đăng nhập hoặc đặt khoá trong file .env rồi khởi động lại. Cách làm nằm trong README, mục “Nối Claude”."),
      h("p", { class: "muted" }, "Khoá chỉ nằm trên máy chủ, không nhập vào trang này.")),
    footer: h("button", { class: "btn primary", type: "button", onclick: closeModal }, "Đã hiểu"),
  }) }, icon("alert"), "Chế độ mô phỏng, chưa nối AI");
}

function welcome(ask) {
  return h("div", { class: "welcome" },
    h("h1", {}, "Hỏi như hỏi một trợ lý ngồi cạnh"),
    h("p", { class: "muted" }, "Trợ lý tra email, Zalo, số liệu và bảng việc, luôn dẫn nguồn. Việc gì có tác động ra ngoài đều chờ anh/chị duyệt."),
    h("div", { class: "ideas" }, (isAdmin() ? IDEAS : STAFF_IDEAS).map(([ic, title, list]) => h("section", {}, h("h2", {}, icon(ic), title),
      h("ul", {}, list.map((q) => h("li", {}, h("button", { type: "button", onclick: () => ask(q) }, q))))))));
}

export async function viewChat(root) {
  const openId = Number((location.hash.match(/^#\/chat\/(\d+)/) || [])[1]) || null;
  const status = await api("GET", "/api/assistant/status");
  const log = h("div", { class: "log", "aria-live": "polite" });
  const scroll = h("div", { class: "chat-scroll" }, log);
  const title = h("h1", { class: "chat-title" }, "Hội thoại mới");
  const threadsBox = h("ul", { class: "threads" });
  const input = h("textarea", { rows: 1, placeholder: "Hỏi, hoặc ra lệnh bằng lời", "aria-label": "Tin nhắn cho trợ lý", maxLength: 8000 });
  const send = h("button", { class: "btn primary icon", type: "submit", title: "Gửi" }, icon("up"));
  const stop = h("button", { class: "btn icon", type: "button", title: "Dừng", hidden: true, onclick: () => conv.stop().catch(fail) }, icon("stop"));
  let busy = false;

  const conv = new Conversation(log, {
    onState: (running) => {
      const ended = busy && !running;
      busy = running;
      send.hidden = running;
      stop.hidden = !running;
      if (ended) loadThreads();
    },
    onTitle: (t) => { title.textContent = t.title; pin.lastChild.textContent = t.pinned ? "Bỏ ghim" : "Ghim"; pin.value = t.pinned ? "1" : ""; markCurrent(); tools.hidden = false; },
  });
  hooks.leave.push(() => { conv.close(); if ("speechSynthesis" in window) speechSynthesis.cancel(); });

  async function ask(text) {
    if (busy || !text.trim()) return;
    busy = true;
    try { await conv.ask(text.trim()); input.value = ""; grow(); loadThreads(); } catch (e) { busy = false; fail(e); }
  }

  /* ----- Ô nhập ----- */
  const grow = () => { input.style.height = "auto"; input.style.height = `${Math.min(200, input.scrollHeight)}px`; };
  input.addEventListener("input", grow);
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask(input.value); } });
  let stopListening = null;
  const mic = canListen ? h("button", { class: "btn ghost icon", type: "button", title: "Nói", onclick: () => {
    if (stopListening) { stopListening(); return; }
    mic.classList.add("on");
    stopListening = listen((t) => { input.value = t; grow(); }, (err) => { stopListening = null; mic.classList.remove("on"); if (err) toast(err, true); input.focus(); });
  } }, icon("mic")) : null;
  const composer = h("form", { class: "composer", onsubmit: (e) => { e.preventDefault(); ask(input.value); } }, input, mic, stop, send);

  /* ----- Danh sách hội thoại ----- */
  const search = h("input", { type: "search", placeholder: "Tìm hội thoại", "aria-label": "Tìm hội thoại", oninput: debounce(() => loadThreads()) });
  function markCurrent() {
    threadsBox.querySelectorAll("a").forEach((a) => a.classList.toggle("active", a.dataset.id === String(conv.id)));
  }
  async function loadThreads() {
    try {
      const { threads } = await api("GET", "/api/assistant/threads" + qs({ q: search.value, limit: 60 }));
      threadsBox.replaceChildren(...threads.map((t) => h("li", {}, h("a", { href: `#/chat/${t.id}`, dataset: { id: t.id }, title: t.title },
        t.pinned ? icon("pin") : null, h("span", {}, t.title)))));
      if (!threads.length) threadsBox.append(h("li", { class: "muted small" }, search.value ? "Không có hội thoại khớp." : "Chưa có hội thoại nào."));
      markCurrent();
    } catch (e) { fail(e); }
  }
  async function update(changes) {
    try { conv.onTitle(await api("PUT", `/api/assistant/threads/${conv.id}`, changes)); loadThreads(); } catch (e) { fail(e); }
  }
  const pin = h("button", { class: "btn ghost sm", type: "button", onclick: () => update({ pinned: !pin.value }) }, icon("pin"), "Ghim");
  function rename() {
    const name = h("input", { value: title.textContent, maxLength: 120, "aria-label": "Tên hội thoại" });
    const form = h("form", { id: "rename-thread", onsubmit: (e) => { e.preventDefault(); if (name.value.trim()) { closeModal(); update({ title: name.value.trim() }); } } }, name);
    openModal({ title: "Đổi tên hội thoại", body: form, footer: [
      h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), h("button", { class: "btn primary", type: "submit", form: "rename-thread" }, "Lưu")] });
    name.select();
  }
  const tools = h("div", { class: "chat-tools", hidden: true },
    pin, h("button", { class: "btn ghost sm", type: "button", onclick: rename }, icon("edit"), "Đổi tên"),
    h("button", { class: "btn ghost sm", type: "button", onclick: () => window.print() }, icon("print"), "In"),
    h("button", { class: "btn ghost sm", type: "button", onclick: async () => {
      if (!(await confirmBox("Xoá hội thoại", "Xoá hẳn hội thoại này? Việc, tin nhắn đã duyệt vẫn giữ nguyên."))) return;
      try { await api("DELETE", `/api/assistant/threads/${conv.id}`); location.hash = "#/chat"; } catch (e) { fail(e); }
    } }, icon("trash"), "Xoá"));

  const box = h("div", { class: "chat" },
    h("aside", { class: "chat-side" },
      h("button", { class: "btn block", type: "button", onclick: () => { if (location.hash === "#/chat") hooks.route(); else location.hash = "#/chat"; } }, icon("plus"), "Hội thoại mới"),
      search, threadsBox),
    h("section", { class: "chat-main" },
      h("header", { class: "chat-head" }, title,
        h("button", { class: "btn sm only-small", type: "button", onclick: () => box.classList.toggle("side-open") }, icon("menu"), "Hội thoại"),
        modeBadge(status), tools),
      scroll,
      h("div", { class: "chat-foot" }, composer)));
  scroll.addEventListener("click", () => box.classList.remove("side-open"));
  root.append(box);
  loadThreads();

  const question = state.ask;
  state.ask = null;
  if (openId) await conv.open(openId);
  else {
    log.append(welcome(ask));
    if (question) await ask(question);
  }
  input.focus();
}
