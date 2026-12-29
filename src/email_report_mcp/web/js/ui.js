/* Ô nhập và khối dùng chung của các trang điều hành: chọn người, nhập tiền bằng chữ, nhóm nút, mục trong hộp thoại. */
import { api, closeModal, confirmBox, download, fail, h, toast } from "./core.js";
import { short } from "./charts.js";
import { icon } from "./icons.js";

export const vnd = (v) => (v == null ? "" : short(v, "đồng"));

/** Nhóm nút chọn một. options: [[giá trị, nhãn, số đếm?]] */
export function segments(options, value, onPick, label) {
  const box = h("div", { class: "seg-group", role: "group", "aria-label": label || null });
  const draw = (now) => box.replaceChildren(...options.map(([v, text, n]) => h("button", {
    type: "button", class: "btn sm" + (v === now ? " primary" : ""), "aria-pressed": v === now ? "true" : "false",
    onclick: () => { draw(v); onPick(v); } }, text, n != null ? h("span", { class: "seg-n" }, n) : null)));
  draw(value);
  return box;
}

export function section(title, ...children) {
  const inner = children.flat().filter(Boolean);
  return inner.length ? h("section", { class: "block" }, h("h2", {}, title), inner) : null;
}

/** "1,27 tỷ", "640 triệu", "640tr", "1270000000" -> đồng. Rỗng -> null, không hiểu -> NaN. */
export function parseMoney(text) {
  const s = String(text ?? "").trim().toLowerCase().replace(/đồng|vnđ|vnd|đ$/g, "").trim();
  if (!s) return null;
  const m = s.match(/^([\d.,\s]+)(tỷ|tỉ|ty|ti|triệu|trieu|tr|nghìn|ngàn|k)?$/);
  if (!m) return NaN;
  const raw = m[1].replace(/\s/g, "");
  if (!m[2]) return Number(raw.replace(/[.,]/g, ""));
  const unit = /^t[ỷỉyi]$/.test(m[2]) ? 1e9 : /^tr/.test(m[2]) ? 1e6 : 1e3;
  return Math.round(Number(raw.replace(/\.(?=\d{3}(\D|$))/g, "").replace(",", ".")) * unit);
}
/** Ô nhập tiền: gõ như nói, bên dưới hiện lại số đã hiểu. input.amount() trả số đồng. */
export function moneyInput(name, value, attrs = {}) {
  const hint = h("span", { class: "muted small" });
  const input = h("input", { name, value: value != null ? (value >= 1e6 ? vnd(value) : String(value)) : "", placeholder: "vd: 640 triệu, 1,27 tỷ", autocomplete: "off", ...attrs });
  const box = h("span", { class: "money" }, input, hint);
  const show = () => {
    const v = parseMoney(input.value);
    input.setCustomValidity(Number.isNaN(v) ? "Chưa hiểu số tiền. Ví dụ: 640 triệu hoặc 1,27 tỷ" : "");
    hint.textContent = v == null ? "" : Number.isNaN(v) ? "Chưa hiểu, thử: 640 triệu" : `${v.toLocaleString("vi-VN")} đồng`;
    hint.classList.toggle("danger-text", Number.isNaN(v));
  };
  input.addEventListener("input", show);
  show();
  box.amount = () => { const v = parseMoney(input.value); if (Number.isNaN(v)) throw new Error("Số tiền chưa đúng. Ví dụ: 640 triệu hoặc 1,27 tỷ"); return v; };
  return box;
}

let people = null;
export async function employeeNames() {
  if (!people) people = (await api("GET", "/api/employees?include_inactive=0")).map((e) => e.name);
  return people;
}
/** Chọn nhiều người: gõ vài chữ để lọc nhân viên, Enter để thêm cả người ngoài công ty. box.values() trả danh sách tên. */
export function peoplePicker(names, id) {
  const chosen = [...(names || [])];
  const plain = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/gi, "d").toLowerCase();
  const input = h("input", { id, autocomplete: "off", placeholder: "Gõ tên rồi Enter" });
  const chips = h("div", { class: "chips" });
  const menu = h("div", { class: "pick-menu", hidden: true });
  const box = h("div", { class: "picker" }, chips, input, menu);
  let all = [];
  employeeNames().then((x) => { all = x; }).catch(fail);
  const add = (n) => { if (n && !chosen.includes(n)) chosen.push(n); input.value = ""; draw(); input.focus(); };
  const found = () => all.filter((n) => !chosen.includes(n) && plain(n).includes(plain(input.value.trim()))).slice(0, 7);
  function draw() {
    chips.replaceChildren(...chosen.map((n) => h("span", { class: "chip" }, n,
      h("button", { type: "button", "aria-label": `Bỏ ${n}`, onclick: () => { chosen.splice(chosen.indexOf(n), 1); draw(); } }, icon("close")))));
    const list = document.activeElement === input ? found() : [];
    menu.hidden = !list.length;
    menu.replaceChildren(...list.map((n) => h("button", { type: "button", onmousedown: (e) => { e.preventDefault(); add(n); } }, n)));
  }
  input.addEventListener("input", draw);
  input.addEventListener("focus", draw);
  input.addEventListener("blur", () => { menu.hidden = true; });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || (e.key === "," && input.value.trim())) { e.preventDefault(); add((input.value.trim() && found()[0]) || input.value.trim()); }
    if (e.key === "Backspace" && !input.value && chosen.length) { chosen.pop(); draw(); }
  });
  draw();
  box.values = () => [...chosen, ...(input.value.trim() ? [input.value.trim()] : [])];
  return box;
}

/** Ô chọn khách hàng. */
export async function customerSelect(value, name = "customer_id") {
  const rows = (await api("GET", "/api/customers")).customers.sort((a, b) => a.name.localeCompare(b.name, "vi"));
  return h("select", { name }, h("option", { value: "" }, "(không gắn khách)"),
    rows.map((c) => h("option", { value: c.id, selected: c.id === value }, c.name)));
}

/** Lý do một khách cần để ý, viết thành câu. */
export function reasonText(c) {
  const s = c.reasons.join("; ");
  return s ? `${s.charAt(0).toUpperCase()}${s.slice(1)}.` : "";
}

/** Ngày dạng 30/12 trong bảng, bấm vào mở lịch để đổi. Không phụ thuộc kiểu ngày của trình duyệt. */
export function dateButton(value, label, onPick) {
  const input = h("input", { type: "date", value, "aria-label": label, onclick: () => { try { input.showPicker(); } catch { /* trình duyệt cũ: gõ thẳng */ } },
    onchange: () => { if (input.value) onPick(input.value); } });
  return h("label", { class: "date-pick", title: "Đổi ngày" }, h("span", {}, `${value.slice(8)}/${value.slice(5, 7)}`), input);
}

/** Hai nút tải Word và PDF. get(định dạng) trả [đường dẫn, nội dung gửi kèm?]. */
export function exportButtons(get, cls = "btn sm") {
  return [["docx", "Word"], ["pdf", "PDF"]].map(([format, label]) => {
    const b = h("button", { class: cls, type: "button", title: `Tải bản ${label}`, onclick: async () => {
      b.disabled = true;
      try { await download(...get(format)); } catch (e) { fail(e); } finally { b.disabled = false; }
    } }, icon("download"), label);
    return b;
  });
}

/** Nút xoá có hỏi lại, xoá xong thì đóng hộp thoại và vẽ lại trang. */
export function deleteButton(path, title, message, done) {
  return h("button", { class: "btn danger left", type: "button", onclick: async () => {
    if (!(await confirmBox(title, message))) return;
    try { await api("DELETE", path); toast("Đã xoá"); closeModal(); if (done) done(); } catch (e) { fail(e); }
  } }, "Xoá");
}

/** Gắn việc lưu vào form: khoá nút khi đang gửi, báo lỗi bằng thông báo. */
export function onSubmit(form, button, send) {
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    button.disabled = true;
    try { await send(form.elements); } catch (ex) { fail(ex); } finally { button.disabled = false; }
  });
}
