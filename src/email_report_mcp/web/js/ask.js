/* Chuyển một câu hỏi sang trang Trợ lý AI từ bất cứ đâu (Bàn điều hành, kịch bản demo...). */
import { route, state } from "./core.js";

export function askAssistant(text) {
  state.ask = text;
  if (location.hash === "#/chat") route(); else location.hash = "#/chat";
}
