# -*- coding: utf-8 -*-
"""阶段 6A：慢查询日志与行锁等待实测。"""
import argparse
import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs" / "stage6a" / "slow-lock.json"

QUERIES = {
    "q2_low_stock": """SELECT part_code, part_name, wh_name, quantity, safety_stock,
        (safety_stock - quantity) AS gap
        FROM v_part_stock WHERE below_safety=1 AND warehouse_id IN (1,2,4)
        ORDER BY gap DESC LIMIT 50""",
    "q3_slow_moving": """SELECT part_code, part_name, wh_name, quantity, no_move_days,
        last_move_time, stock_amount FROM v_stock_slow
        WHERE quantity>0 AND (no_move_days>=90 OR last_move_time IS NULL)
          AND warehouse_id IN (1,2,4)
        ORDER BY stock_amount DESC LIMIT 50""",
    "q4_monthly_consumption": """SELECT v.part_code, v.part_name, v.unit, v.qty, v.amount,
        p.category_id, c.cat_name FROM v_consumption_monthly v
        JOIN part p ON p.id=v.part_id JOIN parts_category c ON c.id=p.category_id
        WHERE v.ym='2026-11' ORDER BY v.qty DESC""",
    "q5_recent_stock_log": """SELECT DATE_FORMAT(l.log_time,'%m-%d %H:%i') AS t,
        l.warehouse_id, p.part_code, p.part_name, l.change_type, l.change_qty,
        l.after_qty, IFNULL(u.real_name,'系统') AS operator
        FROM stock_log l JOIN part p ON p.id=l.part_id
        LEFT JOIN sys_user u ON u.id=l.operator_id
        WHERE l.warehouse_id IN (1,2,4)
        ORDER BY l.log_time DESC, l.id DESC LIMIT 6""",
}


def connect(args, autocommit=True):
    return pymysql.connect(host=args.host, port=args.port, user=args.user,
                           password=args.password, database=args.target,
                           charset="utf8mb4", autocommit=autocommit)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="parts_perf")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=3311)
    ap.add_argument("--user", default="root")
    ap.add_argument("--password", default=os.getenv("MYSQL_ROOT_PASSWORD", ""))
    args = ap.parse_args()
    if args.target == "parts_db" or not args.target.startswith("parts_"):
        raise SystemExit("只能测隔离库 parts_*")
    if not args.password:
        raise SystemExit("请通过 MYSQL_ROOT_PASSWORD 提供 root 口令")

    conn = connect(args)
    with conn.cursor() as cur:
        cur.execute("SELECT @@slow_query_log, @@long_query_time, @@log_output, @@slow_query_log_file")
        original = cur.fetchone()
        cur.execute("SELECT @@performance_schema")
        perf_schema = cur.fetchone()[0]

    slow_rows = []
    lock_result = {}
    t0 = datetime.now()
    try:
        with conn.cursor() as cur:
            cur.execute("SET GLOBAL slow_query_log=OFF")
            cur.execute("SET GLOBAL log_output='TABLE'")
            cur.execute("TRUNCATE TABLE mysql.slow_log")
            cur.execute("SET GLOBAL long_query_time=0.2")
            cur.execute("SET SESSION long_query_time=0.2")
            cur.execute("SET GLOBAL slow_query_log=ON")
        # 依次执行，每一条都应超过 0.2s，进入 mysql.slow_log
        with conn.cursor() as cur:
            for name, sql in QUERIES.items():
                ts = time.perf_counter()
                cur.execute(sql)
                cur.fetchall()
                print(f"{name}: {round((time.perf_counter()-ts)*1000,1)} ms", flush=True)
        with conn.cursor() as cur:
            cur.execute("""SELECT start_time, query_time, lock_time, rows_sent, rows_examined,
                                  db, LEFT(sql_text, 500)
                           FROM mysql.slow_log
                           WHERE db=%s AND start_time >= %s
                           ORDER BY start_time DESC LIMIT 20""",
                        (args.target, t0))
            for row in cur.fetchall():
                qtime = row[1].total_seconds() if hasattr(row[1], "total_seconds") else float(row[1])
                ltime = row[2].total_seconds() if hasattr(row[2], "total_seconds") else float(row[2])
                sql_text = row[6].decode("utf-8", "replace") if isinstance(row[6], bytes) else row[6]
                slow_rows.append({
                    "start_time": str(row[0]), "query_time_s": qtime,
                    "lock_time_s": ltime, "rows_sent": int(row[3]),
                    "rows_examined": int(row[4]), "db": row[5], "sql": sql_text,
                })
    finally:
        with conn.cursor() as cur:
            cur.execute("SET GLOBAL slow_query_log=OFF")
            cur.execute("SET GLOBAL long_query_time=%s", (float(original[1]),))
            cur.execute("SET GLOBAL log_output=%s", (original[2],))
            # 把测试期间产生的慢日志留在表里供检查，随后清空，避免影响后续；
            # 先复制到 JSON 已在上方完成。
        try:
            with conn.cursor() as cur:
                cur.execute("TRUNCATE TABLE mysql.slow_log")
        except Exception:
            pass

    # ---------- 行锁等待 ----------
    # 选一条固定库存行；一个会话先 FOR UPDATE 持有 3 秒，第二个会话等待它释放。
    holder_ready = threading.Event()
    waiter_started = threading.Event()
    wait_elapsed = {"ms": None, "error": None}
    holder_result = {}

    def holder_work():
        c = connect(args, autocommit=False)
        try:
            with c.cursor() as cur:
                cur.execute("SELECT quantity FROM part_stock WHERE warehouse_id=2 AND part_id=1 FOR UPDATE")
                holder_result["qty"] = str(cur.fetchone()[0])
            holder_ready.set()
            time.sleep(3.0)
            c.rollback()
        finally:
            c.close()

    def waiter_work():
        waiter_started.wait()
        c = connect(args, autocommit=False)
        try:
            with c.cursor() as cur:
                t1 = time.perf_counter()
                cur.execute("SELECT quantity FROM part_stock WHERE warehouse_id=2 AND part_id=1 FOR UPDATE")
                cur.fetchone()
                wait_elapsed["ms"] = round((time.perf_counter() - t1) * 1000.0, 1)
            c.rollback()
        except Exception as e:
            wait_elapsed["error"] = str(e)
        finally:
            c.close()

    h = threading.Thread(target=holder_work, daemon=True)
    w = threading.Thread(target=waiter_work, daemon=True)
    h.start()
    holder_ready.wait(5)
    w.start()
    waiter_started.set()
    time.sleep(0.6)
    during = {}
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM performance_schema.data_lock_waits")
            during["data_lock_waits"] = int(cur.fetchone()[0])
            cur.execute("SELECT COUNT(*) FROM performance_schema.data_locks")
            during["data_locks"] = int(cur.fetchone()[0])
            cur.execute("SHOW ENGINE INNODB STATUS")
            status = cur.fetchone()[2]
            during["innodb_lock_wait_mentioned"] = ("LOCK WAIT" in status)
    except Exception as e:
        during["error"] = str(e)
    h.join(10)
    w.join(10)

    result = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "target": args.target,
        "slow_query_log": {
            "original": {
                "slow_query_log": original[0], "long_query_time": original[1],
                "log_output": original[2], "slow_query_log_file": original[3],
                "performance_schema": perf_schema,
            },
            "threshold_s": 0.2,
            "entries": slow_rows,
        },
        "row_lock_wait": {
            "row": {"warehouse_id": 2, "part_id": 1},
            "holder_seconds": 3.0,
            "waiter_wait_ms": wait_elapsed["ms"],
            "waiter_error": wait_elapsed["error"],
            "during_wait": during,
            "holder_qty": holder_result.get("qty"),
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    conn.close()


if __name__ == "__main__":
    main()
