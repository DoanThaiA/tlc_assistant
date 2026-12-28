/* Nhân viên. */
import { $, api, closeModal, confirmBox, debounce, fail, fmtDate, h, openModal, qs, toast } from "../core.js";
import { reportFilter } from "./reports.js";

const empFilter = { q: "", show_inactive: true };

export async function viewEmployees(root) {
  const tableBox = h("div", { class: "table-wrap" });
  const countEl = h("span", { class: "muted" });
  const toolbar = h("div", { class: "toolbar" },
    h("label", { class: "field grow" }, "Tìm nhân viên",
      h("input", { type: "search", value: empFilter.q, placeholder: "tên, email, phòng ban",
        oninput: debounce((e) => { empFilter.q = e.target.value; load(); }) })),
    h("label", { class: "check-label field" },
      h("input", { type: "checkbox", checked: empFilter.show_inactive, onchange: (e) => { empFilter.show_inactive = e.target.checked; load(); } }),
      "Hiện cả người đã ngừng theo dõi"));

  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Nhân viên"),
      h("div", { class: "actions" },
        h("button", { class: "btn", type: "button", onclick: () => importEmployees(load) }, "Nhập CSV"),
        h("button", { class: "btn primary", type: "button", onclick: () => employeeForm(null, load) }, "+ Thêm nhân viên"))),
    h("p", { class: "muted" }, "Danh sách người phải nộp báo cáo hằng ngày — dùng để biết ai chưa nộp. Xoá nhân viên không xoá báo cáo đã lưu."),
    h("div", { class: "panel" }, toolbar, tableBox, h("div", { class: "pager" }, countEl)));

  async function load() {
    let list;
    try {
      list = await api("GET", "/api/employees" + qs({ q: empFilter.q, include_inactive: empFilter.show_inactive ? 1 : 0 }));
    } catch (e) { return fail(e); }
    countEl.textContent = `${list.length} nhân viên`;
    if (!list.length) {
      tableBox.replaceChildren(h("div", { class: "empty" }, empFilter.q ? "Không tìm thấy." : "Chưa có nhân viên. Bấm “+ Thêm nhân viên” hoặc “Nhập CSV”."));
      return;
    }
    tableBox.replaceChildren(h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "Họ tên"), h("th", {}, "Email"), h("th", {}, "Phòng ban"),
        h("th", {}, "Báo cáo"), h("th", {}, "Gần nhất"), h("th", {}, "Trạng thái"), h("th", {}))),
      h("tbody", {}, list.map((e) => h("tr", {},
        h("td", {}, h("strong", {}, e.name), e.zalo_name ? h("div", { class: "small muted" }, "Zalo: " + e.zalo_name) : null),
        h("td", {}, e.email),
        h("td", {}, e.department || h("span", { class: "muted" }, "—")),
        h("td", {}, h("a", { href: "#/reports", onclick: () => { Object.assign(reportFilter, { employee: e.email, offset: 0 }); } }, String(e.report_count))),
        h("td", { class: "nowrap" }, e.last_report_date ? fmtDate(e.last_report_date) : h("span", { class: "muted" }, "—")),
        h("td", {}, h("label", { class: "check-label" },
          h("input", { type: "checkbox", checked: !!e.active, onchange: async (ev) => {
            try {
              await api("PUT", `/api/employees/${e.id}`, { active: ev.target.checked });
              toast(ev.target.checked ? `Đang theo dõi ${e.name}` : `Ngừng theo dõi ${e.name}`);
              load();
            } catch (ex) { ev.target.checked = !ev.target.checked; fail(ex); }
          } }),
          h("span", { class: "badge " + (e.active ? "ok" : "") }, e.active ? "Theo dõi" : "Ngừng"))),
        h("td", { class: "actions" },
          h("button", { class: "btn sm", type: "button", onclick: () => employeeForm(e, load) }, "Sửa"),
          h("button", { class: "btn danger sm", type: "button", onclick: async () => {
            if (!(await confirmBox("Xoá nhân viên", `Xoá ${e.name} (${e.email}) khỏi danh sách? ${e.report_count} báo cáo đã lưu vẫn được giữ lại.`))) return;
            try { await api("DELETE", `/api/employees/${e.id}`); toast("Đã xoá nhân viên"); load(); } catch (ex) { fail(ex); }
          } }, "Xoá")))))));
  }
  await load();
}

export function employeeForm(e, onSaved) {
  const isEdit = !!(e && e.id);
  const v = e || {};
  const form = h("form", { class: "form-grid", id: "emp-form" },
    h("label", {}, "Họ tên *", h("input", { name: "name", required: true, value: v.name || "" })),
    h("label", {}, "Email *", h("input", { name: "email", type: "email", required: true, value: v.email || "" })),
    h("label", {}, "Phòng ban", h("input", { name: "department", value: v.department || "" })),
    h("label", {}, "Tên trên Zalo", h("input", { name: "zalo_name", value: v.zalo_name || "", placeholder: "nếu khác họ tên" }),
      h("span", { class: "muted small" }, "Để trợ lý hiểu \"anh Dũng\" là ai và @ đúng người khi nhắc việc")),
    h("label", { class: "check-label full" }, h("input", { name: "active", type: "checkbox", checked: v.active !== 0 && v.active !== false }),
      "Theo dõi việc nộp báo cáo"));
  const save = h("button", { class: "btn primary", type: "submit", form: "emp-form" }, isEdit ? "Lưu" : "Thêm");
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const el = (n) => form.elements.namedItem(n);
    const payload = { name: el("name").value, email: el("email").value, department: el("department").value,
      zalo_name: el("zalo_name").value, active: el("active").checked };
    save.disabled = true;
    try {
      if (isEdit) await api("PUT", `/api/employees/${e.id}`, payload);
      else await api("POST", "/api/employees", payload);
      toast(isEdit ? "Đã lưu nhân viên" : "Đã thêm nhân viên");
      closeModal();
      onSaved && onSaved();
    } catch (ex) { fail(ex); } finally { save.disabled = false; }
  });
  openModal({
    title: isEdit ? "Sửa nhân viên" : "Thêm nhân viên",
    body: form,
    footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save],
  });
  setTimeout(() => form.elements.namedItem("name").focus(), 50);
}

function importEmployees(onDone) {
  const ta = h("textarea", { rows: 10, placeholder: "email,name,department\nan.nguyen@congty.vn,Nguyễn Văn An,Kinh doanh" });
  const file = h("input", { type: "file", accept: ".csv,text/csv", onchange: async () => {
    if (file.files[0]) ta.value = await file.files[0].text();
  } });
  const result = h("div");
  const go = h("button", { class: "btn primary", type: "button", onclick: async () => {
    go.disabled = true;
    try {
      const r = await api("POST", "/api/employees/import", { csv: ta.value });
      toast(`Đã nhập ${r.imported} nhân viên`);
      result.replaceChildren(
        h("p", {}, `Đã nhập/cập nhật ${r.imported} nhân viên.`),
        r.errors.length ? h("ul", { class: "error" }, r.errors.map((x) => h("li", {}, `Dòng ${x.line}: ${x.error}`))) : null);
      onDone && onDone();
      if (!r.errors.length) closeModal();
    } catch (ex) { fail(ex); } finally { go.disabled = false; }
  } }, "Nhập");
  openModal({
    title: "Nhập nhân viên từ CSV",
    body: [
      h("p", { class: "muted" }, "Mỗi dòng: email,họ tên,phòng ban. Dòng tiêu đề là tuỳ chọn. Email đã có sẽ được cập nhật."),
      h("label", {}, "Chọn file CSV", file),
      h("div", { class: "spacer" }),
      h("label", {}, "hoặc dán nội dung", ta),
      result,
    ],
    footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Đóng"), go],
  });
}
