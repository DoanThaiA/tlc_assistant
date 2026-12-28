/* Biểu đồ SVG tự vẽ: đường theo ngày, cột ngang so sánh, đường nhỏ trong thẻ số liệu. Luôn có chú giải khi từ hai chuỗi,
   xem số khi rê chuột / chạm, và bảng số thay thế. Màu đi theo tên (Miền Bắc luôn một màu), không theo thứ hạng. */
import { h } from "./core.js";
import { icon, svg } from "./icons.js";

const FIXED = { "Miền Bắc": 1, "Miền Trung": 2, "Miền Nam": 3, "Xưởng 1 - Đèn dân dụng": 1, "Xưởng 2 - Đèn công nghiệp": 2 };
const isPrevious = (name) => /kỳ trước|tháng trước|tuần trước|năm trước/i.test(name);

function colorOf(name, i) {
  if (isPrevious(name)) return "var(--c-prev)";
  return `var(--c${FIXED[name] || (i % 4) + 1})`;
}

const vi = (v, digits = 0) => v.toLocaleString("vi-VN", { minimumFractionDigits: 0, maximumFractionDigits: digits });
export function short(v, unit = "") {
  if (v == null) return "không có số";
  if (unit === "đồng" || unit === "đ") {
    if (Math.abs(v) >= 1e9) return `${vi(v / 1e9, 2)} tỷ`;
    if (Math.abs(v) >= 1e6) return `${vi(v / 1e6)} triệu`;
    return vi(v);
  }
  if (unit === "%") return `${vi(v, 2)}%`;
  return vi(v, Math.abs(v) < 10 ? 2 : 0) + (unit ? ` ${unit}` : "");
}
const tick = (v, unit) => (unit === "đồng" ? (Math.abs(v) >= 1e9 ? `${vi(v / 1e9, 1)} tỷ` : v ? `${vi(v / 1e6)} tr` : "0") : unit === "%" ? `${vi(v, 1)}%` : vi(v));
const isDay = (s) => /^\d{4}-\d{2}-\d{2}$/.test(s);
const dm = (s) => (isDay(s) ? `${s.slice(8)}/${s.slice(5, 7)}` : s);

function niceMax(v) {
  if (!v) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  return [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].map((m) => m * p).find((x) => x >= v);
}

/** Vẽ lại khi khung đổi bề rộng. */
function responsive(box, draw) {
  let width = 0;
  new ResizeObserver(([e]) => {
    const w = Math.round(e.contentRect.width);
    if (w && w !== width) { width = w; draw(w); }
  }).observe(box);
}

function lineBody(spec) {
  const { labels, series, unit = "" } = spec;
  const box = h("div", { class: "plot" });
  const tip = h("div", { class: "tip", hidden: true });
  const H = 220, top = 12, bottom = 26, left = 52;
  const seen = [0, spec.limit ? spec.limit.value : 0, ...series.flatMap((s) => s.values.filter((v) => v != null))];
  const step = niceMax(Math.max(Math.max(...seen), -Math.min(...seen)) / 4);
  const lo = Math.floor(Math.min(...seen) / step) * step;             // có số âm thì trục kéo xuống dưới 0
  const max = lo < 0 ? Math.ceil(Math.max(...seen) / step) * step : niceMax(Math.max(...seen));
  const lines = lo < 0 ? Math.round((max - lo) / step) : 4;
  responsive(box, (W) => {
    const direct = series.length > 1 && series.length <= 4 && W > 520 && series.every((s) => s.name.split(" - ")[0].length <= 12);
    const right = direct ? 86 : 12;
    const x = (i) => left + (labels.length < 2 ? 0 : (i * (W - left - right)) / (labels.length - 1));
    const y = (v) => top + (1 - (v - lo) / (max - lo)) * (H - top - bottom);
    const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img", "aria-label": spec.title || "Biểu đồ" });
    for (let g = 0; g <= lines; g += 1) {
      const v = lo + ((max - lo) * g) / lines;
      root.append(svg("line", { x1: left, x2: W - right, y1: y(v), y2: y(v), class: Math.abs(v) > step / 1e6 ? "grid" : "axis" }));
      const t = svg("text", { x: left - 8, y: y(v) + 4, class: "tick end" });
      t.textContent = tick(v, unit);
      root.append(t);
    }
    const every = Math.max(1, Math.ceil(labels.length / Math.max(2, Math.floor((W - left - right) / 64))));
    labels.forEach((l, i) => {
      if ((labels.length - 1 - i) % every) return;
      const t = svg("text", { x: x(i), y: H - 6, class: "tick " + (i === labels.length - 1 && right < 20 ? "end" : "mid") });
      t.textContent = dm(l);
      root.append(t);
    });
    const limitY = spec.limit ? y(spec.limit.value) : 0;
    if (spec.limit) root.append(svg("line", { x1: left, x2: W - right, y1: limitY, y2: limitY, class: "limit" }));
    const ends = [];
    series.forEach((s, si) => {
      const pts = s.values.map((v, i) => (v == null ? null : [x(i), y(v)])).filter(Boolean);
      if (!pts.length) return;
      const line = svg("polyline", { points: pts.map((p) => p.map((n) => n.toFixed(1)).join(",")).join(" "), class: "line" });
      line.style.stroke = colorOf(s.name, si);
      root.append(line);
      ends.push({ name: s.name, y: pts.at(-1)[1], x: pts.at(-1)[0] });
    });
    if (spec.limit) {            // chữ vẽ sau các đường để không bị gạch ngang
      const t = svg("text", { x: left + 6, y: limitY - 6, class: "limit-label" });
      t.textContent = `${spec.limit.name} ${short(spec.limit.value, unit)}`;
      root.append(t);
    }
    if (direct) {
      ends.sort((a, b) => a.y - b.y);
      ends.forEach((e, i) => { e.ly = i ? Math.max(e.y, ends[i - 1].ly + 15) : e.y; });
      const over = Math.max(0, (ends.at(-1)?.ly || 0) - (H - bottom));
      for (const e of ends) {
        const t = svg("text", { x: e.x + 8, y: e.ly - over + 4, class: "endlabel" });
        t.textContent = e.name.split(" - ")[0];
        root.append(t);
      }
    }
    const cross = svg("line", { y1: top, y2: H - bottom, class: "cross", visibility: "hidden" });
    const dots = series.map((s, si) => {
      const c = svg("circle", { r: 4.5, class: "dotmark", visibility: "hidden" });
      c.style.fill = colorOf(s.name, si);
      return c;
    });
    root.append(cross, ...dots);
    const hide = () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); dots.forEach((d) => d.setAttribute("visibility", "hidden")); };
    const show = (e) => {
      const r = root.getBoundingClientRect();
      const i = Math.max(0, Math.min(labels.length - 1, Math.round(((e.clientX - r.left - left) / Math.max(1, W - left - right)) * (labels.length - 1))));
      cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
      series.forEach((s, si) => {
        const v = s.values[i];
        dots[si].setAttribute("visibility", v == null ? "hidden" : "visible");
        if (v != null) { dots[si].setAttribute("cx", x(i)); dots[si].setAttribute("cy", y(v)); }
      });
      tip.replaceChildren(h("div", { class: "tip-head" }, dm(labels[i])),
        ...series.map((s, si) => h("div", { class: "tip-row" }, swatch(s.name, si), h("span", {}, s.name), h("b", {}, short(s.values[i], unit)))));
      tip.hidden = false;
      const w = tip.offsetWidth;
      tip.style.left = `${Math.max(0, Math.min(W - w, x(i) + (x(i) + w + 14 > W ? -w - 12 : 12)))}px`;
      tip.style.top = "8px";
    };
    root.addEventListener("pointermove", show);
    root.addEventListener("pointerdown", show);
    root.addEventListener("pointerleave", hide);
    box.replaceChildren(root, tip);
  });
  return box;
}

function swatch(name, i) {
  const s = h("span", { class: "swatch" });
  s.style.background = colorOf(name, i);
  return s;
}

function barBody(spec) {
  const { labels, series, unit = "" } = spec;
  const max = Math.max(1e-9, ...series.flatMap((s) => s.values.filter((v) => v != null)));
  return h("div", { class: "hbars" + (series.length > 1 ? " multi" : "") }, labels.map((l, i) => h("div", { class: "hbar" },
    h("div", { class: "hbar-label", title: l }, dm(l)),
    h("div", { class: "hbar-rows" }, series.map((s, si) => {
      const v = s.values[i];
      const fill = h("span", { class: "hbar-fill" });
      fill.style.width = `${Math.max(0, ((v || 0) / max) * 100)}%`;
      fill.style.background = colorOf(s.name, si);
      return h("div", { class: "hbar-row", title: `${l}, ${s.name}: ${short(v, unit)}` },
        h("span", { class: "hbar-track" }, fill), h("span", { class: "hbar-value" + (isPrevious(s.name) ? " prev" : "") }, short(v, unit)));
    })))));
}

function tableBody(spec) {
  const { labels, series, unit = "" } = spec;
  return h("div", { class: "table-wrap chart-table" }, h("table", {},
    h("thead", {}, h("tr", {}, h("th", {}, isDay(labels[0]) ? "Ngày" : ""), series.map((s) => h("th", { class: "num" }, s.name)))),
    h("tbody", {}, labels.map((l, i) => h("tr", {}, h("td", {}, dm(l)), series.map((s) => h("td", { class: "num" }, short(s.values[i], unit))))))));
}

/** spec: {kind: "line" | "bar", title, unit, labels, series: [{name, values}], note} */
export function chart(spec) {
  const plot = spec.kind === "line" ? lineBody(spec) : barBody(spec);
  const holder = h("div", {}, plot);
  let asTable = false;
  const toggle = h("button", { class: "btn ghost sm", type: "button", onclick: () => {
    asTable = !asTable;
    holder.replaceChildren(asTable ? tableBody(spec) : plot);
    toggle.textContent = asTable ? "Xem biểu đồ" : "Xem bảng số";
  } }, "Xem bảng số");
  return h("figure", { class: "chart" },
    h("figcaption", {}, h("span", { class: "chart-title" }, spec.title), toggle),
    spec.series.length > 1 ? h("div", { class: "chart-legend" }, spec.series.map((s, i) => h("span", {}, swatch(s.name, i), s.name))) : null,
    holder);
}

/** Đường nhỏ trong thẻ số liệu; ngày nghỉ (null) được bỏ qua. */
export function sparkline(values) {
  const pts = values.map((v, i) => [i, v]).filter((p) => p[1] != null);
  const W = 120, H = 34, n = Math.max(1, values.length - 1);
  const lo = Math.min(...pts.map((p) => p[1])), hi = Math.max(...pts.map((p) => p[1]));
  const xy = pts.map(([i, v]) => [(i / n) * (W - 6) + 3, H - 4 - ((v - lo) / (hi - lo || 1)) * (H - 8)]);
  const path = xy.map((p) => p.map((c) => c.toFixed(1)).join(",")).join(" ");
  if (!xy.length) return svg("svg", { class: "spark", viewBox: `0 0 ${W} ${H}` });
  return svg("svg", { class: "spark", viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "xMinYMid meet", "aria-hidden": "true" },
    svg("polyline", { points: `${xy[0][0].toFixed(1)},${H} ${path} ${xy.at(-1)[0].toFixed(1)},${H}`, class: "spark-area" }),
    svg("polyline", { points: path, class: "spark-line" }),
    svg("circle", { cx: xy.at(-1)[0], cy: xy.at(-1)[1], r: 3, class: "spark-dot" }));
}

/** Tăng / giảm so với kỳ trước: mũi tên + chữ + màu theo hướng tốt / xấu. */
export function change(pct, better) {
  if (pct == null) return h("span", { class: "delta" }, "chưa so được");
  const flat = Math.abs(pct) < 1;
  const good = (pct > 0) === (better === "up");
  return h("span", { class: "delta " + (flat ? "" : good ? "good" : "bad") }, flat ? null : icon(pct > 0 ? "up" : "down"),
    flat ? "gần như không đổi" : `${pct > 0 ? "tăng" : "giảm"} ${vi(Math.abs(pct), 1)}%`);
}
