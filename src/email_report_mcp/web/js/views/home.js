/* Bàn điều hành: những gì CEO cần thấy trước tiên, tính sẵn từ email, Zalo, số liệu và bảng việc. */
import { askAssistant } from "../ask.js";
import { change, chart, short, sparkline } from "../charts.js";
import { $, WEEKDAYS_LONG, api, fail, fmtDate, h, hooks, openModal, pad, state, toast } from "../core.js";
import { icon } from "../icons.js";
import { openSource } from "../markdown.js";
import { hasVietnameseVoice, speak } from "../speech.js";
import { meetingDetail, meetingForm } from "./meetings.js";
import { taskDetail } from "./tasks.js";

const TONE = { critical: ["alert", "Gấp"], warning: ["trend", "Cần để ý"], good: ["check", "Tin tốt"] };
const SHOWN = 4; // số việc chờ quyết hiện sẵn
const QUICK = ["Hôm nay có gì cần chú ý?", "Rủi ro lớn nhất hiện nay là gì?", "Dòng tiền 4 tuần tới thế nào?", "Tháng này có đạt mục tiêu doanh thu không?"];

const hhmm = (iso) => { const d = new Date(iso); return `${pad(d.getHours())}:${pad(d.getMinutes())}`; };
function dayLabel(iso, today) {
  const day = iso.slice(0, 10);
  if (day === today) return hhmm(iso);
  return `${hhmm(iso)} ${WEEKDAYS_LONG[new Date(day + "T00:00:00").getDay()]} ${fmtDate(iso).slice(0, 5)}`;
}
const greeting = (hour) => (hour < 11 ? "Chào buổi sáng" : hour < 14 ? "Chào buổi trưa" : hour < 18 ? "Chào buổi chiều" : "Chào buổi tối");

export async function viewHome(root) {
  root.append(h("div", { class: "empty" }, "Đang tổng hợp…"));
  const d = await api("GET", "/api/dashboard");
  root.classList.add("home");
  root.replaceChildren(
    hero(d),
    h("div", { class: "home-grid" }, h("div", { class: "stack-col" }, headline(d), todayMeetings(d)), decisions(d)),
    metricsPanel(d.kpis, d.sources),
    h("div", { class: "home-grid" }, signals(d), h("div", { class: "stack-col" }, rhythm(d), hotlineBox(d))));
}

/* ----- Lời chào và ô hỏi ----- */
function hero(d) {
  const now = new Date(d.now);
  const input = h("input", { type: "text", name: "ask", placeholder: "Hỏi về doanh số, khách hàng, công nợ, hoặc giao việc bằng lời", "aria-label": "Hỏi trợ lý", autocomplete: "off", maxLength: 8000 });
  const form = h("form", { class: "ask-bar", onsubmit: (e) => { e.preventDefault(); if (input.value.trim()) askAssistant(input.value.trim()); } },
    icon("spark"), input, h("button", { class: "btn lamp", type: "submit" }, "Hỏi trợ lý"));
  const text = `${greeting(now.getHours())}. ${d.headline.map((x) => x.text).join(" ")}`
    + (d.decisions.length ? ` Đang chờ quyết: ${d.decisions.map((x) => `${x.title}, hạn ${x.due_label}`).join(". ")}.` : "");
  const read = h("button", { class: "btn on-dark", type: "button", onclick: () => {
    if (!hasVietnameseVoice()) return toast("Máy này chưa cài giọng đọc tiếng Việt (Cài đặt Windows > Giọng nói).", true);
    read.lastChild.textContent = speak(text, () => { read.lastChild.textContent = "Nghe bản tin"; }) ? "Dừng đọc" : "Nghe bản tin";
  } }, icon("sound"), "Nghe bản tin");
  hooks.leave.push(() => { if ("speechSynthesis" in window) speechSynthesis.cancel(); });
  return h("section", { class: "hero" },
    h("div", { class: "hero-top" },
      h("div", {},
        h("h1", {}, `${greeting(now.getHours())}, ${state.me.name || state.me.username}`),
        h("p", {}, `${WEEKDAYS_LONG[now.getDay()]} ${fmtDate(d.today)}, ${d.company}`)),
      h("div", { class: "hero-actions" }, read,
        h("button", { class: "btn on-dark", type: "button", onclick: () => window.print() }, icon("print"), "In"))),
    form,
    h("div", { class: "hero-quick" }, QUICK.map((q) => h("button", { type: "button", onclick: () => askAssistant(q) }, q))));
}

/* ----- Điều cần biết ngay ----- */
function headline(d) {
  return h("section", { class: "panel" },
    h("header", { class: "sec-head" }, h("h2", {}, "Cần biết ngay")),
    d.headline.length
      ? h("ul", { class: "headline" }, d.headline.map((x) => h("li", { class: x.tone },
        h("button", { type: "button", title: "Hỏi trợ lý về điều này", onclick: () => askAssistant(x.ask) },
          h("span", { class: "tone" }, icon(TONE[x.tone][0]), TONE[x.tone][1]),
          h("span", { class: "headline-text" }, x.text), icon("right")))))
      : h("p", { class: "empty" }, "Chưa có gì đáng báo động. Trợ lý sẽ nêu ở đây khi số liệu, việc hoặc ca Hotline có vấn đề."));
}

/* ----- Lịch hôm nay ----- */
function todayMeetings(d) {
  const now = new Date(d.now);
  const again = () => hooks.route();
  return h("section", { class: "panel" },
    h("header", { class: "sec-head" }, h("h2", {}, "Lịch hôm nay"), d.meetings.length ? h("span", { class: "sec-count" }, d.meetings.length) : null,
      h("button", { class: "btn sm", type: "button", onclick: () => meetingForm(null, again) }, icon("plus"), "Thêm")),
    d.meetings.length ? h("ul", { class: "today-list" }, d.meetings.map((m) => {
      const [from, to] = [new Date(m.start_at), new Date(m.end_at)];
      const note = to < now ? "Đã xong" : from <= now ? "Đang họp" : m.clash ? "Trùng giờ" : null;
      return h("li", { class: to < now ? "over" : null }, h("button", { type: "button", onclick: () => meetingDetail(m.id, again) },
        h("span", { class: "today-time" }, m.time), h("span", { class: "task-main" }, h("b", {}, m.title), h("span", { class: "muted small" }, [m.place, m.attendees.slice(0, 3).join(", ")].filter(Boolean).join(", "))),
        note ? h("span", { class: "badge " + (note === "Trùng giờ" ? "danger" : note === "Đang họp" ? "primary" : "") }, note) : null));
    })) : h("p", { class: "empty" }, "Hôm nay không có cuộc họp nào."),
    h("a", { class: "btn ghost sm more", href: "#/meetings" }, "Xem cả tuần"));
}

/* ----- Đang chờ quyết ----- */
function decideDialog(t, yes) {
  const note = h("textarea", { class: "short", placeholder: yes ? "Điều kiện kèm theo, nếu có" : "Lý do hoặc hướng khác, nếu có" });
  const verb = yes ? "Đồng ý" : "Không đồng ý";
  openModal({
    title: `${verb}: ${t.title}`,
    body: h("div", {}, t.detail ? h("p", {}, t.detail) : null, h("label", {}, "Ghi chú gửi kèm", note),
      h("p", { class: "muted small" }, "Trợ lý sẽ soạn tin báo và việc cần đóng để anh/chị duyệt, chưa gửi gì ngay.")),
    footer: [h("button", { class: "btn", type: "button", onclick: () => $("#modal").close() }, "Để sau"),
      h("button", { class: "btn " + (yes ? "primary" : "danger solid"), type: "button", onclick: () => {
        $("#modal").close();
        askAssistant(`${verb} việc #${t.id}: ${t.title}.` + (note.value.trim() ? ` Ghi chú: ${note.value.trim()}` : ""));
      } }, `Soạn tin ${yes ? "đồng ý" : "từ chối"}`)],
  });
  setTimeout(() => note.focus(), 50);
}

function decisions(d) {
  const source = (t) => (t.source_report_id ? ["email", t.source_report_id, "Xem email"] : t.source_zalo_id ? ["zalo", t.source_zalo_id, "Xem tin Zalo"] : null);
  return h("section", { class: "panel" },
    h("header", { class: "sec-head" }, h("h2", {}, "Đang chờ quyết"), d.decisions.length ? h("span", { class: "sec-count" }, d.decisions.length) : null),
    d.decisions.length ? h("ul", { class: "decisions" }, d.decisions.map((t, i) => {
      const src = source(t);
      return h("li", { hidden: i >= SHOWN },
        h("div", { class: "decision-top" },
          h("button", { type: "button", class: "linkish strong", onclick: () => taskDetail(t.id, () => {}) }, t.title),
          h("span", { class: "due" + (t.overdue ? " late" : "") }, t.overdue ? `Quá hạn ${t.due_label}` : t.due_label || "Chưa có hạn")),
        t.detail ? h("p", {}, t.detail) : null,
        h("div", { class: "decision-actions" },
          h("button", { class: "btn sm primary", type: "button", onclick: () => decideDialog(t, true) }, "Đồng ý"),
          h("button", { class: "btn sm", type: "button", onclick: () => decideDialog(t, false) }, "Không đồng ý"),
          h("button", { class: "btn sm ghost", type: "button", onclick: () => askAssistant(`Tóm tắt đầy đủ về: ${t.title}`) }, "Hỏi thêm"),
          src ? h("button", { class: "btn sm ghost", type: "button", onclick: () => openSource(src[0], src[1]) }, src[2]) : null));
    })) : h("p", { class: "empty" }, "Không có việc nào chờ anh/chị quyết."),
    d.decisions.length > SHOWN ? h("button", { class: "btn ghost sm more", type: "button", onclick: (e) => {
      e.target.previousElementSibling.querySelectorAll("li").forEach((li) => { li.hidden = false; });
      e.target.remove();
    } }, `Xem thêm ${d.decisions.length - SHOWN} việc`) : null);
}

/* ----- Số liệu kinh doanh ----- */
function weekly(days, series, average) {
  const starts = [];
  for (let i = days.length % 7; i < days.length; i += 7) starts.push(i);
  return {
    labels: starts.map((i) => days[i]),
    series: series.map((s) => ({ name: s.dim, values: starts.map((i) => {
      const v = s.values.slice(i, i + 7).filter((x) => x != null);
      const sum = v.reduce((a, b) => a + b, 0);
      return v.length ? (average ? sum / v.length : sum) : null;
    }) })),
  };
}

function todayLine(s) {
  if (!s || !s.synced_at) return null;
  const t = s.today;
  return h("div", { class: "today-line" },
    h("span", {}, t ? `Hôm nay tới ${hhmm(s.synced_at)}: ${t.don_hang} đơn, ${short(t.doanh_thu, "đồng")}, thu ${short(t.thu_tien, "đồng")}` : `Hôm nay tới ${hhmm(s.synced_at)}: chưa có đơn mới`),
    h("a", { href: "#/sources" }, s.mismatches + s.pending ? `${s.mismatches + s.pending} số cần xem lại` : "Xem nguồn số liệu"));
}

function metricsPanel(kpis, sources) {
  if (!kpis.metrics.length) {
    return h("section", { class: "panel" }, h("header", { class: "sec-head" }, h("h2", {}, "Số liệu kinh doanh")),
      h("div", { class: "empty" }, h("p", {}, "Chưa có số liệu. Gửi trợ lý bảng doanh thu, đơn hàng theo ngày để lưu lại và vẽ biểu đồ."),
        h("button", { class: "btn", type: "button", onclick: () => askAssistant("Tôi muốn nhập số liệu doanh thu hằng ngày thì làm thế nào?") }, "Hỏi cách nhập")));
  }
  let code = kpis.metrics[0].code;
  let days = 28;
  let asked = 0;
  const tabs = h("div", { class: "kpis", role: "tablist", "aria-label": "Chỉ số" });
  const detail = h("div", { class: "kpi-detail" });

  function drawTabs() {
    tabs.replaceChildren(...kpis.metrics.map((m) => h("button", {
      type: "button", role: "tab", class: "kpi", "aria-selected": m.code === code ? "true" : "false",
      onclick: () => { code = m.code; drawTabs(); drawDetail(); } },
      h("span", { class: "kpi-name" }, m.name), h("span", { class: "kpi-value" }, short(m.value, m.unit)),
      change(m.change_pct, m.better), sparkline(m.trend))));
  }

  async function drawDetail() {
    const m = kpis.metrics.find((x) => x.code === code);
    const mine = ++asked;
    let s;
    try { s = await api("GET", `/api/metrics/series?code=${code}&days=${days}`); } catch (e) { fail(e); return; }
    if (mine !== asked) return; // đã bấm sang chỉ số khác
    const data = days > 28 ? weekly(s.days, s.series, m.unit === "%") : { labels: s.days, series: s.series.map((x) => ({ name: x.dim, values: x.values })) };
    const range = h("div", { class: "seg-group" }, [[28, "4 tuần"], [84, "12 tuần"]].map(([n, l]) =>
      h("button", { type: "button", class: "btn sm" + (n === days ? " primary" : ""), onclick: () => { days = n; drawDetail(); } }, l)));
    const goal = m.target ? h("div", { class: "goal" },
      h("div", { class: "goal-bar", role: "img", "aria-label": `Đạt ${m.target_pct}% mục tiêu` }, (() => {
        const f = h("span"); f.style.width = `${Math.min(100, m.better === "down" ? (m.value / m.target) * 50 : m.target_pct)}%`; return f; })()),
      h("span", {}, m.better === "down" ? `Mục tiêu không quá ${short(m.target, m.unit)}` : `${String(m.target_pct).replace(".", ",")}% mục tiêu ${short(m.target, m.unit)}`)) : null;
    detail.replaceChildren(
      h("div", { class: "kpi-side" },
        h("div", { class: "figure" }, short(m.value, m.unit)),
        h("p", {}, change(m.change_pct, m.better), ` so với 4 tuần trước (${short(m.previous, m.unit)})`),
        goal,
        h("p", { class: "kpi-source" }, `Nguồn: ${(sources && sources.from[m.code]) || "email báo cáo"}`),
        m.by_dim.length > 1 ? h("ul", { class: "dims" }, [...m.by_dim].map((x) => h("li", {},
          h("span", {}, x.dim.split(" - ")[0]), h("b", {}, short(x.value, m.unit)), change(x.change_pct, m.better)))) : null,
        h("button", { class: "btn", type: "button", onclick: () => askAssistant(`Phân tích ${m.name.toLowerCase()} 4 tuần gần nhất và nguyên nhân`) }, icon("spark"), "Phân tích giúp tôi")),
      h("div", { class: "kpi-chart" },
        h("div", { class: "kpi-range" }, range),
        chart({ kind: "line", title: `${m.name} ${days > 28 ? "theo tuần, 12 tuần" : "theo ngày, 4 tuần"} gần nhất`, unit: m.unit, ...data })));
  }
  drawTabs();
  drawDetail();
  return h("section", { class: "panel metrics" },
    h("header", { class: "sec-head" }, h("h2", {}, "Số liệu kinh doanh"), h("span", { class: "muted small" }, `${fmtDate(kpis.date_from)} – ${fmtDate(kpis.date_to)}`)),
    todayLine(sources), tabs, detail);
}

/* ----- Tin quan trọng, Hotline, nhịp trong ngày ----- */
function signals(d) {
  return h("section", { class: "panel" },
    h("header", { class: "sec-head" }, h("h2", {}, "Tin quan trọng gần đây"),
      d.pending_emails ? h("button", { class: "btn sm", type: "button", onclick: () => askAssistant("Lọc email đang chờ") }, `Lọc ${d.pending_emails} email mới`) : null),
    d.signals.length ? h("ul", { class: "signals" }, d.signals.slice(0, 8).map((s) => h("li", {},
      h("button", { type: "button", onclick: () => openSource(s.kind, s.id) },
        h("span", { class: "signal-icon " + s.kind, title: s.kind === "email" ? "Email" : "Zalo" }, icon(s.kind === "email" ? "mail" : "chat")),
        h("span", { class: "signal-body" }, h("span", {}, s.text),
          h("span", { class: "muted small" }, `${s.who}, ${s.kind === "email" ? "email" : "nhóm " + s.where}, ${dayLabel(s.at, d.today)}`))))))
      : h("p", { class: "empty" }, "Mấy ngày gần đây không có tin nào được đánh dấu quan trọng."));
}

function hotlineBox(d) {
  const c = d.hotline;
  return h("section", { class: "panel" },
    h("header", { class: "sec-head" }, h("h2", {}, "Ca Hotline đang mở"), h("span", { class: "sec-count" }, c.open)),
    c.items.length ? h("ul", { class: "cases" }, c.items.slice(0, 4).map((x) => h("li", {},
      h("div", {}, h("button", { type: "button", class: "linkish strong", onclick: () => openSource("zalo", x.source_zalo_id) }, x.product), h("p", {}, x.issue)),
      h("span", { class: "badge " + (x.responded ? "ok" : "danger") }, icon(x.responded ? "check" : "alert"), x.responded ? "Đã phản hồi" : "Chưa ai trả lời"))))
      : h("p", { class: "empty" }, "Không có ca nào đang mở."),
    c.open > 4 ? h("button", { class: "btn ghost sm more", type: "button", onclick: () => askAssistant("Ca Hotline nào chưa ai phản hồi?") }, `Xem cả ${c.open} ca`) : null);
}

function rhythm(d) {
  const s = d.submissions;
  return h("section", { class: "panel" },
    h("header", { class: "sec-head" }, h("h2", {}, "Nhịp làm việc")),
    h("ul", { class: "rhythm" },
      s.total ? h("li", {}, icon("people"), h("div", {}, h("b", {}, `${s.submitted}/${s.total} người nộp báo cáo ngày ${fmtDate(s.date).slice(0, 5)}`),
        h("p", {}, s.missing.length ? `Còn thiếu: ${s.missing.join(", ")}` : "Không ai thiếu."))) : null,
      h("li", {}, icon("task"), h("div", {}, h("b", {}, `${d.agenda.counts.overdue} việc quá hạn, ${d.agenda.counts.upcoming} việc trong 7 ngày tới`),
        h("p", {}, h("a", { href: "#/tasks" }, "Mở bảng việc")))),
      d.no_minutes ? h("li", {}, icon("note"), h("div", {}, h("b", {}, `${d.no_minutes} cuộc họp chưa ghi biên bản`), h("p", {}, h("a", { href: "#/meetings" }, "Ghi biên bản")))) : null,
      d.due_review ? h("li", {}, icon("refresh"), h("div", {}, h("b", {}, `${d.due_review} quyết định tới ngày nhìn lại`), h("p", {}, h("a", { href: "#/journal" }, "Mở sổ CEO")))) : null,
      d.schedules.slice(0, 2).map((x) => h("li", {}, icon("clock"), h("div", {}, h("b", {}, x.name), h("p", {}, `Tự gửi lúc ${dayLabel(x.next_run, d.today)}`))))));
}
