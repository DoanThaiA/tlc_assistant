/* Lịch báo cáo tự động gửi CEO. */
import { $, api, closeModal, confirmBox, fail, fmtDateTime, h, openModal, qs, toast } from "../core.js";
import { clip } from "./replies.js";
import { WEEKDAY_OPTS, outboxBadge, pagerFor, statCard } from "./tasks.js";

const RUN_STATUS = {
  pending: ["Chờ chạy", "primary"], fired: ["Đang chạy", "warn"], done: ["Đã gửi", "ok"],
  skipped: ["Bỏ qua", ""], failed: ["Lỗi", "danger"], expired: ["Không có kết quả", "danger"],
};
const runFilter = { schedule_id: "", status: "", offset: 0, limit: 30 };

function runBadge(r) {
  const [l, c] = RUN_STATUS[r.status] || [r.status, ""];
  return h("span", { class: "badge " + c, title: r.error || r.note || null }, l);
}
function weekdaysLabel(days) {
  const s = [...days].sort((a, b) => a - b).join(",");
  if (s === "1,2,3,4,5") return "T2–T6";
  if (s === "1,2,3,4,5,6") return "T2–T7";
  if (s === "1,2,3,4,5,6,7") return "Hằng ngày";
  return days.map((d) => (WEEKDAY_OPTS.find(([v]) => v === d) || [d, d])[1]).join(", ");
}

export async function viewSchedules(root) {
  const statsBox = h("div", { class: "grid cards" });
  const warnBox = h("div");
  const tableBox = h("div", { class: "table-wrap" });
  const runsBox = h("div", { class: "table-wrap" });
  const runsPager = h("div", { class: "pager" });
  const runsToolbar = h("div", { class: "toolbar" });
  let data = null;

  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Lịch tự động"),
      h("div", { class: "actions" }, h("button", { class: "btn primary", type: "button", onclick: () => scheduleForm(null, data, load) }, "+ Thêm lịch"))),
    h("p", { class: "muted" }, "Báo cáo định kỳ trợ lý gửi CEO trên Zalo. Tới giờ, trợ lý tra cứu email, Zalo và việc, soạn báo cáo rồi gửi. "
      + "CEO cũng có thể nhắn trợ lý: “lịch nào đang chạy”, “mỗi sáng 7h45 gửi anh điểm tin”, “tắt cảnh báo”."),
    warnBox, statsBox,
    h("div", { class: "panel" }, tableBox),
    h("div", { class: "spacer" }),
    h("div", { class: "panel" },
      h("div", { class: "panel-pad" }, h("div", { class: "page-head" }, h("h2", {}, "Các lượt chạy"),
        h("div", { class: "actions" }, h("button", { class: "btn sm", type: "button", onclick: () => loadRuns() }, "Tải lại")))),
      runsToolbar, runsBox, runsPager));

  async function load() {
    tableBox.replaceChildren(h("div", { class: "empty" }, "Đang tải…"));
    try { data = await api("GET", "/api/schedules"); } catch (e) { fail(e); return; }
    const s = data.stats;
    const warns = [];
    const wk = data.worker || {};
    if (wk.mode === "none") warns.push("Lịch chưa có ai chạy. Bật trợ lý tự động trên máy chủ (ASSISTANT_AUTOMATION=1), hoặc nối routine bên ngoài (ROUTINE_WEBHOOK_URL hay Chrome extension)."
      + (wk.extension_last_seen ? ` Extension lấy lượt lần cuối: ${fmtDateTime(wk.extension_last_seen)}.` : ""));
    if (!data.scheduler) warns.push("Bộ hẹn giờ đang tắt (TASK_SCHEDULER=0) — lịch không tự chạy.");
    if (!data.ceo_conversation) warns.push("Chưa có hội thoại nhắn riêng với CEO (bật trả lời + nhắn chủ động) ở tab Nhóm Zalo — lịch gửi CEO chưa có nơi nhận.");
    warnBox.replaceChildren(...warns.map((w) => h("div", { class: "notice" }, w)));
    statsBox.replaceChildren(
      statCard("Lịch đang bật", `${s.enabled}/${s.total}`, s.enabled ? "ok" : "muted", data.ceo_conversation ? "Gửi CEO: " + data.ceo_conversation : "Chưa có chat CEO"),
      statCard("Lượt chạy 7 ngày", s.runs_7d, "primary", null, () => { runFilter.status = ""; runFilter.offset = 0; loadRuns(); }),
      statCard("Lỗi / không kết quả 7 ngày", s.failed_7d, s.failed_7d ? "danger" : "ok", null, () => { runFilter.status = "failed"; runFilter.offset = 0; loadRuns(); }),
      statCard("Đang chạy", s.open, s.open ? "warn" : "muted", "Đang soạn báo cáo", () => { runFilter.status = "open"; runFilter.offset = 0; loadRuns(); }),
      statCard("Người chạy lịch", wk.builtin ? "Trợ lý" : wk.mode === "server" ? "Routine" : wk.mode === "extension" ? "Extension" : "Chưa có",
        wk.mode === "none" ? "danger" : "ok",
        wk.builtin ? "Chạy ngay trong máy chủ này" : wk.mode === "server" ? "ROUTINE_WEBHOOK_URL" : wk.extension_last_seen ? "Extension: " + fmtDateTime(wk.extension_last_seen) : "Extension chưa kết nối"));
    if (!data.schedules.length) {
      tableBox.replaceChildren(h("div", { class: "empty" }, "Chưa có lịch nào — bấm “+ Thêm lịch”."));
      return;
    }
    tableBox.replaceChildren(h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "Bật"), h("th", {}, "Lịch"), h("th", {}, "Giờ"), h("th", {}, "Ngày"),
        h("th", {}, "Gửi vào"), h("th", {}, "Lần tới"), h("th", {}, "Gần nhất"), h("th", {}))),
      h("tbody", {}, data.schedules.map((x) => h("tr", {},
        h("td", {}, h("input", { type: "checkbox", checked: x.enabled, title: x.enabled ? "Tắt lịch" : "Bật lịch", onchange: async (e) => {
          try {
            await api("PUT", `/api/schedules/${x.id}`, { enabled: e.target.checked });
            toast(e.target.checked ? `Đã bật “${x.name}”` : `Đã tắt “${x.name}”`);
            load();
          } catch (ex) { e.target.checked = !e.target.checked; fail(ex); }
        } })),
        h("td", { class: "subject" }, h("div", { class: "title" }, `#${x.id} ${x.name}`),
          h("div", { class: "preview" }, [x.preset_name, x.skip_if_empty ? "không có gì mới thì không gửi" : null,
            x.instructions ? "có yêu cầu riêng" : null].filter(Boolean).join(" · "))),
        h("td", { class: "nowrap" }, x.times.join(", ")),
        h("td", { class: "nowrap" }, weekdaysLabel(x.weekdays)),
        h("td", {}, x.target || h("span", { class: "danger-text" }, "chưa có"), x.target_is_ceo ? h("div", { class: "small muted" }, "chat CEO") : null),
        h("td", { class: "nowrap small" }, x.next_run ? fmtDateTime(x.next_run) : h("span", { class: "muted" }, "—")),
        h("td", { class: "small" }, x.last_run ? [runBadge(x.last_run), h("div", { class: "muted nowrap" }, fmtDateTime(x.last_run.slot))] : h("span", { class: "muted" }, "chưa chạy")),
        h("td", { class: "actions nowrap" },
          h("button", { class: "btn sm", type: "button", title: "Chạy ngay một lượt (gửi thật cho CEO)", onclick: async (e) => {
            e.target.disabled = true;
            try {
              const r = await api("POST", `/api/schedules/${x.id}/run`, {});
              toast(r.warning || `Trợ lý đang soạn báo cáo (lượt #${r.id}), xong sẽ gửi qua Zalo`, !!r.warning);
              load(); loadRuns();
            } catch (ex) { fail(ex); } finally { e.target.disabled = false; }
          } }, "Chạy ngay"),
          h("button", { class: "btn sm", type: "button", onclick: () => scheduleForm(x, data, load) }, "Sửa")))))));
    runsToolbar.replaceChildren(
      h("label", { class: "field" }, "Lịch", h("select", { onchange: (e) => { runFilter.schedule_id = e.target.value; runFilter.offset = 0; loadRuns(); } },
        h("option", { value: "" }, "Tất cả"),
        data.schedules.map((x) => h("option", { value: x.id, selected: String(x.id) === String(runFilter.schedule_id) }, `#${x.id} ${x.name}`)))),
      h("label", { class: "field" }, "Trạng thái", h("select", { onchange: (e) => { runFilter.status = e.target.value; runFilter.offset = 0; loadRuns(); } },
        h("option", { value: "" }, "Tất cả"),
        h("option", { value: "open", selected: runFilter.status === "open" }, "Đang chạy / chờ"),
        Object.entries(RUN_STATUS).filter(([k]) => !["pending", "fired"].includes(k))
          .map(([k, [l]]) => h("option", { value: k, selected: runFilter.status === k }, l)))));
  }

  async function loadRuns() {
    runsBox.replaceChildren(h("div", { class: "empty" }, "Đang tải…"));
    let res;
    try { res = await api("GET", "/api/schedules/runs" + qs(runFilter)); } catch (e) { fail(e); return; }
    pagerFor(runsPager, runFilter, res.total, loadRuns);
    if (!res.runs.length) { runsBox.replaceChildren(h("div", { class: "empty" }, "Chưa có lượt chạy nào.")); return; }
    runsBox.replaceChildren(h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "#"), h("th", {}, "Giờ chạy"), h("th", {}, "Lịch"), h("th", {}, "Kiểu"),
        h("th", {}, "Trạng thái"), h("th", {}, "Tin đã gửi"), h("th", {}, "Ghi chú"))),
      h("tbody", {}, res.runs.map((r) => h("tr", { class: "clickable", onclick: () => runDetail(r.id, () => { load(); loadRuns(); }) },
        h("td", { class: "muted nowrap" }, `#${r.id}`),
        h("td", { class: "nowrap" }, fmtDateTime(r.slot)),
        h("td", {}, r.schedule_name),
        h("td", { class: "small muted" }, r.source === "manual" ? "Chạy tay" : "Theo lịch"),
        h("td", {}, runBadge(r), r.attempts > 1 ? h("div", { class: "small muted" }, `gọi ${r.attempts} lần`) : null),
        h("td", { class: "small" }, r.outbox_ids.length ? String(r.outbox_ids.length) : "—"),
        h("td", { class: "small" }, clip(r.error || r.note || "", 120)))))));
  }

  await load();
  await loadRuns();
}

async function runDetail(id, onChange) {
  let r;
  try { r = await api("GET", `/api/schedules/runs/${id}`); } catch (e) { return fail(e); }
  const row = (k, v) => (v ? [h("dt", {}, k), h("dd", {}, v)] : []);
  const open = r.status === "pending" || r.status === "fired";
  openModal({
    title: `Lượt #${r.id} — ${r.schedule_name}`,
    wide: true,
    body: [
      h("dl", { class: "meta" },
        row("Trạng thái", runBadge(r)), row("Giờ chạy", fmtDateTime(r.slot)),
        row("Kiểu", r.source === "manual" ? "Chạy tay" : "Theo lịch"),
        row("Dữ liệu từ", r.since ? fmtDateTime(r.since) : null),
        row("Bắt đầu", r.fired_at ? `${fmtDateTime(r.fired_at)} (${r.attempts} lần${r.fired_by ? ", qua " + (r.fired_by === "server" ? "máy chủ" : r.fired_by) : ""})` : null),
        row("Phiên Claude", r.session_url ? h("a", { href: r.session_url, target: "_blank", rel: "noopener" }, "Mở phiên") : null),
        row("Kết thúc", r.finished_at ? fmtDateTime(r.finished_at) : null),
        row("Ghi chú", r.note), row("Lỗi", r.error)),
      h("h2", { class: "mt" }, `Tin đã gửi (${r.messages.length})`),
      r.messages.length ? r.messages.map((o) => [
        h("div", { class: "small muted" }, `${o.conversation} · `, outboxBadge(o), ` · ${fmtDateTime(o.sent_at || o.send_after)}`),
        h("pre", { class: "body-text" }, o.text)]) : h("p", { class: "muted" }, "Chưa có tin nào."),
    ],
    footer: [
      open ? h("button", { class: "btn danger left", type: "button", onclick: async () => {
        try { await api("POST", `/api/schedules/runs/${r.id}/close`, {}); toast("Đã đóng lượt"); closeModal(); onChange && onChange(); } catch (e) { fail(e); }
      } }, "Đóng lượt (đánh dấu lỗi)") : null,
      h("button", { class: "btn", type: "button", onclick: closeModal }, "Đóng"),
    ],
  });
}

async function scheduleForm(x, data, onSaved) {
  const isEdit = !!(x && x.id);
  const presets = (data && data.presets) || [];
  const pmap = Object.fromEntries(presets.map((p) => [p.code, p]));
  const first = pmap.diem_tin_sang || presets[0] || { code: "custom", times: ["08:00"], weekdays: [1, 2, 3, 4, 5], skip_if_empty: false, name: "" };
  const v = x || { preset: first.code, name: first.name, times: first.times, weekdays: first.weekdays, skip_if_empty: first.skip_if_empty, enabled: true };
  let convs = [];
  try { convs = (await api("GET", "/api/zalo/conversations")).conversations.filter((c) => c.watch && c.notify); } catch (e) { fail(e); }
  const desc = h("p", { class: "muted small full" }, (pmap[v.preset] || {}).desc || "");
  const form = h("form", { class: "form-grid", id: "schedule-form" },
    h("label", {}, "Loại lịch", h("select", { name: "preset", onchange: (e) => {
      const p = pmap[e.target.value];
      if (!p) return;
      desc.textContent = p.desc;
      if (!isEdit) {
        el("name").value = p.name;
        el("times").value = p.times.join(", ");
        el("skip_if_empty").checked = p.skip_if_empty;
        for (const cb of form.querySelectorAll('input[name="wd"]')) cb.checked = p.weekdays.includes(Number(cb.value));
      }
    } }, presets.map((p) => h("option", { value: p.code, selected: p.code === v.preset }, p.name)))),
    h("label", {}, "Tên lịch", h("input", { name: "name", maxLength: 120, value: v.name || "" })),
    desc,
    h("label", {}, "Giờ chạy", h("input", { name: "times", required: true, value: (v.times || []).join(", "), placeholder: "vd 07:45 hoặc 10:00, 14:00" }),
      h("span", { class: "muted small" }, "Nhiều giờ cách dấu phẩy, dạng HH:MM")),
    h("label", {}, "Gửi vào", h("select", { name: "conversation" },
      h("option", { value: "" }, `Chat riêng với CEO${data && data.ceo_conversation ? " (" + data.ceo_conversation + ")" : ""}`),
      convs.filter((c) => !(data && c.name === data.ceo_conversation)).map((c) => h("option", { value: c.name, selected: !x?.target_is_ceo && c.name === x?.target }, c.name)))),
    h("fieldset", { class: "full options" }, h("legend", {}, "Ngày chạy"),
      h("div", { class: "seg-group" }, WEEKDAY_OPTS.map(([d, l]) => h("label", { class: "check-label" },
        h("input", { type: "checkbox", name: "wd", value: d, checked: (v.weekdays || []).includes(d) }), l)))),
    h("label", { class: "check-label" }, h("input", { name: "skip_if_empty", type: "checkbox", checked: !!v.skip_if_empty }),
      "Không có gì mới thì không gửi"),
    h("label", { class: "check-label" }, h("input", { name: "enabled", type: "checkbox", checked: v.enabled !== false }), "Bật lịch"),
    h("label", { class: "full" }, "Yêu cầu thêm cho trợ lý (bắt buộc với lịch Tuỳ chỉnh)",
      h("textarea", { name: "instructions", rows: 4, class: "short", maxLength: 4000, value: v.instructions || "",
        placeholder: "vd: Tổng hợp doanh số và vướng mắc của các NPP miền Bắc từ email + nhóm Zalo kinh doanh trong ngày" })));
  const el = (n) => form.elements.namedItem(n);
  const save = h("button", { class: "btn primary", type: "submit", form: "schedule-form" }, isEdit ? "Lưu" : "Thêm");
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const payload = {
      preset: el("preset").value, name: el("name").value, times: el("times").value,
      weekdays: [...form.querySelectorAll('input[name="wd"]:checked')].map((c) => Number(c.value)),
      conversation: el("conversation").value, skip_if_empty: el("skip_if_empty").checked,
      enabled: el("enabled").checked, instructions: el("instructions").value,
    };
    if (!payload.weekdays.length) { toast("Chọn ít nhất một ngày chạy", true); return; }
    save.disabled = true;
    try {
      const res = isEdit ? await api("PUT", `/api/schedules/${x.id}`, payload) : await api("POST", "/api/schedules", payload);
      toast(res.warning || (isEdit ? `Đã lưu lịch #${res.id}` : `Đã thêm lịch #${res.id}`), !!res.warning);
      closeModal();
      onSaved && onSaved();
    } catch (e) { fail(e); } finally { save.disabled = false; }
  });
  openModal({
    title: isEdit ? `Sửa lịch #${x.id}` : "Thêm lịch tự động",
    wide: true,
    body: form,
    footer: [
      isEdit ? h("button", { class: "btn danger left", type: "button", onclick: async () => {
        if (!(await confirmBox("Xoá lịch", `Xoá lịch #${x.id} “${x.name}” cùng lịch sử các lượt chạy? Muốn giữ lịch sử thì chỉ cần tắt lịch.`))) return;
        try { await api("DELETE", `/api/schedules/${x.id}`); toast("Đã xoá lịch"); onSaved && onSaved(); } catch (e) { fail(e); }
      } }, "Xoá") : null,
      h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save],
  });
}
