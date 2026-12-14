# -*- coding: utf-8 -*-
"""阶段 6A：备份 parts_db，恢复到新库并逐表核对。

备份文件不含 CREATE DATABASE / USE，恢复到 parts_restore_check，
绝不会覆盖正式 parts_db。
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = ROOT / "docs" / "stage6a"
BACKUP_DIR = ROOT / "backup" / "stage6a"


def mysql_env(password):
    env = os.environ.copy()
    env["MYSQL_PWD"] = password
    return env


def count_proc(mysql, host, port, user, password, database, sql):
    cmd = [mysql, "--no-defaults", "--protocol=TCP", "-h", host, "-P", str(port),
           "-u", user, "--default-character-set=utf8mb4", "-N", "-B", database]
    p = subprocess.run(cmd, input=sql, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       env=mysql_env(password), text=True, encoding="utf-8")
    if p.returncode != 0:
        raise RuntimeError(p.stderr)
    return p.stdout


def snapshot(conn, database):
    with conn.cursor() as cur:
        cur.execute("""SELECT table_name FROM information_schema.tables
                       WHERE table_schema=%s AND table_type='BASE TABLE'
                       ORDER BY table_name""", (database,))
        tables = [r[0] for r in cur.fetchall()]
        counts = {}
        for t in tables:
            cur.execute(f"SELECT COUNT(*) FROM `{database}`.`{t}`")
            counts[t] = cur.fetchone()[0]
        cur.execute("""SELECT COUNT(*) FROM information_schema.views
                       WHERE table_schema=%s""", (database,))
        views = cur.fetchone()[0]
        cur.execute("""SELECT COUNT(*) FROM information_schema.triggers
                       WHERE trigger_schema=%s""", (database,))
        triggers = cur.fetchone()[0]
        cur.execute("""SELECT COUNT(*) FROM information_schema.routines
                       WHERE routine_schema=%s""", (database,))
        routines = cur.fetchone()[0]
        # 业务合计：库存数量、流水净数量、单据金额
        cur.execute(f"SELECT COALESCE(SUM(quantity),0) FROM `{database}`.part_stock")
        stock_qty = str(cur.fetchone()[0])
        cur.execute(f"SELECT COALESCE(SUM(change_qty),0) FROM `{database}`.stock_log")
        log_net = str(cur.fetchone()[0])
        cur.execute(f"SELECT COALESCE(SUM(total_amount),0) FROM `{database}`.requisition")
        req_amount = str(cur.fetchone()[0])
        cur.execute(f"SELECT COALESCE(SUM(total_amount),0) FROM `{database}`.purchase_order")
        po_amount = str(cur.fetchone()[0])
        # 视图可查询
        cur.execute(f"SELECT COUNT(*) FROM `{database}`.v_consumption_monthly")
        view_rows = cur.fetchone()[0]
    return {
        "tables": len(tables), "table_counts": counts, "views": views,
        "triggers": triggers, "routines": routines,
        "stock_qty_sum": stock_qty, "stock_log_net_sum": log_net,
        "requisition_total_amount": req_amount,
        "purchase_order_total_amount": po_amount,
        "v_consumption_monthly_rows": view_rows,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="parts_db")
    ap.add_argument("--restore", default="parts_restore_check")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=3311)
    ap.add_argument("--user", default="root")
    ap.add_argument("--password", default=os.getenv("MYSQL_ROOT_PASSWORD", ""))
    ap.add_argument("--mysqldump", default=os.getenv(
        "MYSQLDUMP_BIN", r"F:\MySQL\MySQL Server 8.0\bin\mysqldump.exe"))
    ap.add_argument("--mysql", default=os.getenv(
        "MYSQL_BIN", r"F:\MySQL\MySQL Server 8.0\bin\mysql.exe"))
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    ap.add_argument("--backup-dir", default=str(BACKUP_DIR))
    args = ap.parse_args()

    if not args.password:
        raise SystemExit("请通过 MYSQL_ROOT_PASSWORD 提供 root 口令")
    if args.restore == args.source or args.restore == "parts_db":
        raise SystemExit("恢复目标必须是与源库不同的隔离库")
    if not re.fullmatch(r"parts_[A-Za-z0-9_]+", args.restore):
        raise SystemExit("恢复目标必须匹配 parts_*")

    out_dir = Path(args.out_dir)
    backup_dir = Path(args.backup_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dump_path = backup_dir / f"{args.source}-backup-{stamp}.sql"
    latest_path = backup_dir / f"{args.source}-latest.sql"

    cmd = [args.mysqldump, "--no-defaults", "--protocol=TCP",
           "-h", args.host, "-P", str(args.port), "-u", args.user,
           "--default-character-set=utf8mb4", "--single-transaction",
           "--routines", "--triggers", "--events", "--no-create-db",
           "--set-gtid-purged=OFF",
           args.source, f"--result-file={dump_path}"]
    t0 = time.perf_counter()
    dump = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          env=mysql_env(args.password), text=True, encoding="utf-8")
    dump_seconds = round(time.perf_counter() - t0, 3)
    if dump.returncode != 0:
        raise SystemExit(f"备份失败: {dump.stderr}")
    latest_path.write_bytes(dump_path.read_bytes())
    size = dump_path.stat().st_size
    dump_text = dump_path.read_text(encoding="utf-8", errors="replace")
    if re.search(r"(?m)^(?:USE\s+|CREATE\s+DATABASE\b)", dump_text):
        raise SystemExit("拒绝：备份文件中出现了 USE/CREATE DATABASE，不能安全恢复到隔离库")

    conn = pymysql.connect(host=args.host, port=args.port, user=args.user,
                           password=args.password, charset="utf8mb4", autocommit=True)
    before = snapshot(conn, args.source)

    restore_cmd = [args.mysql, "--no-defaults", "--protocol=TCP", "-h", args.host,
                   "-P", str(args.port), "-u", args.user,
                   "--default-character-set=utf8mb4", args.restore]
    create = subprocess.run(
        [args.mysql, "--no-defaults", "--protocol=TCP", "-h", args.host, "-P", str(args.port),
         "-u", args.user, "-e",
         f"DROP DATABASE IF EXISTS `{args.restore}`; CREATE DATABASE `{args.restore}` "
         "DEFAULT CHARACTER SET utf8mb4 DEFAULT COLLATE utf8mb4_general_ci;"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=mysql_env(args.password), text=True, encoding="utf-8")
    if create.returncode != 0:
        raise SystemExit(f"建恢复库失败: {create.stderr}")
    t1 = time.perf_counter()
    with open(dump_path, "rb") as fh:
        restore = subprocess.run(restore_cmd, stdin=fh, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, env=mysql_env(args.password),
                                 text=True, encoding="utf-8", errors="replace")
    restore_seconds = round(time.perf_counter() - t1, 3)
    if restore.returncode != 0:
        raise SystemExit(f"恢复失败: {restore.stderr}")

    after = snapshot(conn, args.restore)
    checks = {
        "table_count_equal": before["tables"] == after["tables"] == 16,
        "table_row_counts_equal": before["table_counts"] == after["table_counts"],
        "view_count_equal": before["views"] == after["views"] == 6,
        "trigger_count_equal": before["triggers"] == after["triggers"] == 6,
        "routine_count_equal": before["routines"] == after["routines"] == 5,
        "stock_total_equal": before["stock_qty_sum"] == after["stock_qty_sum"],
        "stock_log_net_equal": before["stock_log_net_sum"] == after["stock_log_net_sum"],
        "requisition_total_equal": before["requisition_total_amount"] == after["requisition_total_amount"],
        "purchase_total_equal": before["purchase_order_total_amount"] == after["purchase_order_total_amount"],
        "view_query_works": isinstance(after["v_consumption_monthly_rows"], int),
    }
    ok = all(checks.values())
    report = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "source": args.source, "restore": args.restore,
        "dump_file": str(dump_path.relative_to(ROOT)),
        "dump_size_bytes": size, "dump_seconds": dump_seconds,
        "restore_seconds": restore_seconds,
        "checks": checks, "source_snapshot": before, "restore_snapshot": after,
        "ok": ok,
    }
    (out_dir / "backup-restore.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    conn.close()
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
