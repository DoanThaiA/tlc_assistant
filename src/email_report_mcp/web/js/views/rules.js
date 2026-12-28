/* Quy tắc lọc email. */
import { $, api, fail, h, state, toast } from "../core.js";

export async function viewRules(root) {
  const data = await api("GET", "/api/rules");
  const rulesTa = h("textarea", { rows: 18, class: "mono", value: data.filter_rules });
  const catsTa = h("textarea", { rows: 12, class: "mono",
    value: data.categories.map((c) => `${c.code} | ${c.name}`).join("\n") });
  const save = h("button", { class: "btn primary", type: "button", onclick: async () => {
    const categories = catsTa.value.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
      const [code, ...rest] = l.split("|");
      return { code: code.trim(), name: rest.join("|").trim() || code.trim() };
    });
    save.disabled = true;
    try {
      const r = await api("PUT", "/api/rules", { filter_rules: rulesTa.value, categories });
      state.cats = r.categories;
      catsTa.value = r.categories.map((c) => `${c.code} | ${c.name}`).join("\n");
      toast("Đã lưu quy tắc lọc");
    } catch (e) { fail(e); } finally { save.disabled = false; }
  } }, "Lưu quy tắc");

  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Quy tắc lọc"),
      h("div", { class: "actions" },
        h("button", { class: "btn", type: "button", onclick: () => { rulesTa.value = data.default_rules; } }, "Dùng quy tắc mặc định"),
        save)),
    h("p", { class: "muted" }, "Trợ lý đọc quy tắc này mỗi lần lọc email chờ duyệt.",),
    h("div", { class: "grid two-col" },
      h("div", { class: "panel panel-pad" }, h("h2", {}, "Tiêu chí giữ / loại"), rulesTa),
      h("div", { class: "panel panel-pad" }, h("h2", {}, "Nhóm phân loại"),
        h("p", { class: "muted small" }, "Mỗi dòng: mã | mô tả. Mã viết không dấu, ví dụ: khach_hang | Khách hàng, đối tác. ",
          "Nhóm “bao_cao_ngay” dùng để kiểm tra ai đã nộp báo cáo."),
        catsTa)));
}
