/* Cách hoạt động: trang mở lúc trình bày để trả lời "hệ thống chạy thế nào". Chỉ có ở bản demo. */
import { askAssistant } from "../ask.js";
import { api, fail, h } from "../core.js";
import { icon } from "../icons.js";
import { segments } from "../ui.js";
import { runStep } from "./scenarios.js";

const CEO = "Nguyễn Minh Khang";

const STAGES = [
  { icon: "inbox", title: "Nguồn vào", page: "messages", see: "Xem tin Zalo", lines: ["Email công việc được chuyển vào", "Các nhóm Zalo đã chọn", "CRM và kế toán (bản demo: mô phỏng)"] },
  { icon: "filter", title: "Lọc và ghi lại", page: "pending", see: "Xem email chờ lọc", lines: ["Bỏ thư rác, tóm tắt thư cần giữ", "Tin giao việc thành việc có người làm, có hạn", "Lỗi khách báo thành ca Hotline", "So số trong báo cáo với CRM, kế toán"] },
  { icon: "book", title: "Kho dữ liệu", page: "overview", see: "Xem tình trạng dữ liệu", lines: ["Nằm trên máy chủ của công ty", "Mỗi dòng giữ đường dẫn về email, tin gốc"] },
  { icon: "spark", title: "Trợ lý tra cứu", page: "chat", see: "Mở Trợ lý AI", lines: ["Tự chọn chỗ cần tra, đối chiếu các nguồn", "Trả lời kèm nguồn bấm được"] },
  { icon: "check", title: "Anh/chị duyệt", page: "home", see: "Xem việc chờ quyết", key: true, lines: ["Việc có tác động ra ngoài hiện thành thẻ", "Sửa, duyệt hoặc bỏ qua"] },
  { icon: "send", title: "Làm và theo dõi", page: "tasks", see: "Xem bảng việc", lines: ["Gửi Zalo, tạo việc, đặt lịch", "Nhắc trước hạn, trễ thì báo CEO"] },
];

const STORIES = {
  ask: { label: "Hỏi một câu", say: "“Vì sao doanh số miền Trung giảm?”",
    steps: ["Trợ lý đọc câu hỏi, chọn chỗ cần tra: số liệu, email, tin Zalo.", "Từng bước tra hiện ngay trên màn hình.", "Ghép số liệu với lời người trong cuộc để tìm nguyên nhân.", "Trả lời: kết luận trước, biểu đồ và nguồn theo sau. Bấm nguồn là mở email gốc."],
    run: { kind: "ask", text: "Vì sao doanh số miền Trung giảm?" } },
  order: { label: "Ra một lệnh", say: "“Giao Long gửi bảng công nợ miền Trung trước 17h ngày mai, nhắc trong nhóm Kinh doanh”",
    steps: ["Trợ lý tìm đúng người tên Long, hiểu hạn là 17:00 ngày mai.", "Hiện thẻ chờ duyệt. Lúc này chưa có gì được tạo.", "Bấm duyệt: việc vào bảng, tới trước hạn 2 tiếng thì nhắc Long trong nhóm Kinh doanh.", "Quá hạn 30 phút chưa xong thì báo CEO."],
    run: { kind: "ask", text: "Giao Long gửi bảng công nợ miền Trung trước 17h ngày mai, nhắc trong nhóm Kinh doanh" } },
  group: { label: "Tin nhắn trong nhóm", say: "Dũng nhắn nhóm Kinh doanh giao việc cho Long và Mai",
    steps: ["Mọi người nhắn như thường ngày, không cần cú pháp riêng.", "Trợ lý nhận ra đây là giao việc, tách thành hai việc có người làm và hạn.", "Trong nhóm, trợ lý không chen vào trả lời.", "Long nhắn “em đã gửi rồi ạ” thì việc tự đóng."],
    run: { kind: "zalo", conversation: "Kinh Doanh Toàn Quốc", sender: "Trần Quốc Dũng", text: "Long gửi kế hoạch chăm sóc đại lý Đà Nẵng trước 17h ngày mai nhé, Mai chuẩn bị báo giá chuỗi Sao Mai trước thứ 5" } },
  report: { label: "Báo cáo tự động", say: "Điểm tin buổi sáng gửi cho CEO",
    steps: ["Tới giờ đã đặt, máy chủ tự chạy, không cần ai mở trang.", "Trợ lý gom việc gấp, việc chờ quyết và tin quan trọng trong email, Zalo.", "Tin vào hàng đợi rồi gửi vào chat riêng của CEO.", "CEO trả lời ngay dưới tin đó để hỏi tiếp."],
    run: { kind: "schedule", preset: "diem_tin_sang", conversation: CEO } },
};

const RULES = [
  { icon: "bolt", title: "Tự làm", lines: ["Đọc, tra cứu, tính toán, vẽ biểu đồ", "Lọc email mới, ghi việc và ca lỗi từ tin nhóm", "Nhắc người làm trước hạn, nhắc CEO trước giờ họp", "Gửi báo cáo theo lịch CEO đã đặt"] },
  { icon: "check", title: "Chờ duyệt", key: true, lines: ["Nhắn Zalo thay CEO", "Tạo, sửa, đóng việc theo lệnh trên trang", "Đặt lịch họp, lưu biên bản", "Ghi sổ, sửa khách hàng, sửa kế hoạch dòng tiền"],
    note: "CEO nhắn lệnh thẳng trên Zalo thì trợ lý làm luôn, vì tin nhắn đó chính là lời duyệt." },
  { icon: "lock", title: "Không làm được", lines: ["Chuyển tiền", "Gửi email: chỉ soạn nháp để anh/chị tự gửi", "Nhận lệnh từ người ngoài danh sách được ra lệnh", "Đưa số dư, hồ sơ khách, sổ CEO vào nhóm Zalo"] },
];

const link = (href, text) => h("a", { href, target: "_blank", rel: "noopener noreferrer" }, text);

const questions = (live) => [
  ["Trong bản demo này, cái gì thật, cái gì dựng?", [
    "Công ty, con người, email, tin nhắn và con số đều là dữ liệu dựng. Zalo ở đây là màn hình mô phỏng, không có tin nào gửi ra ngoài. CRM và phần mềm kế toán cũng là bản mô phỏng.",
    live ? "Phần hỏi đáp đang chạy bằng Claude thật." : "Phần hỏi đáp đang chạy chế độ mô phỏng: tra cứu thật trên dữ liệu mẫu, nhưng chỉ hiểu các kiểu câu quen thuộc. Nối Claude thì hỏi tự do được.",
    "Việc đồng bộ, đối chiếu số liệu, ghi nhận, nhắc hạn, thẻ duyệt, dự báo dòng tiền và phân quyền là chương trình thật."]],
  ["Dữ liệu công ty nằm ở đâu, có bị lộ không?", [
    "Dữ liệu nằm trong máy chủ của công ty. Mỗi lần hỏi, câu hỏi và những đoạn vừa tra được được gửi tới Claude của Anthropic để soạn câu trả lời.",
    ["Theo chính sách Anthropic công bố, dữ liệu gửi qua API mặc định ", link("https://privacy.claude.com/en/articles/7996868-is-my-data-used-for-model-training", "không dùng để huấn luyện"), " và ", link("https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data", "được xoá trong 30 ngày"), ", trừ vài ngoại lệ như nội dung bị hệ thống an toàn đánh dấu."]]],
  ["Trợ lý trả lời sai thì sao?", [
    "Có thể sai, nên mỗi ý đều kèm nguồn để bấm kiểm tra. Không thấy dữ liệu thì trợ lý nói là không thấy.",
    "Hành động trên trang luôn dừng ở thẻ duyệt, nên một câu hiểu nhầm không tự thành tin nhắn gửi đi."]],
  ["Nhân viên có ra lệnh cho trợ lý được không?", [
    "Không. Chỉ CEO và người được CEO thêm vào danh sách. Người khác chỉ hỏi được thông tin, trong nhóm đã bật trả lời.",
    "Máy chủ kiểm tra người gửi, không để AI tự quyết."]],
  ["Trợ lý có đọc hết Zalo không?", ["Chỉ các nhóm được bật theo dõi ở trang Nhóm Zalo. Nhóm nào chỉ đọc, nhóm nào được trả lời đều chọn riêng."]],
  ["Kết nối Zalo bằng cách nào?", [
    "Một tiện ích Chrome đọc Zalo Web bằng tài khoản đăng nhập trên máy đó và gửi các tin trong hàng đợi. Đây không phải cổng chính thức của Zalo, nên khi Zalo Web đổi giao diện thì tiện ích phải cập nhật.",
    "Để tài khoản không bị khoá, mỗi hội thoại nhận tối đa 6 tin chủ động mỗi giờ, và không nhắc từ 21:00 tới 07:30. Máy đó tắt thì tin nằm chờ trong hàng đợi."]],
  ["Khác gì hỏi ChatGPT?", ["ChatGPT không biết công ty mình đang có gì. Trợ lý này đọc sẵn email và Zalo, nhớ quyết định cũ, tự theo dõi việc tới khi xong, và làm được việc chứ không chỉ trả lời."]],
  ["Chi phí AI bao nhiêu?", [
    ["Tính theo lượng chữ đọc và viết. Claude Opus 5.6: ", link("https://platform.claude.com/docs/en/about-claude/pricing", "4 USD mỗi triệu token đọc vào, 20 USD mỗi triệu token viết ra"), "."],
    "Chưa đo mức dùng thật của công ty. Nên chạy thử một tuần rồi chốt ngân sách theo số đo được."]],
  ["Mất mạng hoặc Claude ngừng thì sao?", ["Trang web, bảng việc, lịch họp và dữ liệu vẫn dùng được vì nằm ở máy chủ. Phần hỏi đáp dừng tới khi nối lại. Tin nhắc nằm trong hàng đợi, quá 4 giờ chưa gửi được thì bỏ để không nhắc muộn."]],
  ["Muốn dùng thật cần chuẩn bị gì?", ["Một máy chủ, tài khoản Claude Console, hộp Gmail nhận báo cáo, một máy mở Chrome đăng nhập Zalo, danh sách nhân viên và khách hàng.", "Nên bắt đầu với hai, ba nhóm Zalo và một phòng ban, đúng ý rồi mới mở rộng."]],
  ["Doanh thu, công nợ lấy từ đâu?", ["Từ CRM và phần mềm kế toán, tự đồng bộ 15 phút một lần và chỉ đọc. Sản lượng, tỷ lệ lỗi lấy từ báo cáo của xưởng, duyệt xong mới ghi.",
    "Số nhân viên viết trong báo cáo được so lại với hai phần mềm đó. Lệch thì hiện ở trang Kết nối dữ liệu, kèm đơn hoặc phiếu thu gây lệch nếu tìm thấy."]],
  ["Nối CRM, kế toán thật thì phải làm gì?", ["Cần biết công ty đang dùng phần mềm nào và phần mềm đó có cho lấy dữ liệu qua API hoặc xuất file không. Sau đó viết phần đọc dữ liệu cho đúng phần mềm; bảng dữ liệu, đối chiếu và trang này giữ nguyên.",
    "Chưa nối phần mềm thật nào."]],
  ["Lịch họp có nối Google Calendar chưa?", ["Chưa. Lịch họp hiện nằm riêng trong hệ thống, nhắc CEO qua Zalo và chưa tự mời người dự."]],
];

export async function viewFlow(root) {
  const status = await api("GET", "/api/assistant/status").catch(() => ({}));
  const story = h("div", { class: "story" });
  const tell = (key) => {
    const s = STORIES[key];
    story.replaceChildren(
      h("div", { class: "story-say" }, h("p", {}, s.say),
        h("button", { class: "btn primary", type: "button", onclick: () => (s.run.kind === "ask" ? askAssistant(s.run.text) : runStep(s.run).catch(fail)) }, icon("play"), "Chạy thử")),
      h("ol", { class: "story-steps" }, s.steps.map((t) => h("li", {}, t))));
  };
  tell("ask");
  root.append(
    h("div", { class: "page-head" }, h("div", {}, h("h1", {}, "Cách hoạt động"),
      h("p", { class: "page-sub" }, "Từ một email hay tin nhắn tới lúc việc được làm xong. Mở trang này khi có người hỏi hệ thống chạy thế nào."))),
    h("section", { class: "panel panel-pad gap" },
      h("ol", { class: "how" }, STAGES.map((s) => h("li", { class: s.key ? "key" : null },
        h("div", { class: "how-head" }, h("span", { class: "how-icon" }, icon(s.icon)), h("h2", {}, s.title)),
        h("ul", {}, s.lines.map((t) => h("li", {}, t))),
        h("a", { href: "#/" + s.page }, s.see)))),
      h("p", { class: "how-back" }, icon("refresh"), "Kết quả quay lại kho dữ liệu, nên lần hỏi sau trợ lý biết việc đã tới đâu.")),
    h("section", { class: "panel panel-pad gap" },
      h("div", { class: "page-head" }, h("h2", {}, "Đi theo một ví dụ"), segments(Object.entries(STORIES).map(([k, s]) => [k, s.label]), "ask", tell, "Chọn ví dụ")),
      story),
    h("section", { class: "rules-3 gap" }, RULES.map((r) => h("div", { class: "panel panel-pad" + (r.key ? " key" : "") },
      h("h2", {}, icon(r.icon), r.title), h("ul", {}, r.lines.map((t) => h("li", {}, t))), r.note ? h("p", { class: "muted small" }, r.note) : null))),
    h("section", { class: "panel panel-pad gap faq" }, h("h2", {}, "Người xem hay hỏi"),
      questions(!!status.live).map(([q, a]) => h("details", {}, h("summary", {}, q, icon("right")), a.map((t) => h("p", {}, t))))));
}
