/* Rủi ro & dự báo: việc dễ vỡ xếp theo mức nặng, dòng tiền có thử giả định, dự báo cuối tháng, tải việc từng người. */
import { askAssistant } from "../ask.js";
import { chart, short } from "../charts.js";
import { addDays, api, closeModal, confirmBox, fail, fmtDate, h, openModal, state, toast } from "../core.js";
import { icon } from "../icons.js";
import { openSource } from "../markdown.js";
import { customerSelect, dateButton, moneyInput, onSubmit, segments, vnd } from "../ui.js";

const TABS = [["risks", "Rủi ro"], ["cash", "Dòng tiền"], ["month", "Dự báo tháng"], ["load", "Tải việc"]];
const dm = (iso) => fmtDate(iso).slice(0, 5);

export async function viewInsights(root) {
  let tab = (location.hash.match(/^#\/insights\/(\w+)/) || [])[1];
  if (!TABS.some(([k]) => k === tab)) tab = "risks";
  const body = h("div");
  root.append(h("div", { class: "page-head" }, h("h1", {}, "Rủi ro & dự báo"),
    segments(TABS, tab, (k) => { tab = k; history.replaceState(null, "", `#/insights/${k}`); draw(); }, "Phần xem")), body);
  let data = null;
  async function draw() {
    body.replaceChildren(h("div", { class: "empty" }, "Đang tính…"));
    const mine = tab;
    try {
      if (mine !== "cash" && !data) data = await api("GET", "/api/insights");
      const view = mine === "cash" ? await cashTab() : mine === "risks" ? risksTab(data.risks) : mine === "month" ? monthTab(data.month) : loadTab(data.workload);
      if (mine === tab) body.replaceChildren(view);
    } catch (e) { fail(e); body.replaceChildren(h("div", { class: "empty" }, "Chưa tải được. ", h("button", { class: "btn sm", type: "button", onclick: draw }, "Thử lại"))); }
  }
  await draw();
}

/* ----- Rủi ro ----- */
function risksTab(d) {
  if (!d.risks.length) return h("div", { class: "panel empty" }, "Chưa thấy rủi ro nào từ số liệu, việc, khách hàng và Hotline.");
  const open = (r) => {
    if (r.ref) { const [kind, id] = r.ref.split(":"); openSource(kind, id); } else location.hash = "#/" + r.page;
  };
  const group = (key, title, tone) => {
    const rows = d.risks.filter((r) => r.severity === key);
    return rows.length ? h("section", { class: "panel" }, h("header", { class: "sec-head" }, h("h2", {}, title), h("span", { class: "sec-count" }, rows.length)),
      h("ul", { class: "risks" }, rows.map((r) => h("li", { class: tone },
        h("div", {}, h("span", { class: "badge " + tone }, r.area_name), h("button", { type: "button", class: "linkish strong", onclick: () => open(r) }, r.title), h("p", {}, r.why)),
        h("button", { class: "btn sm", type: "button", onclick: () => askAssistant(r.ask) }, icon("spark"), "Hỏi trợ lý"))))) : null;
  };
  return h("div", { class: "stack-col" }, group("high", "Cần xử lý ngay", "danger"), group("medium", "Theo dõi sát", "warn"), group("low", "Để ý thêm", ""),
    h("p", { class: "muted small" }, "Tính lại mỗi lần mở trang, từ hạn việc, số liệu kinh doanh, kế hoạch thu chi, công nợ và ca Hotline."));
}

/* ----- Dòng tiền ----- */
async function cashTab() {
  const root = h("div", { class: "stack-col" });
  let days = 28;
  let d = null;
  const changes = new Map();      // mã khoản -> {skip | day | amount}
  let extra = [];                 // khoản thêm thử
  const list = () => [...[...changes].map(([item_id, c]) => ({ item_id, ...c })), ...extra];

  async function reload() {
    d = await api("GET", `/api/cash?days=${days}`);
    draw(d.forecast);
  }
  async function trial() {
    try { draw(list().length ? await api("POST", "/api/cash/try", { days, changes: list() }) : d.forecast); } catch (e) { fail(e); }
  }
  const reset = () => { changes.clear(); extra = []; };

  function draw(f) {
    if (!f.ready) {
      root.replaceChildren(h("div", { class: "panel empty" }, h("p", {}, "Nhập số dư hiện có và mức an toàn, rồi thêm các khoản sắp thu, sắp chi. Trang này sẽ tính số dư từng ngày."),
        h("button", { class: "btn primary", type: "button", onclick: () => positionForm(d.position, reload) }, "Nhập số dư")));
      return;
    }
    const w = f.what_if;
    const low = (x) => [vnd(x.low.amount), `ngày ${dm(x.low.day)}`, x.below_from ? "danger" : "ok"];
    const cell = (label, [value, sub, tone], extraNode) => h("div", { class: "card panel panel-pad" }, h("div", { class: "label" }, label),
      h("div", { class: "value sm " + (tone === "danger" ? "danger-text" : "") }, value), h("div", { class: "sub" }, sub), extraNode);
    const series = [{ name: "Theo dự kiến", values: f.base.balance }, { name: "Thu chưa chắc không về", values: f.cautious.balance }];
    if (w) series.push({ name: "Theo giả định", values: w.balance });
    root.replaceChildren(...[
      h("div", { class: "grid cards cash" },
        cell("Đang có", [vnd(f.opening), `số liệu ngày ${dm(f.as_of)}`], h("button", { class: "btn sm", type: "button", onclick: () => positionForm(d.position, reload) }, "Cập nhật số dư")),
        cell("Thấp nhất theo dự kiến", low(f.base)),
        cell("Nếu khoản chưa chắc không về", low(f.cautious)),
        w ? cell("Thấp nhất theo giả định", low(w)) : cell("Mức an toàn", [vnd(f.safe) || "Chưa đặt", f.base.below_from ? `xuống dưới từ ${dm(f.base.below_from)}` : "chưa bị chạm tới"])),
      w ? h("div", { class: "strip" }, icon("bolt"), h("div", {}, h("b", {}, "Đang thử, chưa lưu gì"), h("p", {}, `Giả sử ${w.changes.join("; ")}.`)),
        h("div", { class: "strip-end" }, h("button", { class: "btn sm", type: "button", onclick: () => { reset(); trial(); } }, "Bỏ thử"),
          h("button", { class: "btn sm primary", type: "button", onclick: keep }, "Lưu vào kế hoạch"))) : null,
      h("section", { class: "panel panel-pad" },
        h("div", { class: "kpi-range" }, segments([[28, "4 tuần"], [56, "8 tuần"], [84, "12 tuần"]], days, (n) => { days = n; reload().then(trial).catch(fail); }, "Khoảng xem")),
        chart({ kind: "line", title: "Số dư tiền cuối ngày", unit: "đồng", labels: f.days, series, limit: f.safe ? { name: "Mức an toàn", value: f.safe } : null })),
      h("section", { class: "panel" }, h("header", { class: "sec-head" }, h("h2", {}, "Các khoản sắp thu, sắp chi"),
        h("button", { class: "btn sm", type: "button", onclick: () => itemForm(null, reload, (x) => { extra.push(x); trial(); }) }, icon("plus"), "Thêm khoản")),
        h("p", { class: "muted small sec-note" }, "Bỏ dấu tích hoặc đổi ngày để thử xem số dư thay đổi ra sao. Bấm tên khoản để sửa thật."),
        d.items.length ? h("div", { class: "table-wrap" }, h("table", { class: "cash" },
          h("thead", {}, h("tr", {}, h("th", {}, "Tính"), h("th", {}, "Ngày"), h("th", {}, "Khoản"), h("th", { class: "num" }, "Thu"), h("th", { class: "num" }, "Chi"), h("th", {}))),
          h("tbody", {}, d.items.map(itemRow)))) : h("div", { class: "empty" }, "Chưa có khoản nào.")),
    ].filter(Boolean));
  }

  function itemRow(x) {
    const c = changes.get(x.id) || {};
    const set = (patch) => {
      const next = { ...c, ...patch };
      Object.keys(next).forEach((k) => next[k] === undefined && delete next[k]);
      if (Object.keys(next).length) changes.set(x.id, next); else changes.delete(x.id);
      trial();
    };
    const amount = vnd(x.amount);
    const late = x.day < state.me.today;
    return h("tr", { class: c.skip ? "off" : c.day ? "changed" : null },
      h("td", { class: "check" }, h("input", { type: "checkbox", checked: !c.skip, "aria-label": `Tính khoản ${x.label}`, onchange: (e) => set({ skip: e.target.checked ? undefined : true }) })),
      h("td", {}, dateButton(c.day || x.day, `Ngày của ${x.label}`, (v) => set({ day: v === x.day ? undefined : v })),
        c.day ? h("div", { class: "muted small" }, `trước là ${dm(x.day)}`) : null,
        late ? h("div", { class: "danger-text small" }, "Đã quá ngày") : null),
      h("td", {}, h("button", { type: "button", class: "linkish strong", onclick: () => itemForm(x, reload) }, x.label),
        h("div", { class: "muted small" }, [x.customer, x.certain ? null : "Chưa chắc"].filter(Boolean).join(", "))),
      h("td", { class: "num" }, x.kind === "in" ? amount : ""), h("td", { class: "num" }, x.kind === "out" ? amount : ""),
      h("td", { class: "actions" }, h("button", { class: "btn sm ghost", type: "button", title: x.kind === "in" ? "Tiền đã về, bỏ khỏi kế hoạch" : "Đã chi, bỏ khỏi kế hoạch", onclick: async () => {
        try { await api("PUT", `/api/cash/items/${x.id}`, { status: "done" }); changes.delete(x.id); toast("Đã đánh dấu xong. Nhớ cập nhật số dư."); await reload(); await trial(); } catch (e) { fail(e); }
      } }, x.kind === "in" ? "Đã thu" : "Đã chi")));
  }

  async function keep() {
    const skipped = [...changes.values()].filter((c) => c.skip).length;
    if (skipped && !(await confirmBox("Lưu vào kế hoạch", `${skipped} khoản đã bỏ dấu tích sẽ bị xoá khỏi kế hoạch thu chi. Các khoản đổi ngày được cập nhật ngày mới.`, "Lưu"))) return;
    try {
      for (const [id, c] of changes) await (c.skip ? api("DELETE", `/api/cash/items/${id}`) : api("PUT", `/api/cash/items/${id}`, { day: c.day }));
      for (const x of extra) await api("POST", "/api/cash/items", x);
      reset();
      toast("Đã lưu vào kế hoạch");
      await reload();
    } catch (e) { fail(e); }
  }
  await reload();
  return root;
}

function positionForm(p, done) {
  const amount = moneyInput("amount", p.amount, { required: true });
  const safe = moneyInput("safe", p.safe);
  const form = h("form", { class: "form-grid", id: "position-form" },
    h("label", {}, "Số dư hiện có *", amount), h("label", {}, "Số dư ngày nào", h("input", { type: "date", name: "day", value: state.me.today })),
    h("label", { class: "full" }, "Mức an toàn", safe, h("span", { class: "muted small" }, "Dưới mức này thì trợ lý cảnh báo.")));
  const save = h("button", { class: "btn primary", type: "submit", form: "position-form" }, "Lưu");
  onSubmit(form, save, async (f) => {
    await api("PUT", "/api/cash/position", { amount: amount.amount(), safe: safe.amount(), day: f.namedItem("day").value });
    toast("Đã cập nhật số dư");
    closeModal();
    await done();
  });
  openModal({ title: "Số dư tiền", body: form, footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save] });
}

async function itemForm(x, done, onTry) {
  const v = x || { kind: "in", certain: true, day: addDays(state.me.today, 7) };
  let clients;
  try { clients = await customerSelect(v.customer_id); } catch (e) { fail(e); return; }
  const amount = moneyInput("amount", v.amount, { required: true });
  let kind = v.kind;
  const certain = h("input", { type: "checkbox", checked: v.certain });
  const form = h("form", { class: "form-grid", id: "cash-form" },
    h("div", { class: "full" }, segments([["in", "Tiền thu về"], ["out", "Tiền chi ra"]], kind, (k) => { kind = k; }, "Thu hay chi")),
    h("label", { class: "full" }, "Khoản gì *", h("input", { name: "label", required: true, maxLength: 200, value: v.label || "", placeholder: "vd: NPP Thành Công trả đợt 1" })),
    h("label", {}, "Số tiền *", amount), h("label", {}, "Ngày dự kiến *", h("input", { type: "date", name: "day", required: true, value: v.day })),
    h("label", {}, "Khách, nhà cung cấp", clients), h("label", { class: "check-label" }, certain, "Chắc chắn đúng hẹn"));
  const body = () => ({ kind, label: form.elements.namedItem("label").value, amount: amount.amount(), day: form.elements.namedItem("day").value, certain: certain.checked });
  const save = h("button", { class: "btn primary", type: "submit", form: "cash-form" }, x ? "Lưu" : "Thêm vào kế hoạch");
  onSubmit(form, save, async () => {
    const client = clients.options[clients.selectedIndex];
    await api(x ? "PUT" : "POST", x ? `/api/cash/items/${x.id}` : "/api/cash/items", { ...body(), customer: clients.value ? client.textContent : null });
    toast("Đã lưu khoản thu chi");
    closeModal();
    await done();
  });
  openModal({ title: x ? "Sửa khoản thu chi" : "Thêm khoản thu chi", body: form, footer: [
    x ? h("button", { class: "btn danger left", type: "button", onclick: async () => {
      if (!(await confirmBox("Xoá khoản", `Xoá “${x.label}” khỏi kế hoạch thu chi?`))) return;
      try { await api("DELETE", `/api/cash/items/${x.id}`); toast("Đã xoá"); await done(); } catch (e) { fail(e); }
    } }, "Xoá") : null,
    h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"),
    onTry ? h("button", { class: "btn", type: "button", onclick: () => {
      if (!form.reportValidity()) return;
      try { onTry(body()); closeModal(); } catch (e) { fail(e); }
    } }, "Chỉ thử") : null, save] });
}

/* ----- Dự báo tháng ----- */
function monthTab(f) {
  if (!f.ready) return h("div", { class: "panel empty" }, f.reason);
  const goal = f.target || f.projected;
  const top = Math.max(goal, f.high);
  const bar = (v, cls) => { const s = h("span", { class: cls }); s.style.width = `${(v / top) * 100}%`; return s; };
  const mark = h("i", { title: "Mục tiêu" });
  mark.style.left = `${(goal / top) * 100}%`;
  const hit = !f.target || f.projected >= f.target;
  return h("div", { class: "stack-col" },
    h("section", { class: "panel panel-pad month" },
      h("div", {}, h("p", { class: "muted" }, `Dự báo ${f.name.toLowerCase()} tháng ${f.month}`), h("div", { class: "figure" }, vnd(f.projected)),
        h("p", {}, f.target ? h("span", { class: "badge " + (hit ? "ok" : "danger") }, icon(hit ? "check" : "alert"), hit ? "Đạt mục tiêu" : "Khó đạt mục tiêu") : null,
          f.target ? ` ${String(f.projected_pct).replace(".", ",")}% của ${vnd(f.target)}` + (f.gap ? `, thiếu ${vnd(f.gap)}` : "") : " Chưa đặt mục tiêu"),
        h("div", { class: "track", role: "img", "aria-label": `Đã có ${vnd(f.done)}, dự báo ${vnd(f.projected)}, mục tiêu ${vnd(goal)}` }, bar(f.projected, "soft"), bar(f.done, "full"), f.target ? mark : null),
        h("ul", { class: "track-legend" }, h("li", { class: "full" }, `Đã có đến ${dm(f.known_to)}: ${vnd(f.done)}`), h("li", { class: "soft" }, `Dự báo thêm: ${vnd(f.projected - f.done)}`), f.target ? h("li", { class: "mark" }, `Mục tiêu: ${vnd(f.target)}`) : null)),
      h("div", { class: "mini-stats" },
        h("div", {}, h("span", { class: "muted small" }, "Khoảng dao động"), h("b", {}, `${vnd(f.low)} – ${vnd(f.high)}`)),
        h("div", {}, h("span", { class: "muted small" }, "Ngày làm việc còn lại"), h("b", {}, f.work_days_left)),
        f.needed_per_day ? h("div", {}, h("span", { class: "muted small" }, "Cần mỗi ngày để đạt"), h("b", { class: f.needed_per_day > f.usual_per_day * 1.1 ? "danger-text" : null }, vnd(f.needed_per_day)), h("span", { class: "muted small" }, `đang làm được ${vnd(f.usual_per_day)}`)) : null),
      h("button", { class: "btn", type: "button", onclick: () => askAssistant("Tháng này có đạt mục tiêu không, cần làm gì để kịp?") }, icon("spark"), "Hỏi cách kéo số")),
    h("section", { class: "panel panel-pad" }, chart({ kind: "bar", title: "Từng vùng: đã có và dự báo cả tháng", unit: "đồng", labels: f.by_dim.map((x) => x.dim),
      series: [{ name: "Dự báo cả tháng", values: f.by_dim.map((x) => x.projected) }, { name: "Đã có", values: f.by_dim.map((x) => x.done) }] }),
      h("p", { class: "muted small" }, "Cách tính: số đã có, cộng trung bình cùng thứ trong 4 tuần gần nhất cho những ngày còn lại.")));
}

/* ----- Tải việc ----- */
const LOAD_TONE = { high: "danger", watch: "warn", ok: "ok", free: "" };
function loadTab(d) {
  const rate = (a, b) => (b ? `${a}/${b}` : "–");
  return h("div", { class: "panel" }, h("div", { class: "table-wrap" }, h("table", {},
    h("thead", {}, h("tr", {}, h("th", {}, "Nhân viên"), h("th", {}, "Tải việc"), h("th", { class: "num" }, "Đang mở"), h("th", { class: "num" }, "Trễ"), h("th", { class: "num" }, "Hạn trong 7 ngày"),
      h("th", { class: "num" }, "Xong đúng hạn, 4 tuần"), h("th", { class: "num" }, "Nộp báo cáo"), h("th", {}))),
    h("tbody", {}, d.people.map((p) => h("tr", {},
      h("td", {}, h("b", {}, p.name), h("div", { class: "muted small" }, p.department || "")),
      h("td", {}, h("span", { class: "badge " + LOAD_TONE[p.level] }, p.level_name), p.late_titles.slice(0, 2).map((t) => h("div", { class: "small" }, h("button", { type: "button", class: "linkish danger-text", onclick: () => openSource("task", t.id) }, `Trễ: ${t.title}`)))),
      h("td", { class: "num" }, p.open), h("td", { class: "num" + (p.overdue ? " danger-text" : "") }, p.overdue), h("td", { class: "num" }, p.soon),
      h("td", { class: "num" }, rate(p.on_time, p.timed)), h("td", { class: "num" }, p.report_pct != null ? `${p.report_pct}%` : "–"),
      h("td", { class: "actions" }, h("button", { class: "btn sm", type: "button", onclick: () => askAssistant(`Tình hình của ${p.name} thế nào?`) }, "Hỏi trợ lý"))))))),
    h("p", { class: "muted small sec-note" }, `${d.rule} Chỉ tính việc có trong bảng việc, nên dùng để đặt câu hỏi, chưa đủ để đánh giá một người.`));
}
