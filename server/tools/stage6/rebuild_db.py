# -*- coding: utf-8 -*-
"""阶段 6A：在隔离库中按 01→07 完整重建 schema/objects/seed。

只允许目标库名以 parts_ 开头且不是 parts_db，防止误删正式演示库。
执行 06_grant.sql 时会把其中的 parts_db 一并替换为隔离库名，
因此 app_user 会获得隔离库授权，而正式库授权保持不变。

用法：
    $env:MYSQL_ROOT_PASSWORD='...'
    .venv\\Scripts\\python.exe server\\tools\\stage6\\rebuild_db.py --target parts_regress
"""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SQL_FILES = [
    ROOT / "db" / "schema" / "01_schema.sql",
    ROOT / "db" / "objects" / "02_index.sql",
    ROOT / "db" / "objects" / "03_view.sql",
    ROOT / "db" / "objects" / "04_trigger.sql",
    ROOT / "db" / "objects" / "05_procedure.sql",
    ROOT / "db" / "objects" / "06_grant.sql",
    ROOT / "db" / "seed" / "07_seed.sql",
]


def run_mysql(mysql, host, port, user, password, stdin, database=None):
    cmd = [
        mysql, "--no-defaults", "--protocol=TCP",
        "-h", host, "-P", str(port), "-u", user,
        "--default-character-set=utf8mb4", "--show-warnings",
    ]
    if database:
        cmd.append(database)
    env = os.environ.copy()
    env["MYSQL_PWD"] = password
    proc = subprocess.run(
        cmd, input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=env, text=True, encoding="utf-8", errors="replace",
    )
    if proc.stdout.strip():
        print(proc.stdout.strip())
    if proc.stderr.strip():
        print(proc.stderr.strip(), file=sys.stderr)
    if proc.returncode != 0:
        raise SystemExit(f"mysql failed (exit {proc.returncode})")
    return proc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", required=True)
    ap.add_argument("--mysql", default=os.getenv(
        "MYSQL_BIN", r"F:\MySQL\MySQL Server 8.0\bin\mysql.exe"))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=3311)
    ap.add_argument("--user", default="root")
    ap.add_argument("--password", default=os.getenv("MYSQL_ROOT_PASSWORD", ""))
    ap.add_argument("--skip-seed", action="store_true")
    args = ap.parse_args()

    target = args.target.strip()
    if not re.fullmatch(r"parts_[A-Za-z0-9_]+", target) or target == "parts_db":
        raise SystemExit("拒绝：目标库必须匹配 parts_[A-Za-z0-9_]+ 且不能是 parts_db")
    if not args.password:
        raise SystemExit("请通过 MYSQL_ROOT_PASSWORD 提供 root 口令")

    mysql = args.mysql
    if not Path(mysql).is_file():
        raise SystemExit(f"找不到 mysql.exe: {mysql}")

    # 只删除隔离库；正式 parts_db 永远不会进入这里。
    run_mysql(mysql, args.host, args.port, args.user, args.password,
              f"DROP DATABASE IF EXISTS `{target}`;\n")

    files = SQL_FILES[:-1] if args.skip_seed else SQL_FILES
    for path in files:
        if not path.is_file():
            raise SystemExit(f"找不到脚本: {path}")
        sql = path.read_text(encoding="utf-8")
        sql = sql.replace("parts_db", target)
        print(f"\n=== {path.relative_to(ROOT)} → {target} ===")
        run_mysql(mysql, args.host, args.port, args.user, args.password, sql)

    print("\n=== 重建完成，核对对象数量 ===")
    run_mysql(
        mysql, args.host, args.port, args.user, args.password,
        f"""
        SELECT 'tables' AS kind, COUNT(*) AS n FROM information_schema.tables
          WHERE table_schema='{target}' AND table_type='BASE TABLE'
        UNION ALL SELECT 'views', COUNT(*) FROM information_schema.views WHERE table_schema='{target}'
        UNION ALL SELECT 'routines', COUNT(*) FROM information_schema.routines WHERE routine_schema='{target}'
        UNION ALL SELECT 'triggers', COUNT(*) FROM information_schema.triggers WHERE trigger_schema='{target}';
        """,
    )


if __name__ == "__main__":
    main()
