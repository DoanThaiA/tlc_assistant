/* Tài khoản đăng nhập (chỉ quản trị viên). */
import { $, api, closeModal, confirmBox, fail, fmtDateTime, h, openModal, toast } from "../core.js";

export async function viewUsers(root) {
  const tableBox = h("div", { class: "table-wrap" });
  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Tài khoản"),
      h("div", { class: "actions" }, h("button", { class: "btn primary", type: "button", onclick: () => userForm(null, load) }, "+ Thêm tài khoản"))),
    h("p", { class: "muted" }, "Người dùng đăng nhập cùng trang với quản trị viên và dùng được mọi chức năng, trừ trang Tài khoản này."),
    h("div", { class: "panel" }, tableBox));

  async function load() {
    let list;
    try { list = await api("GET", "/api/users"); } catch (e) { return fail(e); }
    tableBox.replaceChildren(h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "Họ tên"), h("th", {}, "Tên đăng nhập"), h("th", {}, "Vai trò"),
        h("th", {}, "Đăng nhập gần nhất"), h("th", {}, "Trạng thái"), h("th", {}))),
      h("tbody", {}, list.map((u) => {
        const admin = u.role === "admin";
        return h("tr", {},
          h("td", {}, h("strong", {}, u.name)),
          h("td", { class: "mono" }, u.username),
          h("td", {}, h("span", { class: "badge " + (admin ? "primary" : "") }, admin ? "Quản trị viên" : "Người dùng")),
          h("td", { class: "nowrap muted" }, u.last_login_at ? fmtDateTime(u.last_login_at) : "Chưa đăng nhập"),
          h("td", {}, h("label", { class: "check-label" },
            !admin && h("input", { type: "checkbox", checked: !!u.active, onchange: async (ev) => {
              try {
                await api("PUT", `/api/users/${u.id}`, { active: ev.target.checked });
                toast(ev.target.checked ? `Đã mở khoá ${u.username}` : `Đã khoá ${u.username}`);
                load();
              } catch (ex) { ev.target.checked = !ev.target.checked; fail(ex); }
            } }),
            h("span", { class: "badge " + (u.active ? "ok" : "danger") }, u.active ? "Hoạt động" : "Đã khoá"))),
          h("td", { class: "actions" },
            !admin && h("button", { class: "btn sm", type: "button", onclick: () => userForm(u, load) }, "Sửa"),
            !admin && h("button", { class: "btn danger sm", type: "button", onclick: async () => {
              if (!(await confirmBox("Xoá tài khoản", `Xoá tài khoản ${u.username} (${u.name})? Người này sẽ bị đăng xuất ngay. Dữ liệu email, Zalo không bị ảnh hưởng.`))) return;
              try { await api("DELETE", `/api/users/${u.id}`); toast("Đã xoá tài khoản"); load(); } catch (ex) { fail(ex); }
            } }, "Xoá")));
      }))));
  }
  await load();
}

function userForm(u, onSaved) {
  const isEdit = !!u;
  const v = u || {};
  const pw = h("input", { type: "password", name: "password", autocomplete: "new-password", minLength: 8, maxLength: 128, required: !isEdit });
  const err = h("p", { class: "error full", role: "alert", hidden: true });
  const form = h("form", { class: "form-grid", id: "user-form" },
    h("label", { class: "full" }, "Họ tên *", h("input", { name: "name", required: true, maxLength: 100, autocomplete: "off", value: v.name || "" })),
    h("label", { class: "full" }, "Tên đăng nhập *",
      h("input", { name: "username", required: true, minLength: 3, maxLength: 64, autocomplete: "off", autocapitalize: "none", spellcheck: false,
        value: v.username || "", disabled: isEdit, placeholder: "vd: an.nguyen" }),
      h("span", { class: "muted small" }, isEdit ? "Không đổi được tên đăng nhập." : "Chữ không dấu, số và . _ - @ ; không phân biệt hoa thường.")),
    h("label", { class: "full" }, isEdit ? "Đặt lại mật khẩu (để trống = giữ nguyên)" : "Mật khẩu ban đầu * (ít nhất 8 ký tự)", pw,
      isEdit ? h("span", { class: "muted small" }, "Ít nhất 8 ký tự. Đặt lại xong, người này bị đăng xuất khỏi mọi máy.") : null),
    h("label", { class: "check-label full" }, h("input", { type: "checkbox", onchange: (e) => { pw.type = e.target.checked ? "text" : "password"; } }), "Hiện mật khẩu"),
    err);
  const save = h("button", { class: "btn primary", type: "submit", form: "user-form" }, isEdit ? "Lưu" : "Tạo tài khoản");
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    err.hidden = true;
    const el = (n) => form.elements.namedItem(n);
    const payload = { name: el("name").value };
    if (pw.value) payload.password = pw.value;
    if (!isEdit) payload.username = el("username").value;
    save.disabled = true;
    try {
      if (isEdit) await api("PUT", `/api/users/${u.id}`, payload);
      else await api("POST", "/api/users", payload);
      toast(isEdit ? "Đã lưu tài khoản" : "Đã tạo tài khoản");
      closeModal();
      onSaved && onSaved();
    } catch (ex) { err.textContent = ex.message; err.hidden = false; } finally { save.disabled = false; }
  });
  openModal({
    title: isEdit ? "Sửa tài khoản" : "Thêm tài khoản",
    body: form,
    footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save],
  });
  setTimeout(() => form.elements.namedItem("name").focus(), 50);
}
