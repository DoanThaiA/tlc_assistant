/* Tin Zalo đã thu thập. */
import {
  $, WEEKDAYS, addDays, api, catLabel, catName, catSelect, closeModal, confirmBox, debounce, fail, fmtDate,
  fmtDateTime, h, openModal, qs, route, state, tagChips, toast,
} from "../core.js";
import { clip, replyDetail } from "./replies.js";

const msgFilter = { q: "", conversation_id: "", sender: "", category: "", important: "", has_images: "",
  date_from: "", date_to: "", offset: 0, limit: 50 };
const IMG_STATUS = {
  ok: ["Đã đọc chữ", "ok"], no_text: ["Không có chữ", ""], described: ["Chỉ có mô tả", ""],
  ocr_pending: ["Đang OCR", "primary"], downloading: ["Đang tải", "primary"],
  download_failed: ["Không tải được", "warn"], no_ocr: ["Chưa OCR", "warn"], error: ["Lỗi OCR", "danger"],
};

/** Mở trang tin nhắn đã thu thập với bộ lọc cho sẵn. */
export function showMessages(filter) {
  Object.assign(msgFilter, { q: "", conversation_id: "", sender: "", category: "", important: "", has_images: "",
    date_from: "", date_to: "", offset: 0 }, filter);
  closeModal();
  if (location.hash === "#/messages") route(); else location.hash = "#/messages";
}

export async function viewMessages(root) {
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
        card("Ảnh trong tin", st.images, "bảng tính, chứng từ… (trợ lý đọc được chữ trong ảnh)")),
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

export async function messageDetail(id, onChange) {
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
            i.source ? h("span", { class: "muted small" }, i.source === "ocr" ? "đọc bằng OCR" : "trợ lý đọc") : null,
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
