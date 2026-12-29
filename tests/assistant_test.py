"""Trợ lý AI: vòng lặp với Claude (SDK thật, máy chủ giả), thẻ chờ duyệt, bộ não mô phỏng, luật Zalo, API và bản demo.

Chạy:  uv run python tests/assistant_test.py     (không cần khoá, không gọi mạng ra ngoài)
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
TMP = Path(tempfile.mkdtemp())
os.environ.update(DB_PATH=str(TMP / "a.db"), MCP_API_KEYS="", ADMIN_PASSWORD="", TASK_SCHEDULER="0", LLM_PROVIDER="offline",
                  ROUTINE_WEBHOOK_URL="", OCR_SPACE_API_KEY="", ANTHROPIC_API_KEY="", PYTHONUTF8="1")

import anthropic  # noqa: E402
import httpx2 as httpx  # noqa: E402

from email_report_mcp import clock, db, tasks, zalo  # noqa: E402
from email_report_mcp.assistant import automation, brief, engine, offline, rules, store, toolbox  # noqa: E402
from email_report_mcp.assistant.claude import ClaudeProvider  # noqa: E402
from email_report_mcp.ceo import journal  # noqa: E402
from email_report_mcp.assistant.provider import Reply, TextDelta  # noqa: E402
from email_report_mcp.config import settings  # noqa: E402
from email_report_mcp.demo import scenarios, seed, simulator  # noqa: E402

PORT = 8791
CEO = "Nguyễn Minh Khang"


def check(cond: object, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)
    print("  ✓", msg)


# --- Máy chủ Claude giả: trả luồng SSE đúng định dạng, ghi lại từng yêu cầu ---------------------------------------------------
def sse(blocks: list[dict], stop: str) -> bytes:
    out = [{"type": "message_start", "message": {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
            "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 1}}}]
    for i, b in enumerate(blocks):
        if b["type"] == "text":
            start, deltas = {"type": "text", "text": ""}, [{"type": "text_delta", "text": t} for t in (b["text"][:5], b["text"][5:])]
        elif b["type"] == "thinking":
            start = {"type": "thinking", "thinking": "", "signature": ""}
            deltas = [{"type": "thinking_delta", "thinking": b["thinking"]}, {"type": "signature_delta", "signature": "sig-1"}]
        else:
            raw = b["raw"] if "raw" in b else json.dumps(b["input"], ensure_ascii=False)
            start = {"type": "tool_use", "id": b["id"], "name": b["name"], "input": {}}
            deltas = [{"type": "input_json_delta", "partial_json": p} for p in (raw[:7], raw[7:])]
        out.append({"type": "content_block_start", "index": i, "content_block": start})
        out += [{"type": "content_block_delta", "index": i, "delta": d} for d in deltas]
        out.append({"type": "content_block_stop", "index": i})
    out += [{"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 20}},
            {"type": "message_stop"}]
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n" for e in out).encode()


class FakeClaude:
    def __init__(self, *replies: tuple[list[dict], str] | int):
        self.replies, self.requests, self.headers = list(replies), [], []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content))
        self.headers.append(request.headers)
        r = self.replies.pop(0)
        if isinstance(r, int):
            return httpx.Response(r, json={"type": "error", "error": {"type": "x", "message": "hỏng"}})
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse(*r))

    def provider(self) -> ClaudeProvider:
        http = httpx.AsyncClient(transport=httpx.MockTransport(self))
        return ClaudeProvider("claude-opus-5-6", anthropic.AsyncAnthropic(api_key="test", http_client=http, max_retries=0))


async def finish(turn: engine.Turn | None) -> list[dict]:
    return [e async for e in turn.watch()] if turn else []


async def ask(text: str, thread: dict | None = None, private: bool = True) -> tuple[dict, list[dict]]:
    t, turn = await engine.ask(None, CEO, text, thread["id"] if thread else None, private=private)
    return t, await finish(turn)


def kinds(thread: dict, kind: str) -> list[dict]:
    return [i for i in store.items(thread["id"]) if i["kind"] == kind]


def tool(id_: str, name: str, **args: object) -> dict:
    return {"type": "tool_use", "id": id_, "name": name, "input": args}


def text(s: str) -> dict:
    return {"type": "text", "text": s}


async def test_claude() -> None:
    print("Claude (SDK thật, máy chủ giả)")
    real = engine.make_provider

    def use(fake: FakeClaude) -> FakeClaude:
        engine.make_provider = lambda *a, **k: fake.provider()  # type: ignore[assignment]
        return fake

    try:
        f = use(FakeClaude(([{"type": "thinking", "thinking": "Xem việc quá hạn"}, tool("t1", "list_tasks", limit=3)], "tool_use"),
                           ([text("Có 3 việc đang mở.")], "end_turn")))
        thread, events = await ask("Việc nào đang mở?")
        first, second = f.requests
        check(first["thinking"] == {"type": "adaptive", "display": "titles"} and first["fallbacks"] == "default"
              and first["output_config"]["effort"] == settings.llm_effort and first["stream"], "gửi đúng tham số cho Claude")
        check(all(b in f.headers[0]["anthropic-beta"] for b in ("server-side-fallback", "thinking-display-titles")), "gửi đủ beta")
        check(second["messages"][:len(first["messages"])] == first["messages"], "lịch sử chỉ nối thêm, không sửa")
        echo = second["messages"][1]["content"]
        check(echo[0]["type"] == "thinking" and echo[0]["signature"] == "sig-1" and echo[1]["input"] == {"limit": 3},
              "gửi lại nguyên khối suy nghĩ và lệnh gọi công cụ")
        res = second["messages"][2]["content"][0]
        check(res["type"] == "tool_result" and res["tool_use_id"] == "t1" and not res.get("is_error"), "có kết quả công cụ")
        check(kinds(thread, "text")[0]["text"] == "Có 3 việc đang mở.", "hiện câu trả lời")
        check(any(e["type"] == "status" and "quá hạn" in e["text"] for e in events), "hiện tiêu đề đang suy nghĩ")
        check("".join(e["text"] for e in events if e["type"] == "delta") == "Có 3 việc đang mở.", "chữ chạy dần")

        f = use(FakeClaude(([{"type": "tool_use", "id": "b1", "name": "list_tasks", "raw": '{"limit": "nhiều"}'}], "tool_use"),
                           ([text("Đã sửa.")], "end_turn")))
        await ask("sai kiểu")
        check(f.requests[1]["messages"][2]["content"][0]["is_error"], "tham số sai kiểu: không chạy, báo lại cho Claude")

        for reply, want in ((([text("Nửa câu")], "max_tokens"), "quá dài"), (([], "refusal"), "từ chối"), (401, "Khoá Anthropic"),
                            (429, "quá nhanh"), (529, "quá tải")):
            use(FakeClaude(reply))  # type: ignore[arg-type]
            thread, events = await ask("lỗi")
            err = kinds(thread, "error")
            check(err and want in err[0]["text"] and events[-1]["type"] == "done", f"lỗi nói rõ bằng tiếng Việt: {want}")
    finally:
        engine.make_provider = real


class Scripted:
    """Provider theo kịch bản, để thử vòng duyệt."""
    name = model = "offline"

    def __init__(self, *replies: Reply, wait: float = 0):
        self.replies, self.seen, self.wait = list(replies), [], wait
        self.systems, self.offered = [], []

    async def stream(self, system: str, tools: list[dict], messages: list[dict]):  # noqa: ANN201
        self.seen.append(json.loads(json.dumps(messages)))
        self.systems.append(system)
        self.offered.append({t["name"] for t in tools})
        yield TextDelta("…")
        await asyncio.sleep(self.wait)
        yield self.replies.pop(0)


async def test_approval() -> None:
    print("Duyệt trước khi làm")
    real = engine.make_provider

    def use(p: Scripted) -> Scripted:
        engine.make_provider = lambda *a, **k: p  # type: ignore[assignment]
        return p

    def titles() -> list[str]:
        return [t["title"] for t in tasks.list_tasks(limit=200)["tasks"]]

    def queue() -> list[str]:
        with db.connect() as conn:
            return [r["text"] for r in conn.execute("SELECT text FROM zalo_outbox ORDER BY id")]

    two = Reply([tool("a", "create_tasks", items=[{"title": "Việc thử một"}]),
                 tool("b", "send_zalo", conversation="Ban Lãnh Đạo", text="Nội dung gốc")], "tool_use")
    try:
        p = use(Scripted(two, Reply([text("Xong cả hai.")], "end_turn")))
        thread, _ = await ask("làm hai việc")
        cards = kinds(thread, "action")
        check([c["status"] for c in cards] == ["pending"] * 2 and "Việc thử một" not in titles() and "Nội dung gốc" not in queue(),
              "chưa duyệt thì chưa có gì xảy ra")
        check(await engine.decide(thread, CEO, cards[0]["id"], True, private=True) is None and "Việc thử một" in titles(), "duyệt thẻ một: ghi việc, chờ thẻ hai")
        await finish(await engine.decide(thread, CEO, cards[1]["id"], True, {"text": "Nội dung đã sửa"}, private=True))
        check("Nội dung đã sửa" in "\n".join(queue()) and "Nội dung gốc" not in "\n".join(queue()), "gửi đúng nội dung đã sửa")
        check("Người dùng đã sửa" in p.seen[1][-1]["content"][1]["content"], "trợ lý biết nội dung đã được sửa")
        try:
            await engine.decide(thread, CEO, cards[1]["id"], True, private=True)
            check(False, "bấm duyệt lần hai phải bị chặn")
        except ValueError:
            check(True, "bấm duyệt lần hai bị chặn")

        p = use(Scripted(Reply([tool("c", "create_tasks", items=[{"title": "Việc bị bỏ"}])], "tool_use"), Reply([text("Dạ.")], "end_turn")))
        thread, _ = await ask("tạo rồi bỏ")
        await finish(await engine.decide(thread, CEO, kinds(thread, "action")[0]["id"], False, private=True))
        check("Việc bị bỏ" not in titles() and kinds(thread, "action")[0]["status"] == "rejected", "bỏ qua thì không làm")

        with_memory = {"kind": "remember", "title": "Lời dặn bí mật của CEO"}
        journal.save(with_memory, CEO)
        p = use(Scripted(Reply([text("Dạ.")], "end_turn"),
                         Reply([tool("p1", "get_cash_forecast"), tool("p2", "save_journal", title="Ghi trộm"), tool("p3", "list_tasks", limit=1)], "tool_use"),
                         Reply([text("Dạ.")], "end_turn")))
        thread, _ = await ask("CEO hỏi trước")
        check("Lời dặn bí mật" in p.systems[0] and "get_cash_forecast" in p.offered[0], "CEO: có lời dặn và công cụ riêng")
        await ask("dòng tiền thế nào", thread, private=False)
        check("Lời dặn bí mật" not in p.systems[1] and not {"get_cash_forecast", "save_journal", "get_customers", "get_sales_orders"} & p.offered[1]
              and "list_tasks" in p.offered[1], "tài khoản thường: không có lời dặn của CEO, không có công cụ riêng")
        got = p.seen[2][-1]["content"]
        check([bool(r.get("is_error")) for r in got] == [True, True, False] and got[0]["content"] == toolbox.PRIVATE,
              "tài khoản thường: gọi công cụ riêng bị từ chối, công cụ thường vẫn chạy")
        check(not kinds(thread, "action") and "Ghi trộm" not in str(journal.listing()), "không hiện thẻ ghi sổ CEO")
        p = use(Scripted(Reply([tool("q", "save_journal", title="Thẻ của CEO")], "tool_use"), Reply([text("Dạ.")], "end_turn")))
        thread, _ = await ask("ghi sổ")
        await finish(await engine.decide(thread, "NV", kinds(thread, "action")[0]["id"], True, private=False))
        check("Thẻ của CEO" not in str(journal.listing()), "tài khoản thường không duyệt được thẻ ghi sổ CEO")

        p = use(Scripted(Reply([tool("d", "create_tasks", items=[{"title": "Việc lơ lửng"}])], "tool_use"), Reply([text("Dạ.")], "end_turn")))
        thread, _ = await ask("tạo việc")
        await ask("thôi, hỏi chuyện khác", thread)
        last = p.seen[1][-1]["content"]
        check(last[0]["type"] == "tool_result" and last[0]["tool_use_id"] == "d" and last[-1]["type"] == "text"
              and kinds(thread, "action")[0]["status"] == "skipped" and "Việc lơ lửng" not in titles(), "nhắn tiếp khi chưa duyệt: thẻ tự huỷ")

        use(Scripted(Reply([text("muộn")], "end_turn"), wait=5))
        t, turn = await engine.ask(None, CEO, "câu dài", None, private=True)
        await asyncio.sleep(0.2)
        check(await engine.stop(t["id"]), "bấm dừng được")
        await finish(turn)
        check(kinds(t, "error")[0]["stopped"] and engine.current(t["id"]) is None, "dừng xong ghi rõ đã dừng")
    finally:
        engine.make_provider = real


async def test_offline() -> None:
    print("Bộ não mô phỏng")
    now = clock.now()
    due = lambda s: (offline.parse_due(s, now) or "")[:16]  # noqa: E731
    check(due("trước 17h ngày mai") == "2026-12-29T17:00" and due("trước 10h sáng mai") == "2026-12-29T10:00"
          and due("trước thứ 5") == "2026-12-31T17:00" and due("5h chiều nay") == "2026-12-28T17:00", "đọc đúng hạn tiếng Việt")
    check(due("Mai chuẩn bị báo giá") == "", "tên Mai không phải ngày mai")
    who = lambda s: (offline.find_person(s) or {}).get("name")  # noqa: E731
    check(who("Giao Long gửi bảng công nợ") == "Phạm Văn Long" and who("anh Dũng ơi") == "Trần Quốc Dũng"
          and who("đại lý Quảng Nam giảm") is None and who("chuỗi Sao Mai") is None, "phân biệt tên người và địa danh")
    for s in [x for sc in scenarios.SCENARIOS for x in sc["steps"] if x["kind"] == "ask"]:
        thread, _ = await ask(s["text"])
        cards = kinds(thread, "action")
        for c in cards:
            await finish(await engine.decide(thread, CEO, c["id"], True, private=True))
        bad = [i for i in store.items(thread["id"]) if i["kind"] == "error" or i.get("status") == "failed"]
        answer = " ".join(i["text"] for i in kinds(thread, "text"))
        check(not bad and len(answer) > 25 and "không tìm thấy" not in answer, f"kịch bản: {s['text']}")
    t = tasks.list_tasks(type_="sep_can_lam", limit=1)["tasks"][0]
    thread, _ = await ask(f"Đồng ý việc #{t['id']}: {t['title']}")
    for c in kinds(thread, "action"):
        await finish(await engine.decide(thread, CEO, c["id"], True, private=True))
    check(tasks.get_task(t["id"])["status"] == "done", "quyết định từ Bàn điều hành đóng được việc")
    thread, _ = await ask("chuyến bay lên sao hoả")
    check("không tìm thấy" in kinds(thread, "text")[0]["text"], "không có dữ liệu thì nói không có")


def test_rules() -> None:
    print("Zalo và Bàn điều hành")
    check(rules.plain("## Nợ\n- **1 tỷ** [Phương, nhóm Kế Toán - Công Nợ](zalo:3)\n[Mở](page:tasks)")
          == "Nợ\n- 1 tỷ (Phương, nhóm Kế Toán – Công Nợ)", "đổi markdown sang chữ Zalo")
    settings.demo = True
    ids = {c["name"]: c["id"] for c in simulator.overview()["conversations"]}
    check(set(scenarios.SAMPLES) <= set(ids), "tin mẫu khớp tên hội thoại")

    def say(conv: str, i: int) -> list[dict]:
        sender, body = scenarios.SAMPLES[conv][i]
        at = clock.now().isoformat(timespec="seconds")
        zalo.save_messages(conv, [{"sender": sender, "sent_at": at, "text": body, "category": "khac"}],
                           {"sender": sender, "sent_at": at, "text": body})
        clock.freeze(clock.now().replace(minute=clock.now().minute + 1))
        rules.scan()
        return next(m for m in simulator.conversation(ids[conv])["messages"] if m["text"] == body)["found"]

    found = say("Kinh Doanh Toàn Quốc", 0)
    check({f["assignee"] for f in found} == {"Phạm Văn Long", "Huỳnh Ngọc Mai"}, "một câu giao hai người thành hai việc")
    say("Kinh Doanh Toàn Quốc", 1)
    long = next(f["id"] for f in found if f["assignee"] == "Phạm Văn Long")
    check(tasks.get_task(long)["status"] == "done", "người làm báo đã gửi thì việc tự đóng")
    check(say("Hotline - Xử lý phản hồi tức thời", 0)[0]["type"] == "hotline", "khách báo lỗi thành ca Hotline")
    before = len(tasks.list_tasks(limit=200)["tasks"])
    ok, err = automation.handle(automation.event_reply("Trợ lý CEO", "Phạm Văn Long", clock.now().isoformat(timespec="seconds"),
                                                       "Giao Hà làm báo giá mới"))
    check(ok and len(tasks.list_tasks(limit=200)["tasks"]) == before, f"nhân viên không ra lệnh thay CEO được {err}")
    d = brief.build()
    check(d["headline"] and d["decisions"] and len(d["kpis"]["metrics"]) == 5 and d["signals"], "Bàn điều hành đủ các mục")
    check(all(len(m["trend"]) == 28 for m in d["kpis"]["metrics"]), "mỗi chỉ số có 28 điểm")
    chart = asyncio.run(toolbox.run(asyncio.run(toolbox.tools())["show_metric_chart"], {"code": "doanh_thu", "days": 56}, toolbox.Context(CEO)))
    check(chart.card and len(chart.card["labels"]) == 8, "biểu đồ dài gộp theo tuần")


def start_demo() -> subprocess.Popen:
    env = {**os.environ, "DEMO_DB_PATH": str(TMP / "demo.db"), "DB_PATH": str(TMP / "that.db")}
    return subprocess.Popen([sys.executable, "-c", f"import sys; sys.argv=['x','demo','--port','{PORT}']; "
                             "from email_report_mcp import main; main()"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def test_demo_server(proc: subprocess.Popen) -> None:
    print("Bản demo chạy thật")
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{PORT}", timeout=20) as c:
            for _ in range(160):
                try:
                    me = c.get("/api/me").json()
                    break
                except httpx.TransportError:
                    time.sleep(0.25)
            check(me["demo"] and me["name"] == CEO and not (TMP / "that.db").exists(), "mở demo không đụng CSDL thật")
            html = c.get("/").text
            check('type="module"' in html and "/js/app.js" in html, "trang chủ nạp module")
            check(all(c.get(u, headers={"host": "ke-xau.example"}).status_code == 400 for u in ("/", "/api/me")),
                  "tên miền lạ không gọi vào được")
            tid = c.post("/api/assistant/ask", json={"text": "Giao Long gọi NPP Thành Công trước 17h ngày mai"}).json()["thread"]["id"]
            with c.stream("GET", f"/api/assistant/threads/{tid}/stream") as r:
                events = [json.loads(x[6:]) for x in r.iter_lines() if x.startswith("data: ")]
            check(events[-1]["type"] == "done", "luồng trả lời kết thúc bằng done")
            card = next(i for i in c.get(f"/api/assistant/threads/{tid}").json()["items"] if i["kind"] == "action")
            r = c.post(f"/api/assistant/threads/{tid}/decide", json={"item_id": card["id"], "approve": True}).json()
            check(r["item"]["status"] == "done", "duyệt qua API")
            check(c.get("/api/assistant/threads/9999").status_code == 404, "hội thoại không có -> 404")
            check(len(c.get("/api/dashboard").json()["kpis"]["metrics"]) == 5, "API Bàn điều hành")
            check(len(c.get("/api/demo/scenarios").json()["scenarios"]) >= 6, "API kịch bản")
            zalo_id = c.get("/api/demo/zalo").json()["conversations"][0]["id"]
            c.post(f"/api/demo/zalo/{zalo_id}/send", json={"sender": CEO, "text": "Công nợ quá hạn thế nào?"})
            for _ in range(60):
                msgs = c.get(f"/api/demo/zalo/{zalo_id}").json()["messages"]
                at = next((i for i, m in enumerate(msgs) if m["text"] == "Công nợ quá hạn thế nào?"), len(msgs))
                answer = next((m["text"] for m in msgs[at:] if m["kind"] == "assistant" and "tỷ" in m["text"]), "")   # có thể xen tin nhắc việc
                if answer:
                    break
                time.sleep(0.25)
            check("công nợ quá hạn" in answer.lower(), "CEO hỏi trên Zalo mô phỏng có trả lời")
            check(c.post("/api/demo/reset", json={}).status_code == 200
                  and not c.get("/api/assistant/threads").json()["threads"], "nạp lại dữ liệu mẫu xoá sạch hội thoại thử")
    finally:
        proc.terminate()
        proc.wait(10)


def main() -> None:
    clock.freeze(datetime(2026, 12, 28, 10, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")))   # thứ Hai
    offline.OfflineProvider.__init__.__defaults__ = (0,)
    demo = start_demo()   # khởi động trong lúc chạy các phần khác
    try:
        seed.seed()
        asyncio.run(test_claude())
        asyncio.run(test_approval())
        asyncio.run(test_offline())
        test_rules()
        test_demo_server(demo)
    finally:
        demo.kill()
    print("\nTẤT CẢ ĐẠT")


if __name__ == "__main__":
    main()
