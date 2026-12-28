"""CRM, kế toán (mô phỏng): đồng bộ, đọc số trong báo cáo, đối chiếu, duyệt số xưởng.

Chạy:  uv run python tests/sources_test.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
TMP = Path(tempfile.mkdtemp())
os.environ.update(DB_PATH=str(TMP / "s.db"), MCP_API_KEYS="", ADMIN_PASSWORD="", TASK_SCHEDULER="0", LLM_PROVIDER="offline",
                  ROUTINE_WEBHOOK_URL="", OCR_SPACE_API_KEY="", ANTHROPIC_API_KEY="", PYTHONUTF8="1")

from email_report_mcp import clock, db, metrics, sources  # noqa: E402
from email_report_mcp.assistant import offline, source_tools  # noqa: E402
from email_report_mcp.assistant.toolbox import Context  # noqa: E402
from email_report_mcp.ceo import cash, customers, insights  # noqa: E402
from email_report_mcp.config import settings  # noqa: E402
from email_report_mcp.demo import external, seed, timeline  # noqa: E402
from email_report_mcp.sources import Batch, checks, reports, sync  # noqa: E402

NOW = datetime(2026, 12, 28, 10, 20, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))


def check(cond: object, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)
    print("  ✓", msg)


def fails(fn, *args, **kw) -> str:
    try:
        fn(*args, **kw)
    except (ValueError, db.Conflict) as e:
        return str(e)
    raise AssertionError(f"phải báo lỗi: {fn.__name__}{args}")


def one(sql: str, *args):
    with db.connect() as conn:
        return conn.execute(sql, args).fetchone()[0]


class Fake:
    simulated = False

    def __init__(self, id_: str, *batches: Batch):
        self.id, self.name, self.batches, self.cursors = id_, "Thử", list(batches), []

    def fetch(self, cursor: str) -> Batch:
        self.cursors.append(cursor)
        b = self.batches.pop(0)
        if isinstance(b, Exception):
            raise b
        return b


def order(ref: str, day: str, region: str, amount: float, **kw) -> dict:
    return {"type": "order", "ref": ref, "day": day, "region": region, "customer": "Khách A", "amount": amount} | kw


def test_not_connected() -> None:
    print("Chưa nối nguồn nào (bản thật hiện nay)")
    db.init_db()
    sync.tick()
    check(one("SELECT COUNT(*) FROM source_runs") == 0 and one("SELECT COUNT(*) FROM report_scans") == 0, "bộ hẹn giờ không làm gì")
    check(not any(s["connected"] for s in sync.status()) and "chưa được nối" in fails(sync.run, "crm"), "trang báo chưa nối")
    check(all("Chưa nối" in str(t.run({}, Context(actor="x")).data) for t in source_tools.TOOLS[:3]), "trợ lý nói chưa nối")
    metrics.save([{"day": "2026-12-01", "code": "doanh_thu", "dim": "Bắc", "value": 5}])
    check(metrics.save([{"day": "2026-12-01", "code": "doanh_thu", "dim": "Bắc", "value": 6}])["saved"] == 1, "số nhập tay vẫn sửa được như trước")


def test_sync() -> None:
    print("Đồng bộ")
    d1, d2 = "2026-12-02", "2026-12-03"
    first = Batch([order("A1", d1, "Bắc", 100), order("A2", d1, "Bắc", 50), order("A3", d1, "Bắc", 70, status="cancelled")], "5")
    fake = Fake("crm", first, Batch([order("A2", d2, "Bắc", 50)], "6"), ConnectionError("mất mạng"),
                Batch([order("A4", d2, "Bắc", 9), order("A5", "không phải ngày", "Bắc", 9)], "9"), Batch([], ""))
    sources.set_connectors([fake])
    value = lambda day, code: one("SELECT value FROM business_metrics WHERE day=? AND code=? AND dim='Bắc'", day, code)  # noqa: E731
    sync.run("crm")
    check((value(d1, "doanh_thu"), value(d1, "don_hang")) == (150, 2), "đơn huỷ không tính vào doanh thu")
    sync.run("crm")
    check(value(d1, "doanh_thu") == 100 and value(d2, "doanh_thu") == 50, "đơn dời ngày: tính lại cả ngày cũ lẫn ngày mới")
    check(sync.run("crm")["error"] == "mất mạng" and value(d1, "doanh_thu") == 100, "mất kết nối: báo lỗi, giữ số cũ")
    bad = sync.run("crm")
    check(bad["status"] == "failed" and value(d2, "doanh_thu") == 50 and one("SELECT COUNT(*) FROM crm_orders WHERE ref='A4'") == 0, "bản ghi hỏng: không ghi nửa chừng")
    sync.run("crm")
    check(fake.cursors == ["", "5", "6", "6", "6"], "sau lỗi thì lấy lại từ mốc cũ")
    check("CRM" in metrics.save([{"day": d1, "code": "doanh_thu", "dim": "Bắc", "value": 1}])["errors"][0]["error"], "số của CRM không sửa tay được")
    sources.set_connectors([])


def test_parse() -> None:
    print("Đọc số trong báo cáo")
    dims = {"doanh_thu": ["Miền Bắc", "Miền Nam"], "don_hang": ["Miền Bắc", "Miền Nam"], "san_luong": ["Xưởng 1 - Dân dụng", "Xưởng 2 - Công nghiệp"], "ty_le_loi": ["Xưởng 1 - Dân dụng"]}
    got = {(x["code"], x["dim"]): (x["value"], x["step"]) for x in reports.parse(
        "- Doanh thu miền bắc: 1,29 tỷ, 34 đơn hàng.\nThu tiền khách hàng trong ngày: 588 triệu.\nXưởng 1: 2.940 bộ, tỷ lệ lỗi 3,15%\nDoanh thu: 5 tỷ\nMục tiêu 9 tỷ", dims)}
    check(got[("doanh_thu", "Miền Bắc")][0] == 1.29e9 and round(got[("doanh_thu", "Miền Bắc")][1]) == 10_000_000 and got[("don_hang", "Miền Bắc")][0] == 34, "doanh thu, số đơn, độ mịn")
    check(got[("thu_tien", "")][0] == 588e6 and got[("san_luong", "Xưởng 1 - Dân dụng")][0] == 2940 and got[("ty_le_loi", "Xưởng 1 - Dân dụng")][0] == 3.15, "tiền thu, sản lượng, tỷ lệ lỗi")
    check(len(got) == 5, "câu không rõ vùng hoặc không đúng khuôn thì bỏ qua")
    check(reports._day("Đính chính báo cáo ngày 31/12", "2027-01-02") == "2026-12-31", "thư đính chính tính cho ngày ghi ở tiêu đề, qua năm vẫn đúng")


def test_demo() -> None:
    print("Công ty mẫu")
    p = checks.listing()
    by = {x["code"]: x for x in p["mismatches"]}
    check(set(by) == {"doanh_thu", "don_hang", "thu_tien"} and p["matched"] > 100, "đúng ba chỗ lệch dựng sẵn, các số khác khớp dù thư làm tròn")
    check("đơn đã huỷ" in by["doanh_thu"]["reason"] and "Kinh Bắc" in by["thu_tien"]["reason"], "chỉ ra chứng từ gây lệch")
    odd = next(x for x in p["pending"] if x["code"] == "san_luong")
    check(odd["doubt"] and odd["value"] == 19300, "số gõ thừa một chữ số bị nghi ngờ")
    stored = lambda: one("SELECT value FROM business_metrics WHERE code='san_luong' AND day=? AND dim=?", odd["day"], odd["dim"])  # noqa: E731
    check(stored() < 3000, "chưa duyệt thì số liệu chưa đổi")
    checks.decide(odd["id"], "approve", "CEO", 1930)
    check(stored() == 1930 and "đã được xử lý" in fails(checks.decide, odd["id"], "approve"), "duyệt với số đã sửa; không duyệt hai lần")
    check("không ghi theo báo cáo" in fails(checks.decide, by["doanh_thu"]["id"], "approve"), "số do CRM giữ thì không ghi theo báo cáo")
    checks.decide(by["doanh_thu"]["id"], "dismiss")
    check(len(checks.listing()["mismatches"]) == 2 and len(checks.listing()["reviewed"]) == 1, "đánh dấu đã xem")
    reports.scan()
    check(len(checks.listing()["mismatches"]) == 2, "đọc lại không làm hiện lại")
    check(any("lệch kế toán" in r["title"] for r in insights.risks()["risks"]), "chỗ lệch vào danh sách rủi ro")
    check(customers.profile("NPP Kinh Bắc")["orders"] and customers.profile("NPP Kinh Bắc")["deals"], "hồ sơ khách có đơn hàng, cơ hội")
    with_orders = one("SELECT COUNT(DISTINCT customer_id) FROM crm_orders WHERE customer_id IS NOT NULL")
    check(with_orders >= 17, f"{with_orders} khách có đơn hàng")


def test_activity() -> None:
    print("Phát sinh mới")
    end, before, money = metrics.summary(), metrics.today_so_far(), cash.position()["amount"]
    debt = customers.find("NPP Tây Đô")["debt_overdue"]
    external.activity()
    check(metrics.today_so_far() == before, "chưa đồng bộ thì chưa thấy")
    res = sync.run_all("CEO")
    now = metrics.today_so_far()
    check(all(r["status"] == "ok" for r in res) and now["don_hang"] == 3 and now["doanh_thu"] > 0, "đồng bộ xong thấy đơn mới")
    check(cash.position()["amount"] == money + 220e6 and customers.find("NPP Tây Đô")["debt_overdue"] == debt - 220e6, "số dư tăng, công nợ giảm đúng khoản khách trả")
    check(metrics.summary()["metrics"][0]["value"] == end["metrics"][0]["value"], "ngày đang dở không làm lệch số so 4 tuần")
    check(any(x["day"] == "2026-12-28" for x in checks.listing()["pending"]), "báo cáo xưởng mới vào danh sách chờ duyệt")
    check(all(r["total"] == 0 for r in sync.run_all()), "đồng bộ lần nữa không có gì mới")
    for _ in range(12):
        external.activity()
    check(all(r["status"] == "ok" for r in sync.run_all()) and one("SELECT COUNT(*) FROM ceo_customers WHERE debt_overdue < 0") == 0, "bấm nhiều lần vẫn chạy, nợ không âm")


def test_questions() -> None:
    print("Câu hỏi")
    tools = {t.name: t for t in source_tools.TOOLS}
    for q, name, words in (("Số liệu trong báo cáo có lệch với CRM, kế toán không?", "get_data_checks", "số khớp"), ("Doanh thu lấy từ đâu?", "get_data_checks", "mô phỏng"),
                           ("Cơ hội bán hàng nào sắp chốt?", "get_sales_pipeline", "Đại Phúc"), ("Hôm nay có đơn hàng mới nào?", "get_sales_orders", "Hôm nay có"),
                           ("Đơn hàng của NPP Thành Công gần đây", "get_sales_orders", "NPP Thành Công có")):
        intent = offline.detect(q)
        n, args = intent.steps[0][0]
        check(n == name and words in intent.answer([(n, args, tools[n].run(args, Context(actor="CEO")).data)]), q)


if __name__ == "__main__":
    with clock.at(NOW):
        test_not_connected()
        test_sync()
        test_parse()
        settings.db_path, settings.holidays, settings.demo = TMP / "demo.db", list(timeline.HOLIDAYS), True
        seed.seed(NOW)
        test_demo()
        test_activity()
        test_questions()
    print("\nĐạt hết.")
