/* Tình hình dữ liệu: số email, nộp báo cáo, trạng thái hệ thống, kết nối MCP. */
import {
  $, WEEKDAYS, addDays, api, catLabel, fail, fmtDate, fmtDateTime, h, initials, loadMeta, longDate, qs, state,
  toast,
} from "../core.js";
import { employeeForm } from "./employees.js";
import { showMessages } from "./messages.js";
import { reportFilter } from "./reports.js";

export async function viewOverview(root) {
  const today = state.me.today;
  const [ov, st, todaySubs] = await Promise.all([
    loadMeta(),
    api("GET", "/api/stats" + qs({ date_from: addDays(today, -13), date_to: today })),
    api("GET", "/api/submissions" + qs({ date: today })),
  ]);
  const lastImport = ov.recent_imports && ov.recent_imports[0];
  const zl = ov.zalo || {};
  const ocr = ov.ocr || {};
  const perDay = Object.fromEntries(st.per_day.map((d) => [d.report_date, d.reports]));

  const icon = (paths) => {
    const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("aria-hidden", "true");
    for (const d of paths) {
      const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
      p.setAttribute("d", d);
      s.append(p);
    }
    return s;
  };
  const ICONS = {
    inbox: ["M22 12h-6l-2 3h-4l-2-3H2", "M5.5 5h13l3.5 7v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-6z"],
    check: ["M20 6 9 17l-5-5"],
    mail: ["M2 6a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2z", "m22 7-10 6L2 7"],
    chat: ["M21 12a8 8 0 0 1-11.5 7.2L4 21l1.8-5.5A8 8 0 1 1 21 12z"],
  };
  const card = ({ label, value, sub, icon: ic, tone = "", meter, href }) => {
    const c = h("div", { class: "panel panel-pad card" },
      ic ? h("span", { class: "icon-chip " + tone }, icon(ICONS[ic])) : null,
      h("div", { class: "label" }, label),
      h("div", { class: "value" }, value),
      meter != null ? (() => { const m = h("div", { class: "meter " + tone }, h("span")); m.firstChild.style.width = `${Math.round(meter * 100)}%`; return m; })() : null,
      sub ? h("div", { class: "sub" }, sub) : null);
    return href ? h("a", { href, class: "card-link" }, c) : c;
  };

  // ----- Thẻ số liệu -----
  const active = todaySubs.employees_active || 0;
  const submitted = todaySubs.submitted_count || 0;
  const todayCount = perDay[today] || 0;
  const subsValue = active ? h("span", {}, String(submitted), h("small", {}, ` / ${active}`)) : "—";
  const cards = h("div", { class: "grid cards four" },
    card({ label: "Chờ duyệt", value: ov.pending ?? 0, icon: "inbox", tone: ov.pending ? "warn" : "ok", href: "#/pending",
      sub: ov.pending ? "Trợ lý lọc ở lượt kế tiếp" : "Đã duyệt hết" }),
    card({ label: "Nộp báo cáo hôm nay", value: subsValue, icon: "check",
      tone: !active ? "" : submitted >= active ? "ok" : "warn", meter: active ? submitted / active : null,
      sub: !active ? "Chưa có danh sách nhân viên" : todaySubs.missing_count ? `${todaySubs.missing_count} người chưa nộp` : "Tất cả đã nộp",
      href: "#/overview" }),
    card({ label: "Email đã lưu", value: (ov.total_reports ?? 0).toLocaleString("vi-VN"), icon: "mail", href: "#/reports",
      sub: todayCount ? `+${todayCount} hôm nay · ${(ov.by_status && ov.by_status.discarded) || 0} đã loại`
        : `${(ov.by_status && ov.by_status.discarded) || 0} email đã loại` }),
    card({ label: "Trợ lý trả lời hôm nay", value: zl.replies_sent_today ?? 0, icon: "chat", href: "#/replies",
      sub: `${zl.reply_conversations ?? 0} hội thoại được trả lời · ${zl.watched_conversations ?? 0} đang theo dõi` }));
  cards.querySelector('a[href="#/overview"]').addEventListener("click", (e) => {
    e.preventDefault();
    subsBox.scrollIntoView({ behavior: "smooth", block: "start" });
  });

  // ----- Biểu đồ 14 ngày -----
  const days = Array.from({ length: 14 }, (_, i) => addDays(today, i - 13));
  const max = Math.max(1, ...days.map((d) => perDay[d] || 0));
  const total14 = days.reduce((s, d) => s + (perDay[d] || 0), 0);
  const bars = h("div", { class: "bars" }, days.map((d) => {
    const n = perDay[d] || 0;
    const fill = h("div", { class: "fill" + (n ? "" : " zero"), title: `${fmtDate(d)}: ${n} email` });
    fill.style.height = `${Math.max(2, (n / max) * 100)}%`;
    const wd = WEEKDAYS[new Date(d + "T00:00:00").getDay()];
    return h("div", { class: "bar" }, h("span", { class: "n" }, n || ""), fill,
      h("span", { class: "d" }, h("span", { class: "wd" }, wd + " "), d.slice(8)));
  }));

  // ----- Theo nhóm -----
  const cats = (ov.categories || []).slice(0, 8);
  const catMax = Math.max(1, ...cats.map((c) => c.count));
  const catList = cats.length
    ? h("ul", { class: "cat-list" }, cats.map((c) => {
      const mini = h("div", { class: "mini" }, h("span"));
      mini.firstChild.style.width = `${(c.count / catMax) * 100}%`;
      return h("li", {},
        h("div", { class: "bar-cell" },
          h("a", { href: "#/reports", title: c.name, onclick: () => Object.assign(reportFilter, {
            category: c.code.startsWith("(") ? "" : c.code, status: "kept", offset: 0 }) }, catLabel(c.code)),
          mini),
        h("span", { class: "badge" }, c.count));
    }))
    : h("p", { class: "muted" }, "Chưa có email nào được lưu.");

  // ----- Tình hình nộp báo cáo -----
  const subsBox = h("div", { class: "panel panel-pad", id: "subs" });
  const dateInput = h("input", { type: "date", value: today, max: today, onchange: () => loadSubs(dateInput.value) });
  dateInput.style.width = "auto";

  async function loadSubs(day) {
    const s = day === today ? todaySubs : await api("GET", "/api/submissions" + qs({ date: day }));
    const person = (p, badge, extra) => h("li", {},
      h("div", { class: "row-left" }, h("span", { class: "avatar" }, initials(p.name || p.email)),
        h("div", { class: "who" }, h("div", {}, p.name || p.email), h("div", {}, [p.department, p.email].filter(Boolean).join(" · ")))),
      h("div", { class: "nowrap" }, extra || null, badge));
    subsBox.replaceChildren(...[
      h("div", { class: "page-head" },
        h("div", {}, h("h2", {}, "Tình hình nộp báo cáo"),
          h("div", { class: "muted small" }, `${s.submitted_count}/${s.employees_active} nhân viên đã nộp · ${s.total_reports} báo cáo`,
            s.is_work_day ? "" : " · không phải ngày làm việc")),
        h("div", { class: "actions" }, dateInput)),
      h("div", { class: "grid two-col" },
        h("div", {}, h("h2", {}, `Chưa nộp (${s.missing_count})`),
          s.missing.length ? h("ul", { class: "people" }, s.missing.map((p) => person(p, h("span", { class: "badge danger" }, "Chưa nộp"))))
            : h("p", { class: "muted" }, s.employees_active ? "Tất cả đã nộp 🎉" : "Chưa có danh sách nhân viên.")),
        h("div", {}, h("h2", {}, `Đã nộp (${s.submitted_count})`),
          s.submitted.length ? h("ul", { class: "people" }, s.submitted.map((p) =>
            person(p, h("span", { class: "badge ok" }, p.first_sent_at ? fmtDateTime(p.first_sent_at).slice(11) : "Đã nộp"))))
            : h("p", { class: "muted" }, "Chưa có ai."))),
      s.senders_not_in_employee_list.length
        ? h("div", {}, h("h2", { class: "mt" }, "Người gửi báo cáo chưa có trong danh sách nhân viên"),
          h("ul", { class: "people" }, s.senders_not_in_employee_list.map((p) =>
            person(p, h("span", { class: "badge warn" }, `${p.report_ids.length} báo cáo`),
              h("button", { class: "btn sm", type: "button", onclick: () => employeeForm({ email: p.email, name: p.name || "" }, () => loadSubs(day)) }, "+ Thêm NV")))))
        : null].filter(Boolean));
  }

  // ----- Tình trạng hệ thống -----
  const hoursAgo = (iso) => (iso ? (Date.now() - new Date(iso).getTime()) / 36e5 : Infinity);
  const ago = (iso) => {
    if (!iso) return "chưa có";
    const m = Math.round((Date.now() - new Date(iso).getTime()) / 6e4);
    if (m < 1) return "vừa xong";
    if (m < 60) return `${m} phút trước`;
    if (m < 60 * 24) return `${Math.round(m / 60)} giờ trước`;
    return fmtDateTime(iso);
  };
  const stRow = (tone, title, sub) => h("li", {}, h("span", { class: "st-dot " + tone }),
    h("div", {}, h("div", { class: "st-title" }, title), h("div", { class: "st-sub" }, sub)));
  const sysList = h("ul", { class: "status-list" },
    stRow(!lastImport ? "danger" : hoursAgo(lastImport.at) > 24 ? "warn" : "ok", "Lấy mail từ Gmail (Apps Script)",
      lastImport ? `Lần gần nhất ${ago(lastImport.at)}: +${lastImport.inserted} mới, ${lastImport.duplicate} trùng, ${lastImport.failed} lỗi`
        : "Chưa nhận được lần nào — kiểm tra Apps Script"),
    stRow(ov.pending ? "warn" : "ok", "Lọc email",
      ov.pending ? `${ov.pending} email chờ lọc` : "Không còn email chờ lọc"),
    stRow(!zl.watched_conversations ? "" : hoursAgo(zl.last_scanned_at) > 2 ? "warn" : "ok", "Quét Zalo",
      zl.watched_conversations ? h("span", {}, `Lần quét gần nhất: ${ago(zl.last_scanned_at)} · `,
        h("a", { href: "#/messages", onclick: (e) => { e.preventDefault(); showMessages({ date_from: today, date_to: today }); } },
          `${zl.today ?? 0} tin công việc hôm nay`))
        : "Chưa theo dõi hội thoại nào"),
    stRow(!ocr.enabled ? "" : ocr.paused ? "danger" : ocr.queued ? "warn" : "ok", "OCR file scan / ảnh",
      !ocr.enabled ? "Đang tắt — đặt OCR_SPACE_API_KEY trong .env để bật"
        : `${ocr.queued ? `${ocr.queued} file đang chờ` : "Không có file chờ"} · ${ocr.used_today}/${ocr.daily_limit} lượt hôm nay`
          + (ocr.paused ? " · tạm dừng (OCR.space từ chối)" : "")));

  const mcpUrl = location.origin + (state.me.mcp_path || "/mcp");
  const urlInput = h("input", { value: mcpUrl + "?key=<API key>", readOnly: true, onfocus: (e) => e.target.select() });

  root.append(
    h("div", { class: "page-head" },
      h("div", {}, h("h1", {}, "Tình trạng dữ liệu"),
        h("p", { class: "page-sub" }, `${longDate(today)} · ${state.me.timezone}`))),
    cards,
    h("div", { class: "grid three-col" },
      h("div", { class: "panel panel-pad" },
        h("div", { class: "page-head" }, h("h2", {}, "Email đã lưu 14 ngày gần đây"), h("span", { class: "muted small" }, `${total14} email`)),
        bars),
      h("div", { class: "panel panel-pad" },
        h("div", { class: "page-head" }, h("h2", {}, "Theo nhóm"), h("a", { href: "#/reports", class: "small" }, "Xem tất cả")),
        catList)),
    h("div", { class: "spacer" }),
    subsBox,
    h("div", { class: "spacer" }),
    h("div", { class: "grid two-col" },
      h("div", { class: "panel panel-pad" }, h("h2", {}, "Tình trạng hệ thống"), sysList),
      h("div", { class: "panel panel-pad" },
        h("h2", {}, "Kết nối từ ngoài (MCP)"),
        h("div", { class: "flow" }, h("span", { class: "step" }, "Gmail"), "→", h("span", { class: "step" }, "Apps Script"), "→",
          h("span", { class: "step" }, "Chờ duyệt"), "→", h("span", { class: "step" }, "Trợ lý lọc"), "→",
          h("span", { class: "step" }, "Hỏi đáp trên web / Zalo")),
        h("p", { class: "muted small" }, "Không bắt buộc: trợ lý đã có sẵn trên trang này. Chỉ cần URL này khi muốn hỏi dữ liệu từ ứng dụng khác hỗ trợ MCP (thay <API key> bằng key thật)."),
        h("div", { class: "copy-row" }, urlInput,
          h("button", { class: "btn", type: "button", onclick: async () => {
            try { await navigator.clipboard.writeText(mcpUrl + "?key="); toast("Đã sao chép — dán API key vào cuối"); } catch { urlInput.select(); }
          } }, "Sao chép")))),
    h("div", { class: "spacer" }),
    importLog(),
  );
  await loadSubs(today);
}

/** Nhật ký các lần Apps Script đẩy email vào; chỉ tải khi mở ra. */
function importLog() {
  const box = h("div", { class: "table-wrap" });
  const el = h("details", { class: "panel panel-pad" }, h("summary", {}, "Nhật ký nhập email"), box);
  el.addEventListener("toggle", async () => {
    if (!el.open) return;
    try {
      const data = await api("GET", "/api/imports?limit=200");
      box.replaceChildren(data.items.length
        ? h("table", {},
          h("thead", {}, h("tr", {}, ["Thời điểm", "Nguồn", "Nhận", "Mới", "Trùng", "Lỗi"].map((x) => h("th", {}, x)))),
          h("tbody", {}, data.items.map((x) => h("tr", {},
            h("td", { class: "nowrap" }, fmtDateTime(x.at)),
            h("td", {}, x.source ? h("span", { class: "badge" }, x.source) : "—"),
            h("td", {}, x.received),
            h("td", {}, x.inserted ? h("span", { class: "badge ok" }, `+${x.inserted}`) : "0"),
            h("td", { class: "muted" }, x.duplicate),
            h("td", {}, x.failed ? h("span", { class: "badge danger" }, x.failed) : "0")))))
        : h("div", { class: "empty" }, "Chưa có lần nhập nào."));
    } catch (e) { fail(e); }
  });
  return el;
}
