/* Hướng dẫn sử dụng. */
import {
  $, api, askClose, closeModal, confirmBox, debounce, fail, h, isAdmin, modal, openModal, route, state,
  toast,
} from "../core.js";

export async function viewGuide(root) {
  const editing = isAdmin() && !!state.guideEdit;
  const data = await api("GET", editing ? "/api/guide/edit" : "/api/guide");

  // Đánh số chương / mục theo những gì vai trò này thấy
  const num = {};
  data.chapters.forEach((ch, i) => {
    num[ch.id] = String(i + 1);
    (ch.sections || []).forEach((s, j) => { num[s.id] = `${i + 1}.${j + 1}`; });
  });
  const goTo = (id) => (e) => {
    e.preventDefault();
    document.getElementById("g-" + id).scrollIntoView({ behavior: "smooth", block: "start" });
  };
  /** **đậm**, [[mục]], [chữ](#/trang) -> phần tử DOM */
  const inline = (text) => text.split(/(\*\*[^*]+\*\*|\[\[[\w-]+\]\]|\[[^\]]+\]\((?:#\/\w+|https?:\/\/[^\s()]+)\))/).map((t) => {
    let m;
    if ((m = t.match(/^\*\*(.+)\*\*$/))) return h("strong", {}, m[1]);
    if ((m = t.match(/^\[\[([\w-]+)\]\]$/))) return num[m[1]] ? h("a", { href: "#/guide", onclick: goTo(m[1]) }, `mục ${num[m[1]]}`) : "(mục đã ẩn)";
    if ((m = t.match(/^\[([^\]]+)\]\((#\/\w+)\)$/))) return h("a", { href: m[2] }, m[1]);
    if ((m = t.match(/^\[([^\]]+)\]\((https?:.+)\)$/))) return h("a", { href: m[2], target: "_blank", rel: "noopener noreferrer" }, m[1]);
    return t;
  });

  const infoBox = h("div", {});
  function renderInfo(info) {
    infoBox.replaceChildren(
      h("div", { class: "table-wrap" }, h("table", {}, h("tbody", {},
        h("tr", {}, h("td", {}, "Địa chỉ trang"), h("td", {}, location.origin)),
        h("tr", {}, h("td", {}, "Tài khoản của bạn"), h("td", {}, state.me.username || state.me.name)),
        info.map((x) => h("tr", {}, h("td", {}, x.label), h("td", {}, x.value || h("span", { class: "muted" }, "(chưa điền)"))))))),
      isAdmin() ? h("button", { class: "btn sm", type: "button", onclick: () => editInfo(info) }, "Sửa thông tin") : "");
  }
  function editInfo(info) {
    const form = h("form", { class: "form-grid", id: "info-form" },
      info.map((x) => h("label", { class: "full" }, x.label, h("input", { name: x.key, maxLength: 200, value: x.value }))),
      h("p", { class: "muted small full" }, "Mọi tài khoản đăng nhập đều xem được. Không ghi mật khẩu ở đây."));
    const save = h("button", { class: "btn primary", type: "submit", form: "info-form" }, "Lưu");
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      save.disabled = true;
      try {
        const r = await api("PUT", "/api/guide/info", Object.fromEntries(new FormData(form)));
        renderInfo(r.info);
        closeModal();
        toast("Đã lưu thông tin");
      } catch (ex) { fail(ex); } finally { save.disabled = false; }
    });
    openModal({ title: "Thông tin truy cập", body: form,
      footer: [h("button", { class: "btn", type: "button", onclick: closeModal }, "Huỷ"), save] });
  }

  /* ----- Chỉnh sửa (admin): mỗi thao tác lưu ngay toàn bộ hướng dẫn ----- */
  const plain = (x) => ({ id: x.id, title: x.title, role: x.role, text: x.text, ...(x.sections ? { sections: x.sections.map(plain) } : {}) });
  async function saveGuide(msg) {
    await api("PUT", "/api/guide", { version: data.version, chapters: data.chapters.map(plain) });
    toast(msg);
    await reloadGuide();
  }
  async function reloadGuide() {
    const y = window.scrollY;
    await viewGuide(root);
    window.scrollTo(0, y);
  }
  /** Sửa danh sách rồi lưu; lỗi thì trả danh sách về như cũ. */
  async function change(list, fn, msg) {
    const before = [...list];
    fn();
    try { await saveGuide(msg); } catch (e) { list.splice(0, list.length, ...before); throw e; }
  }
  async function restore() {
    if (!(await confirmBox("Khôi phục mặc định", "Bỏ mọi chỉnh sửa và quay về nội dung hướng dẫn gốc? Không thể hoàn tác.", "Khôi phục"))) return;
    try { await api("DELETE", "/api/guide"); toast("Đã khôi phục nội dung mặc định"); await reloadGuide(); } catch (e) { fail(e); }
  }
  function tools(x, list) {
    const i = list.indexOf(x);
    const btn = (label, title, onclick, attrs = {}) => h("button", { class: "btn sm", type: "button", title, "aria-label": title, onclick, ...attrs }, label);
    const move = (d) => () => change(list, () => { list.splice(i, 1); list.splice(i + d, 0, x); }, "Đã chuyển vị trí").catch(fail);
    return h("div", { class: "guide-tools" },
      btn("Sửa", `Sửa ${x.title}`, () => edit(x, list)),
      btn("↑", "Chuyển lên", move(-1), { disabled: i === 0 }),
      btn("↓", "Chuyển xuống", move(1), { disabled: i === list.length - 1 }),
      btn("Xoá", `Xoá ${x.title}`, async () => {
        const n = (x.sections || []).length;
        if (!(await confirmBox("Xoá khỏi hướng dẫn", `Xoá “${x.title}”${n ? ` cùng ${n} mục bên trong` : ""}? Không thể hoàn tác.`))) return;
        change(list, () => list.splice(i, 1), "Đã xoá").catch(fail);
      }, { class: "btn danger sm", disabled: list === data.chapters && list.length === 1 }),
      x.role === "admin" ? h("span", { class: "badge warn" }, "Chỉ admin thấy") : null);
  }

  function edit(x, list) {
    const isChapter = list === data.chapters;
    const title = h("input", { required: true, maxLength: 150, value: x ? x.title : "" });
    const role = h("select", {}, h("option", { value: "" }, "Mọi người"), h("option", { value: "admin" }, "Chỉ admin"));
    role.value = (x && x.role) || "";
    const ta = h("textarea", { value: x ? x.text : "", maxLength: 50000, "aria-label": "Nội dung", onpaste: (e) => {
      const img = [...e.clipboardData.files].find((f) => f.type.startsWith("image/"));
      if (img) { e.preventDefault(); upload(img); }
    } });
    const box = h("div", { class: "ed-preview guide-ch" });
    const err = h("p", { class: "error", role: "alert", hidden: true });
    const now = () => JSON.stringify([title.value, role.value, ta.value]);
    const initial = now();

    let seq = 0;
    async function render() {
      const n = ++seq;
      try {
        const r = await api("POST", "/api/guide/preview", { text: ta.value });
        if (n !== seq) return;
        fig = 0;
        box.replaceChildren(...r.blocks.map((b) => {
          if (b.kind === "info") return h("p", { class: "muted" }, "[Bảng Thông tin truy cập]");
          const el = block(b);
          // Trong ô xem trước: không mở liên kết / phóng ảnh (sẽ đóng mất hộp đang sửa)
          el.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); }, true);
          return el;
        }));
        if (!r.blocks.length) box.append(h("p", { class: "muted" }, "Bản xem trước hiện ở đây."));
      } catch (e) { fail(e); }
    }
    const later = debounce(render, 300);
    ta.addEventListener("input", later);

    /** Chèn qua execCommand để giữ được Ctrl+Z. */
    function insert(text, selectFrom, selectLen) {
      ta.focus();
      const at = ta.selectionStart;
      if (!document.execCommand("insertText", false, text)) { ta.setRangeText(text, at, ta.selectionEnd, "end"); later(); }
      if (selectLen) ta.setSelectionRange(at + selectFrom, at + selectFrom + selectLen);
    }
    const sel = () => ta.value.slice(ta.selectionStart, ta.selectionEnd);
    function wrap(a, b, sample) { const t = sel() || sample; insert(a + t + b, a.length, t.length); }
    /** Thêm khối mới trên dòng riêng. */
    function addBlock(text) {
      const before = ta.value.slice(0, ta.selectionStart);
      const gap = !before || before.endsWith("\n\n") ? "" : before.endsWith("\n") ? "\n" : "\n\n";
      insert(gap + text + "\n");
    }
    /** Thêm ký hiệu vào đầu các dòng đang chọn. */
    function prefix(mark) {
      const s = ta.value.lastIndexOf("\n", ta.selectionStart - 1) + 1;
      let e = ta.value.indexOf("\n", Math.max(ta.selectionEnd - (ta.selectionEnd > ta.selectionStart ? 1 : 0), s));
      if (e < 0) e = ta.value.length;
      const out = ta.value.slice(s, e).split("\n").map((l, i) => mark(i) + l.replace(/^(\d+[.)]|[-•*]|##)\s+/, "")).join("\n");
      ta.setSelectionRange(s, e);
      insert(out);
    }
    async function upload(file) {
      if (file.size > 10 * 1024 * 1024) return toast("Ảnh tối đa 10 MB", true);
      try {
        const bytes = new Uint8Array(await file.arrayBuffer());
        let bin = "";
        for (let i = 0; i < bytes.length; i += 32768) bin += String.fromCharCode(...bytes.subarray(i, i + 32768));
        const r = await api("POST", "/api/guide/images", { data: btoa(bin) });
        if (box.isConnected) addBlock(`![Chú thích ảnh](${r.name})`);
      } catch (e) { fail(e); }
    }
    const file = h("input", { type: "file", accept: "image/png,image/jpeg,image/webp", hidden: true, onchange: () => {
      if (file.files[0]) upload(file.files[0]);
      file.value = "";
    } });
    const b = (label, hint, onclick) => h("button", { class: "btn sm", type: "button", title: hint, onclick }, label);
    const pick = (label, options, onpick) => {
      const s = h("select", { "aria-label": label, onchange: () => { onpick(s.value); s.value = ""; } },
        h("option", { value: "" }, label), options.map(([v, t]) => h("option", { value: v }, t)));
      return s;
    };
    const refs = data.chapters.flatMap((ch) => [ch, ...(ch.sections || [])]);
    const bar = h("div", { class: "ed-bar" },
      b("Đậm", "In đậm chữ đang chọn", () => wrap("**", "**", "chữ đậm")),
      b("Tiêu đề", "Tiêu đề nhỏ", () => prefix(() => "## ")),
      b("1. 2. 3.", "Danh sách có số", () => prefix((i) => `${i + 1}. `)),
      b("• Chấm", "Danh sách chấm", () => prefix(() => "- ")),
      b("Bảng", "Chèn bảng", () => addBlock("| Cột 1 | Cột 2 |\n| Nội dung | Nội dung |")),
      pick("Ghi chú…", [["xanh", "Xanh: thông tin"], ["vàng", "Vàng: lưu ý"], ["đỏ", "Đỏ: cẩn thận"]], (v) => addBlock(`!${v} Lưu ý: nội dung`)),
      b("Ảnh", "Tải ảnh lên (hoặc dán ảnh vào ô soạn)", () => file.click()),
      b("Liên kết", "Liên kết trang web", () => wrap("[", "](https://)", "chữ hiển thị")),
      pick("Tới mục…", refs.map((r) => [r.id, `${num[r.id]}. ${r.title}`]), (v) => insert(`[[${v}]]`)),
      file);

    const save = h("button", { class: "btn primary", type: "submit", form: "guide-form" }, "Lưu");
    const form = h("form", { id: "guide-form" },
      h("div", { class: "ed-top" }, h("label", {}, "Tên *", title), h("label", {}, "Ai được xem", role)),
      h("div", { class: "ed" }, h("div", {}, bar, ta), h("div", {}, box)),
      err);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      err.hidden = true;
      save.disabled = true;
      const part = { ...(x || {}), title: title.value, role: role.value || null, text: ta.value };
      if (isChapter && !x) part.sections = [];
      try {
        await change(list, () => { if (x) list.splice(list.indexOf(x), 1, part); else list.push(part); }, "Đã lưu hướng dẫn");
        closeModal();
      } catch (ex) {
        err.textContent = ex.message;
        err.hidden = false;
      } finally { save.disabled = false; }
    });
    openModal({
      title: x ? `Sửa: ${x.title}` : isChapter ? "Thêm chương" : "Thêm mục",
      wide: true, body: form,
      footer: [h("button", { class: "btn", type: "button", onclick: askClose }, "Huỷ"), save],
    });
    modal.style.width = "min(1200px, calc(100vw - 24px))";
    state.unsaved = () => now() !== initial;
    render();
    setTimeout(() => { ta.setSelectionRange(0, 0); ta.scrollTop = 0; (x ? ta : title).focus(); }, 50);
  }

  let fig = 0;
  const block = (b) => {
    if (b.kind === "p") return h("p", {}, inline(b.text));
    if (b.kind === "h") return h("h4", {}, b.text);
    if (b.kind === "ol" || b.kind === "ul") return h(b.kind, {}, b.items.map((t) => h("li", {}, inline(t))));
    if (b.kind === "note") return h("div", { class: "guide-note " + b.tone }, b.title ? h("strong", {}, b.title + ": ") : null, inline(b.text));
    if (b.kind === "table") {
      return h("div", { class: "table-wrap" }, h("table", {},
        h("thead", {}, h("tr", {}, b.head.map((t) => h("th", {}, t)))),
        h("tbody", {}, b.rows.map((r) => h("tr", {}, r.map((t) => h("td", {}, inline(t))))))));
    }
    if (b.kind === "img") {
      const src = `/api/guide/images/${b.name}`;
      const caption = `Hình ${++fig}${b.caption ? ". " + b.caption : ""}`;
      return h("figure", {},
        h("img", { width: b.width, height: b.height, src, alt: b.caption, loading: "lazy", title: "Bấm để phóng to",
          onclick: () => openModal({ title: caption, wide: true, body: h("img", { class: "guide-zoom", src, alt: b.caption }) }) }),
        h("figcaption", {}, caption));
    }
    if (b.kind === "info") { renderInfo(data.info); return infoBox; }
    return null;
  };

  const tocLinks = {};
  const toc = h("nav", { class: "panel guide-toc", "aria-label": "Mục lục" }, data.chapters.flatMap((ch) => [
    tocLinks[ch.id] = h("a", { class: "ch", href: "#/guide", onclick: goTo(ch.id) }, `${num[ch.id]}. ${ch.title}`),
    ...(ch.sections || []).map((s) => (tocLinks[s.id] = h("a", { class: "sec", href: "#/guide", onclick: goTo(s.id) }, `${num[s.id]}. ${s.title}`))),
  ]));
  const heads = [];
  const head = (tag, x) => { const el = h(tag, { id: "g-" + x.id }, `${num[x.id]}. ${x.title}`); heads.push([x.id, el]); return el; };
  const body = h("div", { class: "guide-body" }, data.chapters.map((ch) => h("article", { class: "panel guide-ch" },
    head("h2", ch), editing ? tools(ch, data.chapters) : null, ch.blocks.map(block),
    (ch.sections || []).map((s) => h("section", {}, head("h3", s), editing ? tools(s, ch.sections) : null, s.blocks.map(block))),
    editing ? h("button", { class: "btn guide-add", type: "button", onclick: () => edit(null, ch.sections) }, "+ Thêm mục vào chương này") : null)),
  editing ? h("button", { class: "btn guide-add", type: "button", onclick: () => edit(null, data.chapters) }, "+ Thêm chương") : null);

  root.replaceChildren(
    h("div", { class: "page-head" },
      h("div", {}, h("h1", {}, "Hướng dẫn sử dụng"),
        h("p", { class: "page-sub" }, "Cách cấu hình và sử dụng trợ lý hằng ngày")),
      h("div", { class: "actions" },
        editing && data.customized ? h("button", { class: "btn danger", type: "button", onclick: restore }, "Khôi phục mặc định") : null,
        isAdmin() ? h("button", { class: "btn" + (editing ? " primary" : ""), type: "button", onclick: () => { state.guideEdit = !editing; route(); } },
          editing ? "Xong" : "Chỉnh sửa") : null,
        editing ? null : h("button", { class: "btn", type: "button", onclick: () => {
        for (const im of body.querySelectorAll("img")) im.loading = "eager";
        Promise.all([...body.querySelectorAll("img")].map((im) => im.decode().catch(() => {}))).then(() => window.print());
      } }, "In / lưu PDF"))),
    h("div", { class: "guide" }, toc, body));

  // Tô đậm mục đang đọc trong mục lục
  const mark = () => {
    if (!root.contains(body)) { window.removeEventListener("scroll", mark); return; }
    if (!heads.length) return;
    let cur = heads[0][0];
    for (const [id, el] of heads) if (el.getBoundingClientRect().top < 120) cur = id;
    for (const [id, a] of Object.entries(tocLinks)) a.classList.toggle("on", id === cur);
  };
  window.addEventListener("scroll", mark, { passive: true });
  mark();
}
