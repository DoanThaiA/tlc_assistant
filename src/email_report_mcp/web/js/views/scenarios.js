/* Kịch bản demo: các màn trình bày theo thứ tự, mỗi bước bấm một lần là chạy. Kèm nạp lại dữ liệu mẫu. */
import { askAssistant } from "../ask.js";
import { api, confirmBox, fail, h, state, toast } from "../core.js";
import { icon } from "../icons.js";

const STEP_ICON = { ask: "spark", zalo: "phone", page: "right", schedule: "clock" };
const done = new Set(); // bước đã chạy trong phiên này

export async function runStep(step) {
  if (step.kind === "ask") return askAssistant(step.text);
  if (step.kind === "page") { location.hash = "#/" + step.page; return undefined; }
  if (step.kind === "schedule") {
    const plan = (await api("GET", "/api/schedules")).schedules.find((s) => s.preset === step.preset);
    if (!plan) throw new Error("Không thấy lịch này. Nạp lại dữ liệu mẫu rồi thử lại.");
    await api("POST", `/api/schedules/${plan.id}/run`, {});
    toast("Đang soạn báo cáo, vài giây nữa tin sẽ hiện trong Zalo mô phỏng.");
  }
  state.zalosim = { conversation: step.conversation, sender: step.sender, text: step.text };
  location.hash = "#/zalosim";
  return undefined;
}

export async function viewScenarios(root) {
  const data = await api("GET", "/api/demo/scenarios");
  const reset = h("button", { class: "btn", type: "button", onclick: async () => {
    if (!(await confirmBox("Nạp lại dữ liệu mẫu", "Mọi việc, tin nhắn và hội thoại tạo trong lúc demo sẽ bị xoá, dữ liệu trở về ban đầu. Dữ liệu thật của công ty không liên quan.", "Nạp lại"))) return;
    reset.disabled = true;
    try {
      await api("POST", "/api/demo/reset", {});
      done.clear();
      toast("Đã nạp lại dữ liệu mẫu");
      root.replaceChildren();
      await viewScenarios(root);
    } catch (e) { fail(e); } finally { reset.disabled = false; }
  } }, icon("refresh"), "Nạp lại dữ liệu mẫu");
  root.append(
    h("div", { class: "page-head" },
      h("div", {}, h("h1", {}, "Kịch bản demo"),
        h("p", { class: "page-sub" }, `Bấm từng bước để trình bày với ${data.company}, một công ty mẫu. Mọi email, tin nhắn và con số ở đây đều là dữ liệu dựng.`)),
      h("div", { class: "actions" }, reset)),
    h("ol", { class: "scenarios" }, data.scenarios.map((s, i) => h("li", { class: "panel" },
      h("span", { class: "scene-no" }, i + 1),
      h("div", {}, h("h2", {}, s.title), h("p", {}, s.point)),
      h("div", { class: "scene-steps" }, s.steps.map((step, j) => {
        const key = `${i}.${j}`;
        return h("button", { type: "button", class: "btn" + (done.has(key) ? " ran" : ""), title: step.text || "", onclick: () => {
          done.add(key);
          runStep(step).catch(fail);
        } }, icon(done.has(key) ? "check" : STEP_ICON[step.kind]), step.label);
      }))))));
}
