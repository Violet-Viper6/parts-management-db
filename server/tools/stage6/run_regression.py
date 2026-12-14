# -*- coding: utf-8 -*-
"""阶段 6A：对隔离库执行五套全量回归。

每套脚本执行前都重置 07_seed 数据，避免前一套的写操作污染后一套。
只操作 parts_regress 这类隔离库，不连接也不修改 parts_db。
"""
import argparse
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SEED = ROOT / "db" / "seed" / "07_seed.sql"
DEFAULT_LOG_DIR = ROOT / "docs" / "stage6a" / "logs"

SUITES = [
    ("acceptance", "server/tools/acceptance.py", 88),
    ("smoke_test", "server/tools/smoke_test.py", 91),
    ("ui_check", "server/tools/ui_check.py", 89),
    ("ui_flow", "server/tools/ui_flow.py", 16),
    ("permission_check", "server/tools/permission_check.py", 24),
]


def run_mysql(mysql, host, port, user, password, database, sql):
    cmd = [
        mysql, "--no-defaults", "--protocol=TCP",
        "-h", host, "-P", str(port), "-u", user,
        "--default-character-set=utf8mb4", "--show-warnings", database,
    ]
    env = os.environ.copy()
    env["MYSQL_PWD"] = password
    return subprocess.run(
        cmd, input=sql, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        env=env, text=True, encoding="utf-8", errors="replace",
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="parts_regress")
    ap.add_argument("--base-url", default="http://127.0.0.1:5001")
    ap.add_argument("--mysql", default=os.getenv(
        "MYSQL_BIN", r"F:\MySQL\MySQL Server 8.0\bin\mysql.exe"))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=3311)
    ap.add_argument("--user", default="root")
    ap.add_argument("--password", default=os.getenv("MYSQL_ROOT_PASSWORD", ""))
    ap.add_argument("--log-dir", default=str(DEFAULT_LOG_DIR))
    args = ap.parse_args()

    target = args.target
    if not re.fullmatch(r"parts_[A-Za-z0-9_]+", target) or target == "parts_db":
        raise SystemExit("拒绝：只能对隔离库 parts_* 跑回归，不能是 parts_db")
    if not args.password:
        raise SystemExit("请通过 MYSQL_ROOT_PASSWORD 提供 root 口令")
    if not SEED.is_file():
        raise SystemExit(f"找不到 seed: {SEED}")

    log_dir = Path(args.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    seed_sql = SEED.read_text(encoding="utf-8").replace("parts_db", target)
    env = os.environ.copy()
    env.update({
        "PYTHONIOENCODING": "utf-8",
        "DB_HOST": args.host, "DB_PORT": str(args.port),
        "DB_USER": "app_user", "DB_PASSWORD": "app_local_demo",
        "DB_NAME": target,
    })

    summary = []
    for name, rel, expected in SUITES:
        print(f"\n===== {name} (期望 {expected} 项) =====", flush=True)
        seed_proc = run_mysql(args.mysql, args.host, args.port, args.user,
                              args.password, target, seed_sql)
        (log_dir / f"{name}.seed.log").write_text(
            seed_proc.stdout or "", encoding="utf-8")
        if seed_proc.returncode != 0:
            (log_dir / f"{name}.log").write_text(
                seed_proc.stdout or "", encoding="utf-8")
            raise SystemExit(f"{name}: seed 失败，exit={seed_proc.returncode}")

        started = datetime.now().isoformat(timespec="seconds")
        proc = subprocess.run(
            [sys.executable, str(ROOT / rel), args.base_url],
            cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace",
        )
        (log_dir / f"{name}.log").write_text(proc.stdout or "", encoding="utf-8")
        tail = "\n".join((proc.stdout or "").splitlines()[-12:])
        print(tail, flush=True)

        m = re.search(r"通过\s*(\d+)\s*项?[，,]\s*失败\s*(\d+)\s*项?", proc.stdout or "")
        passed = int(m.group(1)) if m else None
        failed = int(m.group(2)) if m else None
        summary.append({
            "suite": name, "expected": expected, "passed": passed,
            "failed": failed, "exit": proc.returncode,
            "started": started,
            "finished": datetime.now().isoformat(timespec="seconds"),
        })
        if proc.returncode != 0 or failed != 0 or passed != expected:
            print(f"RESULT: {name} 未达到预期", flush=True)
            break

    print("\n===== SUMMARY =====")
    for row in summary:
        print(f"{row['suite']}: passed={row['passed']} failed={row['failed']} "
              f"expected={row['expected']} exit={row['exit']}")
    all_ok = len(summary) == len(SUITES) and all(
        r["passed"] == r["expected"] and r["failed"] == 0 and r["exit"] == 0
        for r in summary)
    print("ALL PASS" if all_ok else "NOT ALL PASS")
    raise SystemExit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
