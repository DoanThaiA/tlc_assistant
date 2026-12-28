/* Kết nối dữ liệu: CRM, kế toán đang nối ra sao, đồng bộ, và đối chiếu với số nhân viên viết trong báo cáo. */
import { askAssistant } from "../ask.js";
import { short } from "../charts.js";
import { api, closeModal, confirmBox, fail, fmtDate, h, openModal, state, toast } from "../core.js";
import { icon } from "../icons.js";
import { openSource } from "../markdown.js";
import { onSubmit, vnd } from "../ui.js";

const dm = (iso) => fmtDate(iso).slice(0, 5);
const when = (iso) => (iso.slice(0, 10) === state.me.today ? `${iso.slice(11, 16)} hôm nay` : `${iso.slice(11, 16)} ngày ${dm(iso)}`);
const place = (x) => [x.name, x.dim].filter(Boolean).join(" ");

export async function viewSources(root) {
  const body = h("div", {}, h("div", { class: "empty" }, "Đang tải…"));
  const sync = h("button", { class: "btn primary", type: "button", onclick: () => syncNow() }, icon("refresh"), "Đồng bộ ngay");
  const more = state.me.demo ? h("button", { class: "btn", type: "button", onclick: () => addActivity() }, icon("plus"), "Giả lập phát sinh mới") : null;
  root.append(h("div", { class: "page-head" },
    h("div", {}, h("h1", {}, "Kết nối dữ liệu"), h("p", { class: "page-sub" }, "Số liệu lấy từ đâu, mới tới lúc nào, và báo cáo của nhân viên có khớp không. Hệ thống chỉ đọc, không sửa gì trong CRM hay phần mềm kế toán.")),
    h("div", { class: "actions" }, more, sync)), body);

  async function busy(button, work) {
    button.disabled = true;
    try { await work(); } catch (e) { fail(e); } finally { button.disabled = false; }
  }
  const syncNow = () => busy(sync, async () => {
    const r = await api("POST", "/api/sources/sync", {});
    await draw(r);
    const bad = r.results.filter((x) => x.error);
    toast(bad.length ? `${bad[0].name} lỗi: ${bad[0].error}` : r.results.map((x) => `${x.name}: ${x.summary}`).join(". "), bad.length > 0);
  });
  const addActivity = () => busy(more, async () => {
    const r = await api("POST", "/api/demo/activity", {});
    toast("Đã tạo ở phần mềm mô phỏng. Bấm Đồng bộ ngay để hệ thống nhận.");
    body.prepend(h("div", { class: "strip", id: "waiting" }, icon("bolt"), h("div", {}, h("b", {}, "Vừa phát sinh, chưa đồng bộ"), h("p", {}, r.added.join("; ") + "."))));
    body.querySelectorAll("#waiting ~ #waiting").forEach((x) => x.remove());
  });
  const decide = async (x, data, done) => {
    await api("POST", `/api/sources/figures/${x.id}`, data);
    toast(done);
    await draw();
  };

  async function draw(result) {
    const d = await api("GET", "/api/sources");
    const live = d.sources.some((s) => s.connected);
    sync.hidden = !live;
    if (!live) {
      body.replaceChildren(h("div", { class: "panel empty" }, h("p", {}, "Chưa nối CRM hay phần mềm kế toán nào. Số liệu hiện lấy từ email báo cáo và những gì nhập trên trang.")));
      return;
    }
    body.replaceChildren(...[today(d, result), h("div", { class: "source-grid" }, d.sources.map(sourceCard), emailCard(d.checks)),
      checksPanel(d.checks, decide), dealsPanel(d.pipeline), historyPanel(d.sources)].filter(Boolean));
  }
  try { await draw(); } catch (e) { fail(e); body.replaceChildren(h("div", { class: "empty" }, "Chưa tải được. Tải lại trang để thử lại.")); }
}

/* ----- Hôm nay tới giờ ----- */
function today(d, result) {
  const now = d.today || { doanh_thu: 0, don_hang: 0, thu_tien: 0 };
  const old = result ? result.before || { doanh_thu: 0, don_hang: 0, thu_tien: 0 } : null;
  const cell = (label, code, show) => h("div", { class: "card panel panel-pad" }, h("div", { class: "label" }, label), h("div", { class: "value" }, show(now[code])),
    h("div", { class: "sub" + (old && now[code] > old[code] ? " ok-text" : "") }, old && now[code] !== old[code] ? `tăng ${show(now[code] - old[code])} sau lần đồng bộ này` : "từ 0h tới lần đồng bộ cuối"));
  return h("div", { class: "grid cards" }, cell("Doanh thu hôm nay", "doanh_thu", (v) => short(v, "đồng")), cell("Đơn hàng hôm nay", "don_hang", (v) => `${v} đơn`),
    cell("Tiền thu hôm nay", "thu_tien", (v) => short(v, "đồng")));
}

/* ----- Từng nguồn ----- */
function sourceCard(s) {
  const bad = s.last && s.last.error;
  return h("section", { class: "panel panel-pad source" },
    h("header", {}, h("h2", {}, s.label), s.simulated ? h("span", { class: "badge warn" }, "Mô phỏng") : null,
      h("span", { class: "badge " + (!s.connected ? "" : bad ? "danger" : "ok") }, icon(!s.connected ? "close" : bad ? "alert" : "check"), !s.connected ? "Chưa nối" : bad ? "Lỗi" : "Đang nối")),
    h("p", { class: "muted" }, s.gives),
    s.held.length ? h("ul", { class: "held" }, s.held.map((x) => h("li", {}, h("b", {}, x.count.toLocaleString("vi-VN")), h("span", {}, x.label)))) : null,
    s.last ? h("p", { class: "small" + (bad ? " danger-text" : " muted") }, bad ? `${when(s.last.started_at)}: ${s.last.error}. Số liệu giữ như lần trước.` : `Đồng bộ ${when(s.last.started_at)}, tự chạy lại lúc ${s.next_at.slice(11, 16)}`) : null);
}

function emailCard(c) {
  return h("section", { class: "panel panel-pad source" },
    h("header", {}, h("h2", {}, "Email báo cáo"), h("span", { class: "badge ok" }, icon("check"), "Đang đọc")),
    h("p", { class: "muted" }, "Sản lượng, tỷ lệ lỗi của xưởng. Các số khác trong thư dùng để đối chiếu"),
    h("ul", { class: "held" }, [[c.checked, "số đã đối chiếu"], [c.matched, "số khớp"], [c.pending.length, "số chờ duyệt"]].map(([n, t]) => h("li", {}, h("b", {}, n.toLocaleString("vi-VN")), h("span", {}, t)))),
    h("p", { class: "small muted" }, `Tính trong ${c.days} ngày gần đây`));
}

/* ----- Đối chiếu ----- */
function checksPanel(c, decide) {
  const run = (b, work) => { b.disabled = true; return work().catch((e) => { b.disabled = false; fail(e); }); };
  const source = (x) => h("button", { class: "btn sm ghost", type: "button", onclick: () => openSource("email", x.report_id) }, "Xem email");
  const bad = (x) => h("li", {},
    h("div", { class: "check-main" }, h("b", {}, `${place(x)}, ngày ${dm(x.day)}`),
      h("p", {}, x.reason ? `${x.reason}.` : "Chưa tìm thấy chứng từ nào giải thích phần lệch."), h("p", { class: "muted small" }, `${x.sender} báo cáo`)),
    h("dl", { class: "pair" }, h("div", {}, h("dt", {}, "Báo cáo"), h("dd", {}, x.value_text)), h("div", {}, h("dt", {}, x.source === "CRM" ? "CRM" : "Kế toán"), h("dd", {}, x.stored_text)),
      h("div", { class: "gap-cell" }, h("dt", {}, "Lệch"), h("dd", {}, x.gap_text))),
    h("div", { class: "check-actions" },
      h("button", { class: "btn sm", type: "button", onclick: () => askAssistant(`Giao ${x.sender} kiểm tra lại ${x.name.toLowerCase()}${x.dim ? " " + x.dim : ""} trong báo cáo ${dm(x.day)} trước 17h ngày mai: báo cáo ghi ${x.value_text}, ${x.source} có ${x.stored_text}`) }, "Giao kiểm tra lại"),
      source(x), h("button", { class: "btn sm ghost", type: "button", onclick: (e) => run(e.currentTarget, () => decide(x, { action: "dismiss" }, "Đã đánh dấu là đã xem")) }, "Đã xem")));
  const wait = (x) => h("li", {},
    h("div", { class: "check-main" }, h("b", {}, `${place(x)}, ngày ${dm(x.day)}`),
      x.doubt ? h("p", { class: "danger-text" }, `${x.doubt}.`) : null, h("p", { class: "muted small" }, `${x.sender}: “${x.quote}”`)),
    h("dl", { class: "pair" }, h("div", {}, h("dt", {}, "Báo cáo"), h("dd", {}, x.value_text)), h("div", {}, h("dt", {}, "Đang ghi"), h("dd", {}, x.stored_text || "Chưa có"))),
    h("div", { class: "check-actions" },
      h("button", { class: "btn sm" + (x.doubt ? "" : " primary"), type: "button", onclick: async (e) => {
        const b = e.currentTarget;
        if (x.doubt && !(await confirmBox("Vẫn ghi số này?", `${x.doubt}. Nếu gõ nhầm, bấm Sửa số để nhập lại.`, "Vẫn ghi"))) return;
        run(b, () => decide(x, { action: "approve" }, "Đã ghi vào số liệu"));
      } }, "Ghi vào số liệu"),
      h("button", { class: "btn sm", type: "button", onclick: () => editForm(x, decide) }, "Sửa số"), source(x),
      h("button", { class: "btn sm ghost", type: "button", onclick: (e) => run(e.currentTarget, () => decide(x, { action: "dismiss" }, "Đã bỏ qua")) }, "Bỏ qua")));
  return h("section", { class: "panel gap" },
    h("header", { class: "sec-head" }, h("h2", {}, "Báo cáo lệch với phần mềm"), h("span", { class: "sec-count" }, c.mismatches.length),
      h("button", { class: "btn sm", type: "button", onclick: () => askAssistant("Số liệu trong báo cáo có lệch với CRM, kế toán không?") }, icon("spark"), "Hỏi trợ lý")),
    c.mismatches.length ? h("ul", { class: "checks" }, c.mismatches.map(bad)) : h("p", { class: "empty" }, `Không còn chỗ lệch nào chưa xem. ${c.matched} số trong ${c.days} ngày qua đều khớp.`),
    h("p", { class: "checks-note muted small" }, "Bàn điều hành luôn theo số của CRM và kế toán. Chênh do người viết làm tròn thì không tính là lệch."),
    h("header", { class: "sec-head" }, h("h2", {}, "Số xưởng chờ duyệt"), h("span", { class: "sec-count" }, c.pending.length)),
    c.pending.length ? h("ul", { class: "checks" }, c.pending.map(wait)) : h("p", { class: "empty" }, "Không có số nào chờ duyệt. Xưởng gửi báo cáo mới thì số hiện ở đây."));
}

function editForm(x, decide) {
  const percent = x.code === "ty_le_loi";
  const input = h("input", { name: "value", inputMode: "decimal", required: true, value: x.value.toLocaleString("vi-VN"), autocomplete: "off" });
  const form = h("form", { id: "figure-form" }, h("p", { class: "muted" }, `${x.sender}: “${x.quote}”`), h("label", {}, percent ? "Tỷ lệ lỗi đúng (%)" : "Số đúng (bộ đèn)", input));
  const save = h("button", { class: "btn primary", type: "submit", form: "figure-form" }, "Ghi vào số liệu");
  onSubmit(form, save, async () => {
    const value = Number(input.value.trim().replace(/\./g, "").replace(",", "."));
    if (!Number.isFinite(value) || value < 0) throw new Error("Chưa hiểu số này. Ví dụ: 1.930 hoặc 0,91");
    await decide(x, { action: "approve", value }, "Đã ghi số đã sửa");
    closeModal();
  });
  openModal({ title: `${place(x)}, ngày ${dm(x.day)}`, body: form, footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save] });
}

/* ----- Cơ hội bán hàng ----- */
function dealsPanel(p) {
  if (!p.deals.length) return null;
  return h("section", { class: "panel gap" },
    h("header", { class: "sec-head" }, h("h2", {}, "Cơ hội bán hàng trong CRM"), h("span", { class: "sec-count" }, p.deals.length), h("span", { class: "muted small" }, `Tổng ${vnd(p.total)}`)),
    h("div", { class: "table-wrap" }, h("table", { class: "deals" },
      h("thead", {}, h("tr", {}, h("th", {}, "Cơ hội"), h("th", { class: "num" }, "Giá trị"), h("th", {}, "Giai đoạn"), h("th", {}, "Dự kiến chốt"), h("th", {}, "Người lo"))),
      h("tbody", {}, p.deals.map((x) => h("tr", {}, h("td", {}, h("b", {}, x.name), x.note ? h("p", { class: "muted small" }, x.note) : null), h("td", { class: "num" }, vnd(x.amount)), h("td", {}, x.stage_name),
        h("td", {}, x.close_day ? dm(x.close_day) : "", x.late ? h("span", { class: "badge danger" }, "Quá ngày") : null), h("td", {}, x.owner || "")))))),
    h("p", { class: "checks-note muted small" }, `Nhân với khả năng thành công theo giai đoạn (${p.stages.map((s) => `${s.name.toLowerCase()} ${Math.round(s.chance * 100)}%`).join(", ")}) thì còn khoảng ${vnd(p.expected)}. Các tỷ lệ này là ước lượng, không lấy từ CRM.`));
}

function historyPanel(sources) {
  const rows = sources.flatMap((s) => s.runs.map((r) => ({ ...r, label: s.label }))).sort((a, b) => (a.started_at < b.started_at ? 1 : -1));
  return h("details", { class: "panel panel-pad gap runs" }, h("summary", {}, "Các lần đồng bộ gần đây", icon("right")),
    h("ul", { class: "facts" }, rows.map((r) => h("li", { class: r.error ? "danger-text" : null }, `${when(r.started_at)}, ${r.label}: ${r.error || r.summary}`))));
}
