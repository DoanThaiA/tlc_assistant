/* Zalo mô phỏng (chỉ khi demo): đóng vai nhân viên hoặc CEO nhắn trong nhóm, xem trợ lý trả lời, ghi việc, gửi báo cáo. */
import { api, fail, h, hooks, initials, pad, state } from "../core.js";
import { icon } from "../icons.js";
import { taskDetail } from "./tasks.js";

const time = (iso) => { const d = new Date(iso); return `${pad(d.getHours())}:${pad(d.getMinutes())}`; };
const day = (iso) => { const d = new Date(iso); return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}`; };
const POLL = 1500;

function foundChip(f) {
  if (f.type === "hotline") return h("span", { class: "found" }, icon("alert"), `Đã ghi ca Hotline: ${f.text}`);
  return h("button", { class: "found", type: "button", onclick: () => taskDetail(f.id, () => {}) }, icon("task"),
    `Đã ghi việc: ${f.text}` + (f.assignee ? `, ${f.assignee}` : "") + (f.due ? `, hạn ${f.due}` : "") + (f.needs_confirm ? " (cần xác nhận)" : ""));
}

export async function viewZaloSim(root) {
  const data = await api("GET", "/api/demo/zalo");
  const preset = state.zalosim || {};
  state.zalosim = null;
  let current = data.conversations.find((c) => c.name === preset.conversation) || data.conversations[0];
  let shown = "";
  let typing = null; // {after: khoá tin cuối lúc gửi} khi đang đợi trợ lý

  const list = h("ul", { class: "sim-list" });
  const log = h("div", { class: "sim-log" });
  const head = h("header", { class: "sim-head" });
  const samples = h("div", { class: "sim-samples" });
  const who = h("select", { "aria-label": "Đang đóng vai" });
  const input = h("textarea", { rows: 2, placeholder: "Nhắn như trên Zalo", "aria-label": "Tin nhắn", maxLength: 2000 });

  function drawList() {
    list.replaceChildren(...data.conversations.map((c) => h("li", {}, h("button", { type: "button", class: c.id === current.id ? "active" : "", onclick: () => pick(c) },
      h("span", { class: "avatar" }, icon(c.kind === "direct" ? "chat" : "people")),
      h("span", { class: "sim-item" }, h("b", {}, c.kind === "direct" ? "CEO và trợ lý" : c.name),
        h("span", { class: "muted small" }, c.last ? `${c.last.who.split(" ").pop()}: ${c.last.text}` : "Chưa có tin")),
      c.reply ? h("span", { class: "badge primary" }, "Trả lời") : h("span", { class: "badge" }, "Chỉ đọc")))));
  }

  function pick(c, sender) {
    current = c;
    shown = "";
    typing = null;
    drawList();
    head.replaceChildren(h("div", {}, h("h1", {}, c.kind === "direct" ? "CEO và trợ lý" : c.name), h("p", { class: "muted small" }, c.note)));
    const rows = data.samples[c.name] || [];
    const people = c.kind === "direct" ? [{ name: data.ceo, role: "CEO" }] : [{ name: data.ceo, role: "CEO" }, ...data.people];
    const chosen = sender || (rows[0] && rows[0].sender) || people[0].name;
    who.replaceChildren(...people.map((p) => h("option", { value: p.name, selected: p.name === chosen }, `${p.name} (${p.role})`)));
    samples.replaceChildren(...(rows.length ? [h("span", { class: "muted small" }, "Tin mẫu:")] : []),
      ...rows.map((s) => h("button", { type: "button", title: s.text, onclick: () => { who.value = s.sender; input.value = s.text; input.focus(); } }, `${s.sender.split(" ").pop()}: ${s.text}`)));
    log.replaceChildren();
    load();
  }

  async function load() {
    const id = current.id;
    const r = await api("GET", `/api/demo/zalo/${id}`);
    if (id !== current.id || !root.isConnected) return;
    const last = r.messages.at(-1);
    current.last = last && { who: last.who, text: last.text };
    if (typing && last && last.kind === "assistant" && last.key !== typing.after) typing = null;
    if (typing && Date.now() - typing.at > 20000) typing = null;
    const mark = JSON.stringify([r.messages.map((m) => [m.key, m.found, m.waiting]), !!typing]);
    if (mark === shown) return;
    shown = mark;
    const near = log.scrollHeight - log.scrollTop - log.clientHeight < 160 || !log.childElementCount;
    let lastDay = "";
    log.replaceChildren(...r.messages.flatMap((m) => {
      const d = day(m.at);
      const mine = m.who === who.value;
      const bot = m.kind === "assistant";
      const row = h("div", { class: "sim-row" + (mine ? " mine" : "") + (bot ? " bot" : "") },
        mine ? null : h("span", { class: "avatar" }, bot ? icon("spark") : initials(m.who)),
        h("div", {},
          h("div", { class: "sim-meta" }, mine ? "" : `${m.who} `, time(m.at), bot && m.about ? `, ${m.about.toLowerCase()}` : ""),
          h("div", { class: "sim-bubble" }, m.text),
          (m.found || []).map(foundChip)));
      const out = d === lastDay ? [row] : [h("div", { class: "sim-day" }, d), row];
      lastDay = d;
      return out;
    }), typing ? h("div", { class: "sim-row bot" }, h("span", { class: "avatar" }, icon("spark")), h("div", { class: "sim-bubble dots", "aria-label": "Trợ lý đang soạn" }, h("i"), h("i"), h("i"))) : "");
    if (near) log.scrollTop = log.scrollHeight;
    drawList();
  }

  async function send() {
    const text = input.value.trim();
    if (!text) return;
    try {
      const before = (await api("GET", `/api/demo/zalo/${current.id}`)).messages.at(-1);
      await api("POST", `/api/demo/zalo/${current.id}/send`, { sender: who.value, text });
      input.value = "";
      if (current.reply) typing = { after: before && before.key, at: Date.now() };
      log.scrollTop = log.scrollHeight;
      await load();
      log.scrollTop = log.scrollHeight;
    } catch (e) { fail(e); }
  }
  who.addEventListener("change", () => { shown = ""; load().catch(fail); });
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });

  root.append(h("div", { class: "sim" },
    h("aside", { class: "sim-side" }, h("h2", {}, "Zalo mô phỏng"),
      h("p", { class: "muted small" }, "Thay cho Zalo thật khi trình bày. Không tin nào ra ngoài máy này."), list),
    h("section", { class: "sim-main" }, head, log,
      h("form", { class: "sim-foot", onsubmit: (e) => { e.preventDefault(); send(); } }, samples,
        h("label", { class: "sim-who" }, "Đang đóng vai", who),
        h("div", { class: "composer" }, input, h("button", { class: "btn primary icon", type: "submit", title: "Gửi" }, icon("up")))))));
  pick(current, preset.sender);
  if (preset.text) { input.value = preset.text; input.focus(); }
  const timer = setInterval(() => { if (!document.hidden) load().catch(() => {}); }, POLL);
  hooks.leave.push(() => clearInterval(timer));
}
