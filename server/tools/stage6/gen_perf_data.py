# -*- coding: utf-8 -*-
"""阶段 6A：生成接近 spec 规模的性能测试数据，灌入隔离库 parts_perf。

- 只针对 parts_* 隔离库，拒绝 parts_db。
- 使用批量 TSV + LOAD DATA LOCAL INFILE（不是逐条手写 INSERT）。
- 生成器保证：req_item 唯一键、BOM 自引用/重复、stock_log 前后余额链、
  part_stock 与流水净额一致。
- 默认规模：part=15000、part_stock=60000、stock_log=1,000,000、
  req_item=600000、purchase_item=200000、requisition=80000、bom=30000。
  可用 --scale 0.01 先做小规模验证。
"""
import argparse
import json
import math
import os
import random
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUT = Path(r"C:/temp/parts_perf_data")
SUMMARY_DIR = ROOT / "docs" / "stage6a"

DEFAULT_SCALE = 1.0
FULL = {
    "parts": 15000, "suppliers": 500, "supply": 20000, "purchase_order": 40000,
    "bom": 30000, "requisition": 80000, "stock_log": 1000000,
}


def fmt_dt(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def fmt_date(d):
    return d.strftime("%Y-%m-%d")


def ts(iterator):
    return "\n".join("\t".join("\\N" if v is None else str(v) for v in row) for row in iterator)


def write_tsv(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("\t".join(header) + "\n")
        for row in rows:
            f.write("\t".join("\\N" if v is None else str(v) for v in row) + "\n")


def load_local(mysql, host, port, user, password, target, path, table, columns):
    sql = (
        f"LOAD DATA LOCAL INFILE '{path.as_posix()}'\n"
        f"INTO TABLE `{target}`.`{table}`\n"
        "CHARACTER SET utf8mb4\n"
        "FIELDS TERMINATED BY '\\t' LINES TERMINATED BY '\\n'\n"
        f"({', '.join(columns)});\n"
    )
    return sql


def run_mysql(mysql, host, port, user, password, sql, local=True):
    cmd = [mysql, "--no-defaults", "--protocol=TCP", "-h", host, "-P", str(port),
           "-u", user, "--default-character-set=utf8mb4", "--show-warnings"]
    if local:
        cmd.append("--local-infile=1")
    env = os.environ.copy()
    env["MYSQL_PWD"] = password
    p = subprocess.run(cmd, input=sql, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       env=env, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(f"mysql failed ({p.returncode}):\n{p.stdout}\n{p.stderr}")
    return p.stdout + p.stderr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="parts_perf")
    ap.add_argument("--scale", type=float, default=DEFAULT_SCALE)
    ap.add_argument("--seed", type=int, default=20261214)
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--mysql", default=os.getenv("MYSQL_BIN", r"F:\MySQL\MySQL Server 8.0\bin\mysql.exe"))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=3311)
    ap.add_argument("--user", default="root")
    ap.add_argument("--password", default=os.getenv("MYSQL_ROOT_PASSWORD", ""))
    args = ap.parse_args()

    target = args.target
    if not target.startswith("parts_") or target == "parts_db":
        raise SystemExit("拒绝：只能灌入 parts_* 隔离库")
    if not args.password:
        raise SystemExit("请通过 MYSQL_ROOT_PASSWORD 提供 root 口令")
    scale = max(0.005, min(float(args.scale), 2.0))
    rng = random.Random(args.seed)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.tsv"):
        old.unlink()
    for old in out.glob("*.sql"):
        old.unlink()

    n_parts = max(16, int(FULL["parts"] * scale))
    n_suppliers = max(10, int(FULL["suppliers"] * scale))
    n_supply = max(10, int(FULL["supply"] * scale))
    n_po = max(10, int(FULL["purchase_order"] * scale))
    n_bom = max(10, int(FULL["bom"] * scale))
    n_reqs = max(100, int(FULL["requisition"] * scale))
    n_stock_logs = max(1000, int(FULL["stock_log"] * scale))
    issued_end = int(n_reqs * 0.5)
    reversed_end = int(n_reqs * 0.7)
    pending_end = int(n_reqs * 0.9)

    # ---------- 基础表 ----------
    # 类别：10 个一级 + 90 个二级
    cat_rows = []
    for i in range(1, 11):
        cat_rows.append((i, None, f"C{i:02d}", f"一级类别{i:02d}", 1, i, None))
    for idx in range(90):
        cid = 11 + idx
        parent = 1 + idx // 9
        child = idx % 9 + 1
        cat_rows.append((cid, parent, f"C{parent:02d}{child:02d}",
                         f"二级类别{parent:02d}-{child:02d}", 2, idx + 1, None))
    write_tsv(out / "parts_category.tsv",
              ["id", "parent_id", "cat_code", "cat_name", "level", "sort_no", "remark"],
              cat_rows)

    part_rows = []
    for pid in range(1, n_parts + 1):
        cat = rng.randint(11, 100)
        part_rows.append((
            pid, f"P{pid:07d}", f"性能零件{pid:05d}", cat,
            f"规格-{rng.randint(1, 500)}", rng.choice(["个", "件", "米", "套"]),
            round(rng.uniform(10, 300), 2), round(rng.uniform(5, 200), 2),
            1, None,
        ))
    write_tsv(out / "part.tsv",
              ["id", "part_code", "part_name", "category_id", "spec", "unit",
               "safety_stock", "unit_price", "status", "remark"], part_rows)

    supplier_rows = []
    for sid in range(1, n_suppliers + 1):
        supplier_rows.append((
            sid, f"S{sid:05d}", f"性能供应商{sid:04d}", f"联系人{sid}",
            f"1380000{sid:04d}", f"supplier{sid}@example.com",
            rng.randint(1, 5), f"性能路{sid}号", 1, None,
        ))
    write_tsv(out / "supplier.tsv",
              ["id", "supplier_code", "supplier_name", "contact_person", "phone",
               "email", "credit_level", "address", "status", "remark"], supplier_rows)

    supply_rows = []
    seen_supply = set()
    while len(supply_rows) < n_supply:
        sid = rng.randint(1, n_suppliers)
        pid = rng.randint(1, n_parts)
        d = datetime(2024, 1, 1) + timedelta(days=rng.randint(0, 1070))
        key = (sid, pid, d.date())
        if key in seen_supply:
            continue
        seen_supply.add(key)
        supply_rows.append((
            sid, pid, fmt_date(d), round(rng.uniform(5, 200), 2),
            rng.randint(1, 60), round(rng.uniform(1, 500), 2), None,
        ))
    write_tsv(out / "supply.tsv",
              ["supplier_id", "part_id", "effective_date", "supply_price",
               "lead_time_days", "min_order_qty", "remark"], supply_rows)

    # ---------- 采购单 + 采购明细 ----------
    po_lines = []
    poi_rows = []
    po_status_ranges = [
        (0.60, "已到货"), (0.80, "部分到货"), (0.90, "已下单"),
        (0.95, "草稿"), (0.98, "已取消"), (1.00, "已拒收"),
    ]
    for oid in range(1, n_po + 1):
        ratio = (oid - 1) / max(n_po, 1)
        status = next(s for r, s in po_status_ranges if ratio < r)
        supplier_id = rng.randint(1, n_suppliers)
        order_date = datetime(2025, 1, 1) + timedelta(days=rng.randint(0, 700))
        expected = order_date + timedelta(days=rng.randint(1, 30))
        parts = rng.sample(range(1, n_parts + 1), 5)
        total = 0
        for pid in parts:
            qty = rng.randint(1, 100)
            price = round(rng.uniform(5, 200), 2)
            if status == "已到货":
                received = qty
            elif status == "部分到货":
                received = max(0, qty - rng.randint(1, max(1, qty)))
            else:
                received = 0
            poi_rows.append((oid, pid, qty, price, received, None))
            total += qty * price
        reject_reason = "性能数据整单拒收" if status == "已拒收" else None
        rejected_by = 4 if status == "已拒收" else None
        rejected_at = fmt_dt(order_date + timedelta(days=1)) if status == "已拒收" else None
        po_lines.append((
            oid, f"POP{oid:08d}", supplier_id, status, fmt_date(order_date),
            fmt_date(expected), round(total, 2), 4, reject_reason, rejected_by,
            rejected_at, None,
        ))
    write_tsv(out / "purchase_order.tsv",
              ["id", "order_no", "supplier_id", "status", "order_date", "expected_date",
               "total_amount", "created_by", "reject_reason", "rejected_by",
               "rejected_at", "remark"], po_lines)
    write_tsv(out / "purchase_item.tsv",
              ["order_id", "part_id", "quantity", "unit_price", "received_qty", "remark"],
              poi_rows)

    # ---------- BOM ----------
    bom_rows = []
    seen_bom = set()
    while len(bom_rows) < n_bom:
        parent = rng.randint(2, n_parts)
        comp = rng.randint(1, parent - 1)
        if (parent, comp) in seen_bom:
            continue
        seen_bom.add((parent, comp))
        bom_rows.append((parent, comp, rng.randint(1, 1000), None))
    write_tsv(out / "bom.tsv", ["parent_part_id", "component_part_id", "qty", "remark"], bom_rows)

    # ---------- 领用单 + 领用明细 + 流水事件 ----------
    events = defaultdict(list)
    req_item_rows = []
    req_header_rows = []
    req_item_count = 0
    start_apply = datetime(2025, 12, 1)
    end_apply = datetime(2026, 12, 10)
    apply_span = int((end_apply - start_apply).total_seconds())
    for rid in range(1, n_reqs + 1):
        if rid <= issued_end:
            status_group = "issued"
        elif rid <= reversed_end:
            status_group = "reversed"
        elif rid <= pending_end:
            status_group = "pending"
        else:
            status_group = "rejected"
        wh = rng.randint(1, 4)
        apply_time = start_apply + timedelta(seconds=rng.randint(0, apply_span))
        item_count = 7 if rid % 2 else 8
        parts = rng.sample(range(1, n_parts + 1), item_count)
        total = 0
        for pid in parts:
            qty = rng.randint(1, 50)
            price = round(rng.uniform(5, 200), 2)
            total += qty * price
            req_item_rows.append((rid, pid, qty, price, None))
            req_item_count += 1
            if status_group in ("issued", "reversed"):
                issue_time = apply_time + timedelta(hours=1)
                events[(wh, pid)].append((issue_time, "领用出库", -qty, rid, 6))
                if status_group == "reversed":
                    back_time = apply_time + timedelta(hours=3)
                    events[(wh, pid)].append((back_time, "领用退回", qty, rid, 1))
        # 领用单先以「待审核」入库，待明细全部载入后再推进状态，
        # 避免触发 req_item 的“已发料/已驳回单据不能新增明细”守卫。
        # 总金额必须等于明细合计；apply_time 统一留到下面写出。
        req_header_rows.append((
            rid, f"RQP{rid:08d}", wh, 5, f"WO{rid:07d}", f"EQ-{rid % 50:02d}",
            "待审核", fmt_dt(apply_time), None, None, None, None,
            round(total, 2), None,
        ))

    write_tsv(out / "req_item.tsv",
              ["requisition_id", "part_id", "quantity", "unit_price", "remark"],
              req_item_rows)
    write_tsv(out / "requisition.tsv",
              ["id", "req_no", "warehouse_id", "requester_id", "work_order_no",
               "equipment_no", "status", "apply_time", "reviewer_id", "review_time",
               "reverse_by", "reverse_time", "total_amount", "remark"], req_header_rows)

    if len(req_header_rows) != n_reqs:
        raise SystemExit(f"领用单行数异常: {len(req_header_rows)} != {n_reqs}")

    # ---------- 把每对(仓,零件)的流水补齐到指定规模 ----------
    pairs = [(wh, pid) for wh in range(1, 5) for pid in range(1, n_parts + 1)]
    for pair in pairs:
        # 初始入库：覆盖全部出库 + 缓冲，保证任何时点的余额都不为负
        gross = sum(-e[2] for e in events[pair] if e[2] < 0)
        initial = gross + rng.randint(1000, 5000)
        events[pair].append((datetime(2025, 1, 1), "入库", initial, rng.randint(1, n_po), 2))
    total_events = sum(len(v) for v in events.values())
    needed = n_stock_logs - total_events
    if needed < 0:
        raise SystemExit(f"基础流水 {total_events} 已超过目标 {n_stock_logs}，请调大目标或缩小基础数据")

    start_fill = datetime(2025, 1, 2)
    end_fill = datetime(2026, 12, 10)
    fill_span = int((end_fill - start_fill).total_seconds())
    for i in range(needed):
        pair = pairs[i % len(pairs)]
        fill_time = start_fill + timedelta(seconds=rng.randint(0, fill_span))
        events[pair].append((fill_time, "入库", rng.randint(50, 5000), rng.randint(1, n_po), 2))

    # ---------- 写流水 + 库存余额 ----------
    stock_rows = []
    part_stock_rows = []
    for pair in pairs:
        wh, pid = pair
        seq = sorted(events[pair], key=lambda e: e[0])
        before = 0
        last_time = None
        for (log_time, change_type, change, biz_id, operator_id) in seq:
            after = before + change
            if after < 0:
                raise SystemExit(f"负库存: wh={wh} part={pid} time={log_time} before={before} change={change}")
            stock_rows.append((
                pid, wh, change_type, change, before, after,
                "purchase" if change_type == "入库" else "requisition",
                biz_id, operator_id, fmt_dt(log_time), None,
            ))
            before = after
            last_time = log_time
        part_stock_rows.append((wh, pid, before, fmt_dt(last_time)))

    write_tsv(out / "stock_log.tsv",
              ["part_id", "warehouse_id", "change_type", "change_qty", "before_qty",
               "after_qty", "biz_type", "biz_id", "operator_id", "log_time", "remark"],
              stock_rows)
    write_tsv(out / "part_stock.tsv",
              ["warehouse_id", "part_id", "quantity", "updated_at"], part_stock_rows)

    if len(stock_rows) != n_stock_logs:
        raise SystemExit(f"stock_log 行数 {len(stock_rows)} != 目标 {n_stock_logs}")
    if req_item_count != sum(1 for _ in req_item_rows):
        raise SystemExit("req_item 计数异常")

    # ---------- 先复制系统表；其余走 LOAD DATA ----------
    conn = pymysql.connect(host=args.host, port=args.port, user=args.user,
                           password=args.password, charset="utf8mb4", autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SET GLOBAL local_infile=1")
        cur.execute("SET FOREIGN_KEY_CHECKS=0")
        for t in ("sys_role", "sys_user", "warehouse"):
            cur.execute(f"TRUNCATE TABLE `{target}`.`{t}`")
            cur.execute(f"INSERT INTO `{target}`.`{t}` SELECT * FROM `parts_db`.`{t}`")
        cur.execute("SET FOREIGN_KEY_CHECKS=1")
    conn.close()

    # ---------- LOAD DATA ----------
    loads = []
    common = ["SET NAMES utf8mb4;", f"USE `{target}`;", "SET foreign_key_checks=0;",
              "SET unique_checks=0;"]
    definitions = [
        ("parts_category", "parts_category",
         ["id", "parent_id", "cat_code", "cat_name", "level", "sort_no", "remark"]),
        ("part", "part",
         ["id", "part_code", "part_name", "category_id", "spec", "unit", "safety_stock",
          "unit_price", "status", "remark"]),
        ("supplier", "supplier",
         ["id", "supplier_code", "supplier_name", "contact_person", "phone", "email",
          "credit_level", "address", "status", "remark"]),
        ("supply", "supply",
         ["supplier_id", "part_id", "effective_date", "supply_price", "lead_time_days",
          "min_order_qty", "remark"]),
        ("purchase_order", "purchase_order",
         ["id", "order_no", "supplier_id", "status", "order_date", "expected_date",
          "total_amount", "created_by", "reject_reason", "rejected_by", "rejected_at", "remark"]),
        ("purchase_item", "purchase_item",
         ["order_id", "part_id", "quantity", "unit_price", "received_qty", "remark"]),
        ("bom", "bom", ["parent_part_id", "component_part_id", "qty", "remark"]),
        ("requisition", "requisition",
         ["id", "req_no", "warehouse_id", "requester_id", "work_order_no", "equipment_no",
          "status", "apply_time", "reviewer_id", "review_time", "reverse_by", "reverse_time",
          "total_amount", "remark"]),
        ("req_item", "req_item",
         ["requisition_id", "part_id", "quantity", "unit_price", "remark"]),
        ("part_stock", "part_stock",
         ["warehouse_id", "part_id", "quantity", "updated_at"]),
        ("stock_log", "stock_log",
         ["part_id", "warehouse_id", "change_type", "change_qty", "before_qty", "after_qty",
          "biz_type", "biz_id", "operator_id", "log_time", "remark"]),
    ]
    # parts_category.tsv 的第一行是表头，LOAD 时跳过；其余文件同样都带表头。
    for table, base, columns in definitions:
        path = out / f"{base}.tsv"
        q = load_local(args.mysql, args.host, args.port, args.user, args.password,
                       target, path, table, columns)
        # 跳过首行表头
        q = q.replace("LINES TERMINATED BY '\\n'\n(", "LINES TERMINATED BY '\\n' IGNORE 1 LINES\n(")
        loads.append(q)
    load_sql = "\n".join(common + loads +
                         ["SET unique_checks=1;", "SET foreign_key_checks=1;", "COMMIT;"])
    (out / "load_all.sql").write_text(load_sql, encoding="utf-8")

    t0 = time.perf_counter()
    load_out = run_mysql(args.mysql, args.host, args.port, args.user, args.password,
                         load_sql, local=True)
    load_seconds = round(time.perf_counter() - t0, 3)
    (out / "load_all.out").write_text(load_out, encoding="utf-8")

    # ---------- 推进领用单状态（明细已全部载入） ----------
    conn = pymysql.connect(host=args.host, port=args.port, user=args.user,
                           password=args.password, charset="utf8mb4", autocommit=True)
    with conn.cursor() as cur:
        # 1) 已发料 + 已冲销（先都进已发料）
        if reversed_end > 0:
            cur.execute(f"""
                UPDATE `{target}`.requisition
                SET reviewer_id=6,
                    review_time=DATE_ADD(apply_time, INTERVAL 1 HOUR),
                    status='已发料'
                WHERE id >= 1 AND id <= %s
            """, (reversed_end,))
        # 2) 已驳回
        if n_reqs > pending_end:
            cur.execute(f"""
                UPDATE `{target}`.requisition
                SET reviewer_id=6,
                    review_time=DATE_ADD(apply_time, INTERVAL 1 HOUR),
                    status='已驳回'
                WHERE id > %s AND id <= %s
            """, (pending_end, n_reqs))
        # 3) 已冲销：从已发料推进到已冲销
        if reversed_end > issued_end:
            cur.execute(f"""
                UPDATE `{target}`.requisition
                SET status='已冲销', reverse_by=1,
                    reverse_time=DATE_ADD(review_time, INTERVAL 2 HOUR)
                WHERE id > %s AND id <= %s
            """, (issued_end, reversed_end))
        # 人为让 5% 的零件安全库存高于其所有仓库存，确保低库存预警场景非空。
        cur.execute(f"""
            UPDATE `{target}`.part p
            JOIN (
                SELECT part_id, MAX(quantity) mx
                FROM `{target}`.part_stock GROUP BY part_id
            ) s ON s.part_id = p.id
            SET p.safety_stock = s.mx + 100
            WHERE p.id % 20 = 0
        """)
        cur.execute("ANALYZE TABLE " + ", ".join(f"`{target}`.`{t}`" for t in [
            "sys_role", "sys_user", "warehouse", "parts_category", "part", "part_stock",
            "supplier", "supply", "purchase_order", "purchase_item", "bom",
            "requisition", "req_item", "stock_log", "ai_request_log", "ai_suggestion",
        ]))
    conn.close()

    # ---------- 校验 ----------
    # 注：低库存场景已在上面通过 safety_stock 调整构造，避免全库库存都高于安全线。
    conn = pymysql.connect(host=args.host, port=args.port, user=args.user,
                           password=args.password, charset="utf8mb4", autocommit=True)
    checks = {}
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT table_name, table_rows FROM information_schema.tables
            WHERE table_schema=%s AND table_type='BASE TABLE'
        """, (target,))
        approx = {r[0]: int(r[1] or 0) for r in cur.fetchall()}
        cur.execute(f"SELECT COUNT(*) FROM `{target}`.stock_log")
        checks["stock_log_rows"] = cur.fetchone()[0]
        cur.execute(f"SELECT COUNT(*) FROM `{target}`.req_item")
        checks["req_item_rows"] = cur.fetchone()[0]
        cur.execute(f"SELECT COUNT(*) FROM `{target}`.requisition")
        checks["requisition_rows"] = cur.fetchone()[0]
        cur.execute(f"SELECT COUNT(*) FROM `{target}`.purchase_item")
        checks["purchase_item_rows"] = cur.fetchone()[0]
        cur.execute(f"SELECT COUNT(*) FROM `{target}`.part_stock")
        checks["part_stock_rows"] = cur.fetchone()[0]
        cur.execute(f"SELECT COUNT(*) FROM `{target}`.part")
        checks["part_rows"] = cur.fetchone()[0]
        cur.execute(f"SELECT COUNT(*) FROM `{target}`.bom")
        checks["bom_rows"] = cur.fetchone()[0]
        cur.execute(f"SELECT COUNT(*) FROM `{target}`.supply")
        checks["supply_rows"] = cur.fetchone()[0]
        cur.execute(f"SELECT COUNT(*) FROM `{target}`.stock_log "
                    "WHERE after_qty <> before_qty + change_qty OR before_qty < 0 OR after_qty < 0")
        checks["bad_ledger_rows"] = cur.fetchone()[0]
        cur.execute(f"""
            SELECT COUNT(*) FROM `{target}`.part_stock ps
            JOIN (
                SELECT part_id, warehouse_id, SUM(change_qty) s
                FROM `{target}`.stock_log GROUP BY part_id, warehouse_id
            ) l ON l.part_id=ps.part_id AND l.warehouse_id=ps.warehouse_id
            WHERE ps.quantity <> l.s
        """)
        checks["stock_vs_ledger_mismatch"] = cur.fetchone()[0]
        cur.execute(f"SELECT status, COUNT(*) FROM `{target}`.requisition GROUP BY status")
        checks["requisition_status_counts"] = {r[0]: r[1] for r in cur.fetchall()}
        cur.execute(f"SELECT COUNT(*) FROM `{target}`.v_consumption_monthly")
        checks["monthly_view_rows"] = cur.fetchone()[0]
        # 关键外键孤儿检查
        orphan_sqls = {
            "part_category_orphan": f"SELECT COUNT(*) FROM `{target}`.part p LEFT JOIN `{target}`.parts_category c ON c.id=p.category_id WHERE c.id IS NULL",
            "supply_part_orphan": f"SELECT COUNT(*) FROM `{target}`.supply s LEFT JOIN `{target}`.part p ON p.id=s.part_id WHERE p.id IS NULL",
            "purchase_item_order_orphan": f"SELECT COUNT(*) FROM `{target}`.purchase_item i LEFT JOIN `{target}`.purchase_order o ON o.id=i.order_id WHERE o.id IS NULL",
            "bom_part_orphan": f"SELECT COUNT(*) FROM `{target}`.bom b LEFT JOIN `{target}`.part p ON p.id=b.parent_part_id LEFT JOIN `{target}`.part q ON q.id=b.component_part_id WHERE p.id IS NULL OR q.id IS NULL",
            "req_item_req_orphan": f"SELECT COUNT(*) FROM `{target}`.req_item i LEFT JOIN `{target}`.requisition r ON r.id=i.requisition_id WHERE r.id IS NULL",
            "stock_log_part_orphan": f"SELECT COUNT(*) FROM `{target}`.stock_log l LEFT JOIN `{target}`.part p ON p.id=l.part_id LEFT JOIN `{target}`.warehouse w ON w.id=l.warehouse_id WHERE p.id IS NULL OR w.id IS NULL",
        }
        for k, sql in orphan_sqls.items():
            cur.execute(sql)
            checks[k] = cur.fetchone()[0]
    conn.close()

    expected = {
        "stock_log_rows": n_stock_logs,
        "req_item_rows": req_item_count,
        "requisition_rows": n_reqs,
        "purchase_item_rows": n_po * 5,
        "part_stock_rows": 4 * n_parts,
        "part_rows": n_parts,
        "bom_rows": n_bom,
        "supply_rows": n_supply,
    }
    checks["expected"] = expected
    checks["ok"] = (
        all(checks[k] == v for k, v in expected.items())
        and checks["bad_ledger_rows"] == 0
        and checks["stock_vs_ledger_mismatch"] == 0
        and all(checks[k] == 0 for k in orphan_sqls)
    )

    summary = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "target": target, "scale": scale, "seed": args.seed,
        "load_seconds": load_seconds, "checks": checks,
        "files": {p.name: p.stat().st_size for p in sorted(out.glob("*.tsv"))},
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
    (SUMMARY_DIR / "perf-data-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    raise SystemExit(0 if checks["ok"] else 1)


if __name__ == "__main__":
    main()
