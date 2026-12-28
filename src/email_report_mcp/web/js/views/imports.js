/* Nhật ký nhập email. */
import { $, api, fmtDateTime, h } from "../core.js";

export async function viewImports(root) {
  const data = await api("GET", "/api/imports?limit=200");
  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Nhật ký nhập dữ liệu"), h("span", { class: "muted" }, `${data.total} lần nhập`)),
    h("p", { class: "muted" }, "Mỗi lần Apps Script đẩy một lô email vào hệ thống."),
    h("div", { class: "panel table-wrap" },
      data.items.length
        ? h("table", {},
          h("thead", {}, h("tr", {}, h("th", {}, "Thời điểm"), h("th", {}, "Nguồn"), h("th", {}, "Nhận"),
            h("th", {}, "Mới"), h("th", {}, "Trùng"), h("th", {}, "Lỗi"))),
          h("tbody", {}, data.items.map((x) => h("tr", {},
            h("td", { class: "nowrap" }, fmtDateTime(x.at)),
            h("td", {}, x.source ? h("span", { class: "badge" }, x.source) : "—"),
            h("td", {}, x.received),
            h("td", {}, x.inserted ? h("span", { class: "badge ok" }, `+${x.inserted}`) : "0"),
            h("td", { class: "muted" }, x.duplicate),
            h("td", {}, x.failed ? h("span", { class: "badge danger" }, x.failed) : "0")))))
        : h("div", { class: "empty" }, "Chưa có lần nhập nào.")));
}
