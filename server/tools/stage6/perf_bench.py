# -*- coding: utf-8 -*-
"""阶段 6A：在 parts_perf 上执行核心查询性能基准。

内容：
1. Q1–Q7 的 EXPLAIN ANALYZE 与多次计时（P50/P95）；
2. Q3 删除 idx_log_part_wh_time、Q4 删除 idx_log_biz 的前后对比；
3. Q5 加 FORCE INDEX(idx_log_time) 的优化探针；
4. 把原始计划、耗时和统计写入 docs/stage6a/perf-benchmark.json。

只操作 parts_perf，绝不进入 parts_db。
"""
import argparse
import json
import math
import os
import time
from datetime import datetime
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs" / "stage6a"

QUERIES = {
    "q1_stock_list": (
        "库存列表（仓库+编码前缀，limit 300）",
        """SELECT part_id, part_code, part_name, wh_code, wh_name, warehouse_id, quantity,
                  safety_stock, below_safety, unit, cat_name
           FROM v_part_stock
           WHERE warehouse_id = 2 AND part_code LIKE 'P00012%'
           ORDER BY part_code, wh_code LIMIT 300""", 10),
    "q2_low_stock": (
        "低安全库存预警（limit 50）",
        """SELECT part_code, part_name, wh_name, quantity, safety_stock,
                  (safety_stock - quantity) AS gap
           FROM v_part_stock
           WHERE below_safety = 1 AND warehouse_id IN (1,2,4)
           ORDER BY gap DESC LIMIT 50""", 10),
    "q3_slow_moving": (
        "呆滞预警 v_stock_slow（limit 50）",
        """SELECT part_code, part_name, wh_name, quantity, no_move_days, last_move_time,
                  stock_amount
           FROM v_stock_slow
           WHERE quantity > 0 AND (no_move_days >= 90 OR last_move_time IS NULL)
             AND warehouse_id IN (1,2,4)
           ORDER BY stock_amount DESC LIMIT 50""", 10),
    "q4_monthly_consumption": (
        "月度消耗报表（2026-11，全部明细）",
        """SELECT v.part_code, v.part_name, v.unit, v.qty, v.amount,
                  p.category_id, c.cat_name
           FROM v_consumption_monthly v
           JOIN part p ON p.id = v.part_id
           JOIN parts_category c ON c.id = p.category_id
           WHERE v.ym = '2026-11'
           ORDER BY v.qty DESC""", 5),
    "q5_recent_stock_log": (
        "仪表盘最近库存流水（limit 6）",
        """SELECT DATE_FORMAT(l.log_time,'%m-%d %H:%i') AS t, l.warehouse_id,
                  p.part_code, p.part_name, l.change_type, l.change_qty, l.after_qty,
                  IFNULL(u.real_name,'系统') AS operator
           FROM stock_log l
           JOIN part p ON p.id = l.part_id
           LEFT JOIN sys_user u ON u.id = l.operator_id
           WHERE l.warehouse_id IN (1,2,4)
           ORDER BY l.log_time DESC, l.id DESC LIMIT 6""", 10),
    "q6_latest_quotes": (
        "某供应商最新报价 v_supply_latest",
        """SELECT supplier_id, part_id, effective_date, supply_price,
                  lead_time_days, min_order_qty
           FROM v_supply_latest WHERE supplier_id = 5""", 10),
    "q7_stock_value": (
        "库存资金按类别汇总 v_stock_value",
        """SELECT cat_id, cat_name, qty, amount FROM v_stock_value ORDER BY amount DESC""", 10),
}

Q5_FORCE = """SELECT DATE_FORMAT(l.log_time,'%m-%d %H:%i') AS t, l.warehouse_id,
                     p.part_code, p.part_name, l.change_type, l.change_qty, l.after_qty,
                     IFNULL(u.real_name,'系统') AS operator
              FROM stock_log l FORCE INDEX (idx_log_time)
              JOIN part p ON p.id = l.part_id
              LEFT JOIN sys_user u ON u.id = l.operator_id
              WHERE l.warehouse_id IN (1,2,4)
              ORDER BY l.log_time DESC, l.id DESC LIMIT 6"""


def percentile(values, p):
    s = sorted(values)
    if not s:
        return None
    idx = min(len(s) - 1, max(0, math.ceil(p / 100.0 * len(s)) - 1))
    return s[idx]


def stats(times_ms):
    if not times_ms:
        return {}
    return {
        "n": len(times_ms),
        "min_ms": round(min(times_ms), 3),
        "avg_ms": round(sum(times_ms) / len(times_ms), 3),
        "p50_ms": round(percentile(times_ms, 50), 3),
        "p95_ms": round(percentile(times_ms, 95), 3),
        "max_ms": round(max(times_ms), 3),
    }


def explain(conn, sql):
    with conn.cursor() as cur:
        cur.execute("EXPLAIN ANALYZE " + sql)
        rows = cur.fetchall()
    return "\n".join(str(r[0]) for r in rows)


def measure(conn, sql, iterations):
    times, row_count = [], None
    with conn.cursor() as cur:
        # warm-up
        cur.execute(sql)
        cur.fetchall()
        for _ in range(iterations):
            t0 = time.perf_counter()
            cur.execute(sql)
            rows = cur.fetchall()
            times.append((time.perf_counter() - t0) * 1000.0)
            row_count = len(rows)
    return {
        "explain_analyze": explain(conn, sql),
        "times_ms": [round(t, 3) for t in times],
        "stats": stats(times),
        "rows_returned": row_count,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="parts_perf")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=3311)
    ap.add_argument("--user", default="root")
    ap.add_argument("--password", default=os.getenv("MYSQL_ROOT_PASSWORD", ""))
    ap.add_argument("--out", default=str(OUT / "perf-benchmark.json"))
    args = ap.parse_args()

    if args.target == "parts_db" or not args.target.startswith("parts_"):
        raise SystemExit("性能测试只能针对隔离库 parts_*")
    if not args.password:
        raise SystemExit("请通过 MYSQL_ROOT_PASSWORD 提供 root 口令")

    conn = pymysql.connect(host=args.host, port=args.port, user=args.user,
                           password=args.password, database=args.target,
                           charset="utf8mb4", autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SET SESSION MAX_EXECUTION_TIME=120000")
        cur.execute("SET SESSION optimizer_switch='use_invisible_indexes=off'")

    report = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "target": args.target,
        "environment": {
            "mysql": None, "innodb_buffer_pool_size": None,
            "note": "warm cache, single connection, local MySQL 3311",
        },
        "queries": {},
        "index_comparisons": {},
    }
    with conn.cursor() as cur:
        cur.execute("SELECT VERSION(), @@innodb_buffer_pool_size")
        report["environment"]["mysql"], report["environment"]["innodb_buffer_pool_size"] = cur.fetchone()

    for key, (name, sql, iterations) in QUERIES.items():
        print(f"=== {key} {name} ===", flush=True)
        result = measure(conn, sql, iterations)
        report["queries"][key] = {"name": name, "sql": sql, "iterations": iterations, **result}
        print(json.dumps(result["stats"], ensure_ascii=False), flush=True)

    def with_index_dropped(label, table, index, sql, iterations=5):
        print(f"=== {label}: DROP INDEX {table}.{index} ===", flush=True)
        try:
            with conn.cursor() as cur:
                cur.execute(f"ALTER TABLE `{args.target}`.`{table}` DROP INDEX `{index}`")
            result = measure(conn, sql, iterations)
            return result
        finally:
            print(f"--- restore index {table}.{index} ---", flush=True)
            with conn.cursor() as cur:
                if index == "idx_log_part_wh_time":
                    cur.execute(f"ALTER TABLE `{args.target}`.`stock_log` ADD INDEX `{index}` (part_id, warehouse_id, log_time)")
                elif index == "idx_log_biz":
                    cur.execute(f"ALTER TABLE `{args.target}`.`stock_log` ADD INDEX `{index}` (biz_type, biz_id)")
                cur.execute(f"ANALYZE TABLE `{args.target}`.`stock_log`")

    # q3: 删掉被相关子查询使用的 idx_log_part_wh_time
    q3_sql = QUERIES["q3_slow_moving"][1]
    report["index_comparisons"]["q3_without_idx_log_part_wh_time"] = with_index_dropped(
        "q3", "stock_log", "idx_log_part_wh_time", q3_sql, iterations=10)
    # q4: 删掉被视图连接使用的 idx_log_biz
    q4_sql = QUERIES["q4_monthly_consumption"][1]
    report["index_comparisons"]["q4_without_idx_log_biz"] = with_index_dropped(
        "q4", "stock_log", "idx_log_biz", q4_sql, iterations=3)

    # q5 强制索引探针
    print("=== q5 FORCE INDEX(idx_log_time) ===", flush=True)
    report["index_comparisons"]["q5_force_idx_log_time"] = measure(conn, Q5_FORCE, 10)

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    # 确认被临时删掉的索引都恢复了
    with conn.cursor() as cur:
        cur.execute("""SELECT index_name FROM information_schema.statistics
                       WHERE table_schema=%s AND table_name='stock_log'
                         AND index_name IN ('idx_log_part_wh_time','idx_log_biz')""", (args.target,))
        present = sorted({r[0] for r in cur.fetchall()})
    report["restored_indexes"] = present
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("restored:", present)
    conn.close()


if __name__ == "__main__":
    main()
