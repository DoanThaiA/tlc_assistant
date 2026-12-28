/* Nói và nghe tiếng Việt bằng tính năng có sẵn của trình duyệt. Trình duyệt không hỗ trợ thì nút tự ẩn. */
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;

export const canListen = !!Recognition;
export const canSpeak = "speechSynthesis" in window;

/** Nghe một câu; onText nhận chữ tạm thời lẫn cuối cùng. Trả về hàm dừng. */
export function listen(onText, onEnd) {
  const r = new Recognition();
  r.lang = "vi-VN";
  r.interimResults = true;
  r.onresult = (e) => onText([...e.results].map((x) => x[0].transcript).join(" "));
  r.onerror = (e) => onEnd(e.error === "not-allowed" ? "Trình duyệt chưa được phép dùng micro." : e.error === "no-speech" ? "" : "Không nghe được, thử lại.");
  r.onend = () => onEnd("");
  r.start();
  return () => r.stop();
}

const plain = (s) => s.replace(/\[([^\]]+)\]\([^)]+\)/g, "").replace(/[#*`|]/g, " ").replace(/^\s*-\s*/gm, "").replace(/-{3,}:?/g, " ");

/** Đọc thành tiếng; bấm lần nữa thì dừng. Trả về false nếu vừa dừng. */
export function speak(text, onEnd) {
  if (speechSynthesis.speaking) { speechSynthesis.cancel(); return false; }
  const u = new SpeechSynthesisUtterance(plain(text));
  u.lang = "vi-VN";
  const voice = speechSynthesis.getVoices().find((v) => v.lang.replace("_", "-").startsWith("vi"));
  if (voice) u.voice = voice;
  u.onend = u.onerror = () => onEnd && onEnd();
  speechSynthesis.speak(u);
  return true;
}
/** Máy có giọng tiếng Việt không (không có thì giọng khác đọc rất khó nghe). */
export const hasVietnameseVoice = () => canSpeak && speechSynthesis.getVoices().some((v) => v.lang.startsWith("vi"));
