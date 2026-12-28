"""Chạy mọi bài test (mỗi file một tiến trình riêng, song song theo cổng).

    uv run python tests/run_all.py            # tất cả
    uv run python tests/run_all.py tasks ocr  # chỉ các file có tên chứa từ này
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _ports(path: Path) -> frozenset[str]:
    return frozenset(re.findall(r"\b(8[67]\d\d)\b", path.read_text(encoding="utf-8")))


def _run(paths: list[Path]) -> list[tuple[str, int, float, str]]:
    out = []
    for p in paths:
        t = time.time()
        r = subprocess.run([sys.executable, str(p)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", cwd=HERE.parent, env={**os.environ, "PYTHONUTF8": "1"})
        out.append((p.name, r.returncode, time.time() - t, (r.stdout + r.stderr)[-2500:]))
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    words = sys.argv[1:]
    files = [p for p in sorted(HERE.glob("*_test.py")) if not words or any(w in p.name for w in words)]
    groups: list[tuple[set[str], list[Path]]] = []   # file dùng chung cổng thì chạy lần lượt
    for p in files:
        ports = set(_ports(p))
        same = [g for g in groups if g[0] & ports]
        merged = (ports.union(*(g[0] for g in same)), [x for g in same for x in g[1]] + [p])
        groups = [g for g in groups if g not in same] + [merged]
    groups.sort(key=lambda g: -len(g[1]))                # nhóm phải chạy lần lượt thì bắt đầu trước
    failed = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        for results in pool.map(_run, [g[1] for g in groups]):
            for name, code, sec, tail in results:
                print(f"{'ĐẠT ' if code == 0 else 'LỖI '} {name:<32} {sec:5.1f}s")
                if code:
                    failed += 1
                    print("    " + tail.replace("\n", "\n    "))
    print(f"\n{len(files) - failed}/{len(files)} file đạt")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
