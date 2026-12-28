"""Email Report MCP server."""

from __future__ import annotations

import argparse
import json
import secrets
import sys


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream and (stream.encoding or "").lower() != "utf-8":
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

    parser = argparse.ArgumentParser(prog="email-report-mcp", description="MCP server lưu trữ email báo cáo")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="Chạy MCP server (HTTP) — mặc định")
    sub.add_parser("gen-key", help="Sinh API key ngẫu nhiên")
    imp = sub.add_parser("import-json", help="Nạp báo cáo từ file JSON (mảng các object như tool save_reports)")
    imp.add_argument("file")
    imp.add_argument("--source", default="json-import")
    emp = sub.add_parser("import-employees", help="Nạp nhân viên từ CSV: email,name,department")
    emp.add_argument("file")
    rst = sub.add_parser("reset-password", help="Đặt lại mật khẩu đăng nhập trang web (vd khi admin quên mật khẩu)")
    rst.add_argument("username", nargs="?", default="admin")
    rt = sub.add_parser("routine-test", help="Gửi thử một sự kiện tới routine Claude (ROUTINE_WEBHOOK_URL) để kiểm "
                                             "tra URL / token")
    rt.add_argument("text", nargs="?", default="[SỰ KIỆN: kiem_tra] Máy chủ TLC gửi thử tới routine. Chỉ cần gọi "
                                               "get_instructions(event='routine') rồi trả lời 'OK', không gửi tin Zalo.")
    sub.add_parser("schedules", help="Liệt kê lịch tự động (giờ chạy, lần tới, lần gần nhất)")
    rs = sub.add_parser("run-schedule", help="Chạy ngay một lịch tự động (gọi routine, gửi thật cho CEO)")
    rs.add_argument("schedule_id", type=int)
    dm = sub.add_parser("demo", help="Chạy bản demo với công ty mẫu (CSDL riêng, Zalo mô phỏng, không đụng dữ liệu thật)")
    dm.add_argument("--port", type=int, default=8765)
    dm.add_argument("--reset", action="store_true", help="Nạp lại dữ liệu mẫu từ đầu")
    dm.add_argument("--open", action="store_true", help="Mở trình duyệt khi chạy xong")
    args = parser.parse_args()

    if args.cmd == "demo":
        from .demo.launch import run

        run(args.port, args.reset, args.open)
        return

    if args.cmd == "gen-key":
        print(secrets.token_urlsafe(32))
        return

    from . import db

    db.init_db()

    if args.cmd == "reset-password":
        from getpass import getpass

        from . import users

        tty = sys.stdin.isatty()
        pw = getpass("Mật khẩu mới: ") if tty else sys.stdin.readline().rstrip("\r\n")
        if tty and getpass("Nhập lại: ") != pw:
            sys.exit("Hai lần nhập không khớp")
        try:
            users.reset_password(args.username, pw)
        except ValueError as e:
            sys.exit(str(e))
        print(f"Đã đặt lại mật khẩu cho '{args.username}'. Mọi phiên đăng nhập cũ đã hết hiệu lực.")
        return

    if args.cmd == "routine-test":
        from . import tasks
        from .config import settings

        if not settings.routine_webhook_url:
            sys.exit("Chưa đặt ROUTINE_WEBHOOK_URL trong .env")
        ok, err = tasks.post_routine(args.text)
        if not ok:
            sys.exit(f"Gọi routine LỖI: {err}")
        print("Đã gọi routine thành công — xem phiên mới trong Claude (claude.ai/code → Routines → lịch sử chạy).")
        return

    if args.cmd in ("schedules", "run-schedule"):
        from . import schedules

        schedules.seed_defaults()
        if args.cmd == "run-schedule":
            try:
                r = schedules.run_now(args.schedule_id, "dòng lệnh", sync=True)
            except ValueError as e:
                sys.exit(str(e))
            r = schedules.get_run(r["id"]) or r
            print(f"Lượt #{r['id']} của lịch #{r['schedule_id']}: {r['status']}"
                  + (f" — lỗi: {r['error']}" if r.get("error") else "")
                  + (f" — {r['warning']}" if r.get("warning") else ""))
            return
        res = schedules.list_schedules()
        print(f"Gửi CEO: {res['ceo_conversation'] or '(chưa có chat riêng CEO)'} · routine webhook: "
              f"{'có' if res['routine_webhook'] else 'CHƯA cấu hình'}")
        for s in res["schedules"]:
            last = s["last_run"]
            print(f"#{s['id']:<3} {'BẬT' if s['enabled'] else 'tắt':<4} {s['name']:<28} {','.join(s['times']):<20} "
                  f"ngày {','.join(map(str, s['weekdays'])):<14} -> {s['target'] or '?':<22} "
                  f"lần tới {s['next_run'] or '-':<26} gần nhất {(last['status'] + ' ' + last['slot']) if last else '-'}")
        return

    if args.cmd == "import-json":
        from . import ingest

        with open(args.file, encoding="utf-8") as f:
            items = json.load(f)
        counts = {"inserted": 0, "duplicate": 0, "failed": 0}
        for it in items:
            try:
                counts["inserted" if db.insert_report(ingest.normalize(it, args.source)) else "duplicate"] += 1
            except Exception as e:  # noqa: BLE001
                counts["failed"] += 1
                print("Lỗi:", e, file=sys.stderr)
        db.log_import(args.source, len(items), counts["inserted"], counts["duplicate"], counts["failed"])
        print(counts)
        return

    if args.cmd == "import-employees":
        import csv

        with open(args.file, encoding="utf-8-sig", newline="") as f:
            n = 0
            for row in csv.DictReader(f):
                db.upsert_employee(row["email"], row["name"], row.get("department") or None)
                n += 1
        print(f"Đã nạp {n} nhân viên")
        return

    from .server import serve

    serve()
