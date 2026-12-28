/* Markdown rút gọn cho câu trả lời của trợ lý -> DOM an toàn: tiêu đề, danh sách, bảng, **đậm**, `mã`, liên kết.
   Liên kết đặc biệt: email:ID, zalo:ID, task:ID, meeting:ID, customer:ID, journal:ID mở nguồn ngay tại chỗ; page:ten mở trang trong ứng dụng. */
import { fail, h } from "./core.js";
import { customerDetail } from "./views/customers.js";
import { journalDetail } from "./views/journal.js";
import { meetingDetail } from "./views/meetings.js";
import { messageDetail } from "./views/messages.js";
import { reportDetail } from "./views/reports.js";
import { taskDetail } from "./views/tasks.js";

const OPEN = {
  email: reportDetail, zalo: messageDetail, task: taskDetail, meeting: meetingDetail, customer: customerDetail, journal: journalDetail,
};

/** Mở email / tin Zalo / việc nguồn trong hộp thoại. */
export function openSource(kind, id) {
  Promise.resolve(OPEN[kind](Number(id))).catch(fail);
}

function link(label, target) {
  const m = target.match(/^(email|zalo|task|meeting|customer|journal):(\d+)$/);
  if (m) {
    return h("button", { type: "button", class: "src " + m[1], title: "Mở nguồn", onclick: () => openSource(m[1], m[2]) }, label);
  }
  if (/^page:\w+(\/\w+)?$/.test(target)) return h("a", { href: "#/" + target.slice(5) }, label);
  if (/^(https?:\/\/|mailto:)/.test(target)) return h("a", { href: target, target: "_blank", rel: "noopener noreferrer" }, label);
  return document.createTextNode(label);
}

function inline(text) {
  const out = [];
  const rx = /\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^)\s]+)\)/g;
  let last = 0;
  for (let m = rx.exec(text); m; m = rx.exec(text)) {
    if (m.index > last) out.push(text.slice(last, m.index));
    if (m[1] != null) out.push(h("strong", {}, inline(m[1])));
    else if (m[2] != null) out.push(h("code", {}, m[2]));
    else out.push(link(m[3], m[4]));
    last = rx.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const cells = (line) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());

function table(rows) {
  const align = cells(rows[1]).map((c) => (/^-+:$/.test(c) ? "num" : ""));
  const row = (tag, line) => h("tr", {}, cells(line).map((c, i) => h(tag, { class: align[i] || null }, inline(c))));
  return h("div", { class: "table-wrap" }, h("table", {},
    h("thead", {}, row("th", rows[0])), h("tbody", {}, rows.slice(2).map((r) => row("td", r)))));
}

export function markdown(text) {
  const lines = text.replace(/\r/g, "").split("\n");
  const root = h("div", { class: "md" });
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i += 1; continue; }
    const head = line.match(/^(#{1,4})\s+(.*)/);
    if (head) { root.append(h("h3", {}, inline(head[2]))); i += 1; continue; }
    if (line.trim().startsWith("|") && /^\s*\|?[\s:|-]+$/.test(lines[i + 1] || "") && (lines[i + 1] || "").includes("-")) {
      const rows = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) rows.push(lines[i++]);
      root.append(table(rows));
      continue;
    }
    const item = /^\s*(?:[-*•]|\d+[.)])\s+/;
    if (item.test(line)) {
      const list = h(/^\s*\d/.test(line) ? "ol" : "ul", {});
      while (i < lines.length && item.test(lines[i])) {
        let body = lines[i++].replace(item, "");
        while (i < lines.length && /^\s{2,}\S/.test(lines[i]) && !item.test(lines[i])) body += " " + lines[i++].trim();
        list.append(h("li", {}, inline(body)));
      }
      root.append(list);
      continue;
    }
    const para = [];
    while (i < lines.length && lines[i].trim() && !item.test(lines[i]) && !/^#{1,4}\s/.test(lines[i]) && !lines[i].trim().startsWith("|")) {
      para.push(lines[i++]);
    }
    if (!para.length) para.push(lines[i++]);
    root.append(h("p", {}, para.flatMap((l, n) => (n ? [h("br"), ...inline(l)] : inline(l)))));
  }
  return root;
}
