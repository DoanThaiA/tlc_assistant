/* Lịch họp: nhìn cả tuần, đặt lịch có báo trùng giờ và gợi ý giờ trống, hồ sơ đọc trước, biên bản thành việc. */
import { askAssistant } from "../ask.js";
import { change } from "../charts.js";
import { WEEKDAYS, WEEKDAYS_LONG, addDays, api, closeModal, confirmBox, debounce, fail, fileBase64, fmtDate, fmtSize, h, openModal, pad, qs, state, toast } from "../core.js";
import { icon } from "../icons.js";
import { openSource } from "../markdown.js";
import { customerSelect, deleteButton, exportButtons, onSubmit, peoplePicker, reasonText, section, vnd } from "../ui.js";
import { short } from "../charts.js";

const LENGTHS = [[15, "15 phút"], [30, "30 phút"], [45, "45 phút"], [60, "1 giờ"], [90, "1 giờ 30"], [120, "2 giờ"], [180, "3 giờ"]];
const REMIND = [[0, "Không nhắc"], [10, "Trước 10 phút"], [15, "Trước 15 phút"], [30, "Trước 30 phút"], [60, "Trước 1 giờ"], [1440, "Trước 1 ngày"]];
const dm = (iso) => fmtDate(iso).slice(0, 5);
const hm = (iso) => iso.slice(11, 16);
const mondayOf = (iso) => addDays(iso, -((new Date(iso + "T00:00:00").getDay() + 6) % 7));
const minutesOf = (m) => Math.round((new Date(m.end_at) - new Date(m.start_at)) / 60000);
const offset = () => { const o = -new Date().getTimezoneOffset(); return `${o < 0 ? "-" : "+"}${pad(Math.floor(Math.abs(o) / 60))}:${pad(Math.abs(o) % 60)}`; };

export async function viewMeetings(root) {
  const today = state.me.today;
  let monday = mondayOf(today);
  const strip = h("div");
  const board = h("div");
  const label = h("h2", { class: "week-label", "aria-live": "polite" });
  const search = h("input", { type: "search", placeholder: "Tìm theo tên, khách, người dự", "aria-label": "Tìm cuộc họp" });
  const go = (n) => { monday = n ? addDays(monday, n) : mondayOf(today); load(); };
  search.addEventListener("input", debounce(() => load()));
  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Lịch họp"),
      h("div", { class: "actions" },
        h("button", { class: "btn", type: "button", onclick: () => askAssistant("Khi nào tôi rảnh 60 phút?") }, icon("spark"), "Tìm giờ trống"),
        h("button", { class: "btn primary", type: "button", onclick: () => meetingForm(null, load) }, icon("plus"), "Thêm cuộc họp"))),
    strip,
    h("div", { class: "panel" },
      h("div", { class: "toolbar week-bar" },
        h("div", { class: "week-nav" },
          h("button", { class: "btn sm icon", type: "button", "aria-label": "Tuần trước", onclick: () => go(-7) }, icon("left")),
          h("button", { class: "btn sm", type: "button", onclick: () => go(0) }, "Tuần này"),
          h("button", { class: "btn sm icon", type: "button", "aria-label": "Tuần sau", onclick: () => go(7) }, icon("right"))),
        label, h("div", { class: "grow" }), h("div", { class: "field" }, search)),
      board));

  async function load() {
    const q = search.value.trim();
    const [from, to] = q ? [addDays(today, -365), addDays(today, 365)] : [monday, addDays(monday, 6)];
    let d;
    try { d = await api("GET", "/api/meetings" + qs({ from, to, q })); } catch (e) { fail(e); return; }
    label.textContent = q ? `${d.meetings.length} cuộc họp khớp` : `${dm(monday)} – ${fmtDate(to)}`;
    strip.replaceChildren(d.no_minutes.length ? noMinutes(d.no_minutes) : "");
    board.replaceChildren(q ? resultList(d.meetings) : week(d.meetings, d.holidays || []));
  }

  function noMinutes(rows) {
    return h("div", { class: "strip" }, icon("note"),
      h("div", {}, h("b", {}, rows.length === 1 ? "1 cuộc họp đã xong, chưa ghi biên bản" : `${rows.length} cuộc họp đã xong, chưa ghi biên bản`),
        h("div", { class: "strip-items" }, rows.slice(0, 3).map((m) => h("button", { class: "btn sm", type: "button", onclick: () => minutesForm(m, load) }, `${m.title}, ${dm(m.start_at)}`)))));
  }

  function card(m) {
    const mark = m.status === "done" ? ["check", "Có biên bản"] : m.past ? ["note", "Chưa có biên bản"] : m.clash ? ["alert", "Trùng giờ"] : null;
    return h("button", { type: "button", class: "meet " + (m.status !== "planned" ? m.status : m.clash && !m.past ? "clash" : m.past ? "past" : ""), onclick: () => meetingDetail(m.id, load) },
      h("span", { class: "meet-time" }, m.time), h("b", {}, m.title),
      m.place ? h("span", { class: "muted small" }, m.place) : null,
      m.status === "cancelled" ? h("span", { class: "meet-mark" }, "Đã huỷ") : mark ? h("span", { class: "meet-mark" }, icon(mark[0]), mark[1]) : null);
  }

  function week(rows, holidays) {
    const days = [...Array(7)].map((_, i) => addDays(monday, i)).filter((d, i) => i < 6 || d === today || rows.some((m) => m.start_at.startsWith(d)));
    const grid = h("div", { class: "week" }, days.map((d) => {
      const mine = rows.filter((m) => m.start_at.startsWith(d));
      return h("section", { class: "day" + (d === today ? " today" : "") },
        h("header", {}, h("span", {}, WEEKDAYS[new Date(d + "T00:00:00").getDay()]), h("b", {}, dm(d)),
          h("button", { class: "btn ghost sm icon", type: "button", title: "Thêm cuộc họp ngày này", "aria-label": `Thêm cuộc họp ngày ${dm(d)}`, onclick: () => meetingForm({ day: d }, load) }, icon("plus"))),
        mine.map(card), holidays.includes(d) || holidays.includes(d.slice(5)) ? h("p", { class: "badge" }, "Nghỉ lễ") : mine.length ? null : h("p", { class: "muted small" }, "Trống"));
    }));
    grid.style.setProperty("--days", days.length);
    return grid;
  }

  const resultList = (rows) => (rows.length ? h("div", { class: "table-wrap" }, h("table", {},
    h("thead", {}, h("tr", {}, ["Lúc", "Cuộc họp", "Khách", "Người dự", "Trạng thái"].map((t) => h("th", {}, t)))),
    h("tbody", {}, rows.map((m) => h("tr", { class: "clickable", onclick: () => meetingDetail(m.id, load) },
      h("td", { class: "nowrap" }, m.when), h("td", {}, h("b", {}, m.title)), h("td", {}, m.customer || ""), h("td", {}, m.attendees.join(", ")),
      h("td", {}, h("span", { class: "badge " + (m.status === "done" ? "ok" : m.past ? "warn" : "") }, m.past ? "Chưa có biên bản" : m.status_name)))))))
    : h("div", { class: "empty" }, "Không có cuộc họp nào khớp. Thử tên khách hoặc tên người dự."));

  await load();
}

/* ----- Tài liệu đính kèm ----- */
const MAX_FILE = 12 * 1024 * 1024;
const ACCEPT = ".pdf,.doc,.docx,.xls,.xlsx,.xlsm,.pptx,.odt,.ods,.odp,.rtf,.csv,.txt,.md,.htm,.html,.eml,.msg,.zip,.jpg,.jpeg,.png,.webp";

/** Nút chọn file, bỏ file quá lớn. onPick(files) */
function filePicker(label, onPick) {
  const input = h("input", { type: "file", multiple: true, accept: ACCEPT, hidden: true, onchange: () => {
    const files = [...input.files];
    input.value = "";
    files.filter((f) => f.size > MAX_FILE).forEach((f) => toast(`${f.name} quá lớn, tối đa 12 MB`, true));
    const ok = files.filter((f) => f.size <= MAX_FILE);
    if (ok.length) onPick(ok);
  } });
  return h("span", {}, h("button", { class: "btn sm", type: "button", onclick: () => input.click() }, icon("plus"), label), input);
}

/** Gửi lần lượt, file lỗi thì báo và gửi tiếp file sau. Trả số file đã lưu. */
async function upload(id, files) {
  let n = 0;
  for (const f of files) {
    try { await api("POST", `/api/meetings/${id}/files`, { name: f.name, mime_type: f.type, data: await fileBase64(f) }); n++; } catch (e) { fail(e); }
  }
  return n;
}

const fileState = (f) => (f.status === "ok" ? "" : f.status === "ocr_pending" ? "Đang đọc chữ trong ảnh" : `Chưa đọc được: ${f.note || f.status_name}`);

/** Danh sách tài liệu. reload: vẽ lại hồ sơ sau khi thêm, xoá. Trả {el, show(id)} để mở chữ của một file từ chỗ khác. */
function fileList(m, reload) {
  const openers = {};
  const rows = m.files.map((f) => {
    const text = h("pre", { class: "body-text file-text", hidden: true });
    const toggle = async (open) => {
      if (open && !text.textContent) {
        try { text.textContent = (await api("GET", `/api/meetings/files/${f.id}`)).text; } catch (e) { fail(e); return; }
      }
      text.hidden = !open;
      view.textContent = open ? "Ẩn nội dung" : "Xem nội dung";
      view.setAttribute("aria-expanded", String(open));
    };
    const view = h("button", { class: "btn sm", type: "button", "aria-expanded": "false", onclick: () => toggle(text.hidden) }, "Xem nội dung");
    const row = h("li", {}, h("div", { class: "file-row" }, icon("note"),
      h("span", { class: "file-name" }, h("b", {}, f.name), h("span", { class: "muted small" }, [fmtSize(f.size), fileState(f)].filter(Boolean).join(" · "))),
      f.chars ? view : null,
      h("a", { class: "btn sm icon", href: `/api/meetings/files/${f.id}/download`, download: f.name, title: "Tải về", "aria-label": `Tải về ${f.name}` }, icon("download")),
      h("button", { class: "btn sm icon", type: "button", title: "Xoá", "aria-label": `Xoá ${f.name}`, onclick: async () => {
        if (await confirmBox("Xoá tài liệu", `Xoá hẳn ${f.name} khỏi cuộc họp này?`)) {
          try { await api("DELETE", `/api/meetings/files/${f.id}`); toast("Đã xoá tài liệu"); } catch (e) { fail(e); }
        }
        reload();
      } }, icon("trash"))), text);
    openers[f.id] = async () => { await toggle(true); row.scrollIntoView({ block: "nearest", behavior: "smooth" }); };
    return row;
  });
  const add = filePicker("Đính kèm", async (files) => {
    add.firstChild.disabled = true;
    const n = await upload(m.id, files);
    if (n) toast(n === 1 ? "Đã đính kèm 1 tài liệu" : `Đã đính kèm ${n} tài liệu`);
    if (add.isConnected) reload();
  });
  return { show: (id) => openers[id] && openers[id](),
    el: section("Tài liệu", rows.length ? h("ul", { class: "files" }, rows)
      : h("p", { class: "muted small" }, "Báo giá, hợp đồng, bảng đối chiếu... Trợ lý đọc cùng email và Zalo để chuẩn bị."), add) };
}

/* ----- Một cuộc họp: đọc trước khi vào phòng ----- */
const numberTiles = (rows) => h("div", { class: "mini-stats" }, rows.map((n) => h("div", {},
  h("span", { class: "muted small" }, n.name), h("b", {}, short(n.value, n.unit)), n.change_pct == null ? null : change(n.change_pct, n.better))));

/** Từng điều cần chốt kèm dữ liệu tìm được. */
function pointBlocks(m, points, showFile) {
  const source = (x) => h("button", { type: "button", class: "src", onclick: () => (x.kind === "file" ? showFile(x.id) : openSource(x.kind, x.id)) },
    x.who + (x.at ? `, ${dm(x.at)}` : ""));
  const found = (p) => [p.numbers.length ? numberTiles(p.numbers) : null, p.items.length ? h("ul", { class: "facts" }, p.items.map((x) => h("li", {}, x.text, " ", source(x)))) : null];
  if (!m.goal) return points.some((p) => p.items.length || p.numbers.length) ? section("Liên quan tới cuộc họp", points.map(found)) : null;
  return section("Cần chốt", points.map((p) => h("div", { class: "point" }, h("h3", {}, p.text), found(p),
    p.items.length || p.numbers.length ? null : h("p", { class: "muted small" }, "Chưa thấy email, tin Zalo hay tài liệu nào nói về ý này. Nên hỏi người phụ trách hoặc đính kèm tài liệu."))));
}

const taskRow = (t) => h("li", {}, h("button", { type: "button", onclick: () => openSource("task", t.id) },
  h("span", { class: "task-main" }, h("b", {}, t.title), t.detail ? h("span", { class: "muted small" }, t.detail.slice(0, 160)) : null),
  h("span", { class: "due" + (t.overdue ? " late" : "") }, t.due_label ? (t.overdue ? "Quá hạn " : "") + t.due_label : "Chưa có hạn")));

function prepBlocks(p) {
  const c = p.customer;
  return [
    c ? section(`Điều phải biết về ${c.name}`,
      h("p", {}, h("span", { class: "badge " + { red: "danger", amber: "warn", green: "ok" }[c.level] }, c.level_name), " ", reasonText(c) || "Không có gì đáng lo.",
        c.monthly_sales ? ` Doanh số ${vnd(c.monthly_sales)}/tháng.` : ""),
      h("ul", { class: "facts" }, [...c.emails.slice(0, 3).map((x) => ["email", x.id, x.summary || x.subject, `${x.employee_name}, ${dm(x.sent_at)}`]),
        ...c.zalo.slice(0, 2).map((x) => ["zalo", x.id, x.summary || x.text.slice(0, 160), `${x.sender}, ${dm(x.sent_at)}`])]
        .map(([k, id, text, who]) => h("li", {}, text, " ", h("button", { type: "button", class: "src", onclick: () => openSource(k, id) }, who)))),
      c.decisions.length ? h("p", { class: "muted" }, "Đã quyết trước đây: ", c.decisions.slice(0, 2).map((d) => h("button", { type: "button", class: "src", onclick: () => openSource("journal", d.id) }, d.title))) : null,
      h("button", { class: "btn sm", type: "button", onclick: () => openSource("customer", c.id) }, "Mở hồ sơ khách")) : null,
    p.to_decide.length ? section("Việc chờ anh/chị chốt", h("ul", { class: "task-rows" }, p.to_decide.slice(0, 5).map(taskRow))) : null,
    p.numbers && p.numbers.length ? section("Số liệu 4 tuần", numberTiles(p.numbers)) : null,
    p.issues && p.issues.length ? section("Tin quan trọng tuần qua", h("ul", { class: "facts" }, p.issues.slice(0, 5).map((x) => h("li", {}, x.summary || x.subject, " ",
      h("button", { type: "button", class: "src", onclick: () => openSource("email", x.id) }, `${x.employee_name || "Email"}, ${dm(x.sent_at)}`))))) : null,
    p.people.length ? section("Việc người dự đang giữ", p.people.map((x) => h("div", { class: "person-tasks" },
      h("p", {}, h("b", {}, x.name), x.overdue ? h("span", { class: "danger-text" }, ` ${x.overdue} việc trễ`) : null),
      h("ul", { class: "task-rows" }, x.tasks.slice(0, 3).map(taskRow))))) : null,
    p.last_time ? section(`Lần trước đã bàn (${dm(p.last_time.start_at)})`, h("pre", { class: "body-text" }, p.last_time.note)) : null,
  ];
}

export async function meetingDetail(id, onChange) {
  let m, p = null;
  try {
    m = await api("GET", `/api/meetings/${id}`);
    if (m.status === "planned") p = await api("GET", `/api/meetings/${id}/prep`);
  } catch (e) { fail(e); return; }
  const row = (k, v) => (v ? [h("dt", {}, k), h("dd", {}, v)] : []);
  const started = new Date(m.start_at) <= new Date();
  const setStatus = async (status, text) => {
    try { await api("PUT", `/api/meetings/${id}`, { status }); toast(text); closeModal(); if (onChange) onChange(); } catch (e) { fail(e); }
  };
  const files = fileList(m, () => { meetingDetail(id, onChange); });
  openModal({
    title: m.title,
    wide: true,
    body: [
      h("dl", { class: "meta" }, row("Lúc", m.when), row("Địa điểm", m.place), row("Người dự", m.attendees.join(", ")),
        row("Khách", m.customer && h("button", { type: "button", class: "src", onclick: () => openSource("customer", m.customer_id) }, m.customer)),
        row("Trạng thái", m.past ? "Đã họp xong, chưa ghi biên bản" : m.status_name),
        row("Nhắc trước", m.status === "planned" && !started ? (REMIND.find(([v]) => v === m.remind_minutes) || [0, `Trước ${m.remind_minutes} phút`])[1] : null)),
      p ? pointBlocks(m, p.points, files.show) : m.goal ? h("div", { class: "goal-note" }, h("b", {}, "Cần chốt"), h("p", {}, m.goal)) : null,
      m.note ? section("Biên bản", h("pre", { class: "body-text" }, m.note)) : null,
      files.el,
      p ? prepBlocks(p) : null,
    ],
    footer: [
      deleteButton(`/api/meetings/${id}`, "Xoá cuộc họp", `Xoá hẳn “${m.title}”? Nếu chỉ hoãn thì chọn Sửa, dời giờ.`, onChange),
      m.status !== "cancelled" ? exportButtons((format) => [`/api/meetings/${id}/export?format=${format}`], "btn") : null,
      m.status === "planned" && !started ? h("button", { class: "btn", type: "button", onclick: () => setStatus("cancelled", "Đã huỷ cuộc họp") }, "Huỷ họp") : null,
      m.status === "cancelled" ? h("button", { class: "btn", type: "button", onclick: () => setStatus("planned", "Đã khôi phục cuộc họp") }, "Khôi phục") : null,
      h("button", { class: "btn", type: "button", onclick: () => meetingForm(m, onChange) }, "Sửa, dời giờ"),
      started && m.status !== "cancelled" ? h("button", { class: "btn primary", type: "button", onclick: () => minutesForm(m, onChange) }, m.note ? "Sửa biên bản" : "Ghi biên bản")
        : m.status === "planned" ? h("button", { class: "btn primary", type: "button", onclick: () => { closeModal(); askAssistant(`Chuẩn bị cuộc họp #${m.id}: ${m.title}`); } }, icon("spark"), "Nhờ trợ lý chuẩn bị") : null,
    ],
  });
}

/* ----- Thêm / sửa ----- */
export async function meetingForm(m, onSaved) {
  const v = m || {};
  const isEdit = !!v.id;
  let clients;
  try { clients = await customerSelect(v.customer_id); } catch (e) { fail(e); return; }
  const people = peoplePicker(v.attendees, "meet-people");
  const queue = [];
  const picked = h("div", { class: "chips" });
  const drawFiles = () => picked.replaceChildren(...queue.map((x) => h("span", { class: "chip" }, x.name,
    h("button", { type: "button", "aria-label": `Bỏ ${x.name}`, onclick: () => { queue.splice(queue.indexOf(x), 1); drawFiles(); } }, icon("close")))));
  const length = isEdit ? minutesOf(v) : v.minutes || 60;
  const options = (list, now, text) => (list.some(([x]) => x === now) ? list : [...list, [now, text]]).map(([x, l]) => h("option", { value: x, selected: x === now }, l));
  const clash = h("div", { class: "full", "aria-live": "polite" });
  const slots = h("div", { class: "full slots" });
  const form = h("form", { class: "form-grid", id: "meeting-form" },
    h("label", { class: "full" }, "Họp về việc gì *", h("input", { name: "title", required: true, maxLength: 200, value: v.title || "", placeholder: "vd: Chốt giá với Đại Phúc" })),
    h("label", {}, "Ngày *", h("input", { type: "date", name: "day", required: true, value: v.start_at ? v.start_at.slice(0, 10) : v.day || state.me.today })),
    h("div", { class: "two" }, h("label", {}, "Giờ *", h("input", { type: "time", name: "time", required: true, step: 300, value: v.start_at ? hm(v.start_at) : "09:00" })),
      h("label", {}, "Dài", h("select", { name: "minutes" }, options(LENGTHS, length, `${length} phút`)))),
    slots, clash,
    h("label", { class: "full", htmlFor: "meet-people" }, "Người dự", people),
    h("label", {}, "Địa điểm", h("input", { name: "place", maxLength: 200, value: v.place || "", placeholder: "vd: Phòng họp tầng 3" })),
    h("label", {}, "Khách hàng", clients),
    h("label", { class: "full" }, "Cần chốt được gì", h("textarea", { name: "goal", class: "short", value: v.goal || "", placeholder: "Mỗi ý một dòng, vd:\nMức giảm giá cho Đại Phúc\nNgày giao đợt 1" }),
      h("span", { class: "muted small" }, "Trợ lý tìm email, tin Zalo, việc và số liệu cho từng ý, rồi nhắc lại trước giờ họp.")),
    h("div", { class: "full attach" }, h("b", {}, "Tài liệu"), picked, filePicker("Chọn file", (list) => { queue.push(...list); drawFiles(); })),
    h("label", {}, "Nhắc tôi", h("select", { name: "remind" }, options(REMIND, v.remind_minutes ?? 30, `Trước ${v.remind_minutes} phút`))));
  const f = (n) => form.elements.namedItem(n);
  const save = h("button", { class: "btn primary", type: "submit", form: "meeting-form" }, isEdit ? "Lưu" : "Đặt lịch");

  async function check() {
    if (!f("day").value || !f("time").value) return;
    const a = new Date(`${f("day").value}T${f("time").value}`);
    const b = new Date(a.getTime() + Number(f("minutes").value) * 60000);
    try {
      const d = await api("GET", "/api/meetings" + qs({ from: f("day").value, to: f("day").value, status: "planned" }));
      const hit = d.meetings.filter((x) => x.id !== v.id && new Date(x.start_at) < b && new Date(x.end_at) > a);
      clash.replaceChildren(h("p", { class: "when-line" }, icon("calendar"), `${WEEKDAYS_LONG[a.getDay()]} ${dm(f("day").value)}, ${pad(a.getHours())}:${pad(a.getMinutes())} – ${pad(b.getHours())}:${pad(b.getMinutes())}`), hit.length ? h("div", { class: "notice" }, `Trùng giờ với ${hit.map((x) => `${x.title} (${x.time})`).join("; ")}. Vẫn đặt được nếu anh/chị muốn.`) : "");
    } catch (e) { fail(e); }
  }
  async function suggest() {
    try {
      const need = Number(f("minutes").value);
      const d = await api("GET", "/api/meetings/slots" + qs({ days: 4, minutes: need, start: f("day").value >= state.me.today ? f("day").value : "" }));
      slots.replaceChildren(h("span", { class: "muted small" }, d.slots.length ? "Giờ trống:" : "Mấy ngày tới không còn khoảng trống đủ dài."),
        ...d.slots.slice(0, 5).map((s) => h("button", { type: "button", class: "btn sm", onclick: () => { f("day").value = s.day; f("time").value = s.from; check(); } },
          `${s.weekday} ${dm(s.day)}, ${s.from}`)));
    } catch (e) { fail(e); }
  }
  ["day", "time", "minutes"].forEach((n) => f(n).addEventListener("change", () => { check(); if (n !== "time") suggest(); }));
  onSubmit(form, save, async () => {
    const res = await api(isEdit ? "PUT" : "POST", isEdit ? `/api/meetings/${v.id}` : "/api/meetings", {
      title: f("title").value, start_at: `${f("day").value}T${f("time").value}:00${offset()}`, minutes: Number(f("minutes").value), place: f("place").value,
      attendees: people.values(), customer_id: Number(clients.value) || null, goal: f("goal").value, remind_minutes: Number(f("remind").value) });
    const sent = await upload(res.id, queue);
    closeModal();
    toast((isEdit ? "Đã lưu cuộc họp" : `Đã đặt lịch ${res.when}`) + (sent ? `, kèm ${sent} tài liệu` : ""));
    if (onSaved) onSaved();
  });
  openModal({ title: isEdit ? "Sửa cuộc họp" : "Thêm cuộc họp", body: form, footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save] });
  setTimeout(() => f("title").focus(), 50);
  check();
  suggest();
}

/* ----- Biên bản ----- */
export function minutesForm(m, onSaved) {
  const note = h("textarea", { rows: 9, value: m.note || "", placeholder: "Dũng làm báo giá trước thứ 5\nHuy kiểm tra lô hàng trước 9h mai\nThống nhất giữ giá tới hết quý", "aria-label": "Nội dung biên bản" });
  const need = () => { if (note.value.trim()) return true; toast("Biên bản đang trống", true); note.focus(); return false; };
  openModal({
    title: `Biên bản: ${m.title}`,
    body: h("div", {}, h("p", { class: "muted" }, "Mỗi ý một dòng. Dòng nào có tên người và hạn, trợ lý tách thành việc, đưa anh/chị duyệt rồi mới giao."), note),
    footer: [
      h("button", { class: "btn left", type: "button", onclick: closeModal }, "Để sau"),
      h("button", { class: "btn", type: "button", onclick: async () => {
        if (!need()) return;
        try { await api("PUT", `/api/meetings/${m.id}/minutes`, { note: note.value }); toast("Đã lưu biên bản"); closeModal(); if (onSaved) onSaved(); } catch (e) { fail(e); }
      } }, "Chỉ lưu biên bản"),
      h("button", { class: "btn primary", type: "button", onclick: () => {
        if (!need()) return;
        closeModal();
        askAssistant(`Biên bản họp #${m.id} ${m.title.replaceAll(":", ",")}: ${note.value.trim()}`);
      } }, icon("spark"), "Lưu và tách thành việc"),
    ],
  });
  setTimeout(() => note.focus(), 50);
}
