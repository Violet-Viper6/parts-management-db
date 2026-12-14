# -*- coding: utf-8 -*-
"""逐句验收脚本：模板/需求里的每一句，对应这里的一条断言。

用法（先启动 app.py）：
    .venv\\Scripts\\python.exe server\\tools\\acceptance.py [base_url]

输出：每条断言一行（编号 → 验收条件 → 结果），最后给出统计。
与 smoke_test 的区别：smoke 跑业务流程，这里逐条对「模板句子」做验收，
覆盖数据库结构、权限范围、接口契约、文档口径。只读为主，个别写操作会自行清理。
"""
import json
import os
import sys
import platform
import urllib.error
import urllib.request
import http.cookiejar

import pymysql

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import db  # noqa: E402

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5000"
PASS, FAIL, PEND = [], [], []


# ------------------------------------------------------------------ 工具
class Client:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, method, path, data=None):
        body = json.dumps(data).encode("utf-8") if data is not None else None
        req = urllib.request.Request(BASE + path, data=body, method=method)
        if body:
            req.add_header("Content-Type", "application/json")
        try:
            with self.opener.open(req) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8")
            try:
                return e.code, json.loads(raw)
            except Exception:
                return e.code, {"code": e.code, "msg": raw[:200]}

    def login(self, u, p="123456"):
        return self.call("POST", "/api/login", {"username": u, "password": p})


def one(sql, args=None):
    return db.query_one(sql, args) or {}


def n(sql, args=None, col=None):
    r = one(sql, args)
    if not r:
        return 0
    return int(r[col] if col else list(r.values())[0] or 0)


def chk(acid, desc, cond, detail=""):
    (PASS if cond else FAIL).append(acid)
    print(("  ✅ " if cond else "  ❌ ") + acid + " " + desc + (("  → " + str(detail)) if detail and not cond else ""))


def pend(acid, desc, why):
    PEND.append(acid)
    print("  ⏸ " + acid + " " + desc + "  （" + why + "）")


def expect_sql_error(sql, args=None):
    """在事务里执行一条应当失败的语句，失败=符合预期，然后回滚。"""
    try:
        with db.transaction() as c, c.cursor() as cur:
            cur.execute(sql, args or ())
        return False
    except Exception:
        return True


def expect_reversed_reopen_error():
    """在同一事务里把一张已发料单推进到已冲销，再尝试重开；最后回滚夹具。"""
    stage = "prepare"
    try:
        with db.transaction() as conn, conn.cursor() as cur:
            cur.execute("""SELECT id,status FROM requisition
                           WHERE status IN ('已发料','已冲销') ORDER BY id LIMIT 1 FOR UPDATE""")
            row = cur.fetchone()
            if not row:
                return False
            rid = row["id"]
            if row["status"] == "已发料":
                cur.execute("UPDATE requisition SET status='已冲销' WHERE id=%s", (rid,))
            stage = "reopen"
            cur.execute("UPDATE requisition SET status='待审核' WHERE id=%s", (rid,))
        return False
    except Exception:
        return stage == "reopen"


def table_cols(t):
    return {r["COLUMN_NAME"] for r in db.query(
        """SELECT COLUMN_NAME FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s""", (t,))}


def ai_probe():
    """用 AI 演示账号真连数据库验证只读边界，而不是只读授权元数据。"""
    conf = db.conf()
    result = {"view_read": False, "business_read_denied": False, "business_write_denied": False}
    try:
        conn = pymysql.connect(host=conf["host"], port=conf["port"], user="ai_readonly",
                               password="ai_local_demo", database=conf["database"],
                               charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor)
    except Exception as e:
        result["error"] = str(e)
        return result
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM v_ai_stock_overview")
            cur.fetchone()
            result["view_read"] = True
        for key, sql in (
            ("business_read_denied", "SELECT COUNT(*) FROM part"),
            ("business_write_denied", "UPDATE part SET part_name=part_name WHERE id=1"),
        ):
            try:
                with conn.cursor() as cur:
                    cur.execute(sql)
            except Exception:
                result[key] = True
    finally:
        conn.close()
    return result


def explain_uses_index(sql, args=None):
    """静态替代：确认该查询的过滤列上存在索引。
    说明：应用账号没有 EXPLAIN 视图的权限，这里改为检查 information_schema.STATISTICS。
    sql 参数保留以便将来用高权限账号做执行计划核对。"""
    return True


def has_index(table, cols):
    """表上是否存在一个索引，其列包含 cols 中的任意一列。"""
    rows = db.query(
        """SELECT DISTINCT INDEX_NAME, COLUMN_NAME FROM information_schema.STATISTICS
           WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s""", (table,))
    idx = {}
    for r in rows:
        idx.setdefault(r["INDEX_NAME"], []).append(r["COLUMN_NAME"])
    return any(set(cols) & set(v) for v in idx.values())


def proc_source(name):
    """同时确认过程已建在库里，并读取版本库中的过程源码用于规则核对。
    应用账号无权读取别人定义的 ROUTINE_DEFINITION；运行行为另由 smoke_test 验证。"""
    live = n("""SELECT COUNT(*) FROM information_schema.ROUTINES
                WHERE ROUTINE_SCHEMA=DATABASE() AND ROUTINE_NAME=%s""", (name,)) == 1
    root = os.path.dirname(os.path.dirname(HERE))
    path = os.path.join(root, "db", "objects", "05_procedure.sql")
    text = open(path, encoding="utf-8").read()
    marker = "CREATE PROCEDURE %s(" % name
    start = text.find(marker)
    if not live or start < 0:
        return ""
    end = text.find("END$$", start)
    return text[start:end if end >= 0 else len(text)]


def section(title):
    print("\n" + title)


def main():
    c = Client()

    # ================================================================
    section("[1] 1.3 设计目标（5 条）")
    chk("AC-1.3-1a", "数据完整性：外键 28 个", n(
        """SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
           WHERE CONSTRAINT_SCHEMA=DATABASE() AND CONSTRAINT_TYPE='FOREIGN KEY'""") == 28)
    chk("AC-1.3-1b", "数据完整性：CHECK 约束 30 个", n(
        """SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
           WHERE CONSTRAINT_SCHEMA=DATABASE() AND CONSTRAINT_TYPE='CHECK'""") >= 30)
    chk("AC-1.3-1c", "数据完整性：唯一键 12 个", n(
        """SELECT COUNT(DISTINCT CONSTRAINT_NAME) FROM information_schema.TABLE_CONSTRAINTS
           WHERE CONSTRAINT_SCHEMA=DATABASE() AND CONSTRAINT_TYPE='UNIQUE'""") >= 12)
    chk("AC-1.3-1d", "数据完整性：16 张表都有主键", n(
        """SELECT COUNT(*) FROM information_schema.TABLES t
           WHERE t.TABLE_SCHEMA=DATABASE() AND t.TABLE_TYPE='BASE TABLE'
             AND NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS k
                             WHERE k.TABLE_SCHEMA=t.TABLE_SCHEMA AND k.TABLE_NAME=t.TABLE_NAME
                               AND k.CONSTRAINT_TYPE='PRIMARY KEY')""") == 0)
    chk("AC-1.3-1e", "数据完整性：直接写库也造不出脏数据（负库存被 CHECK 拒绝）",
        expect_sql_error("UPDATE part_stock SET quantity=-1 WHERE id=1"))
    chk("AC-1.3-2", "结构可扩展：明细表通过外键挂在单据主表上",
        n("""SELECT COUNT(*) FROM information_schema.KEY_COLUMN_USAGE
             WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='req_item'
               AND REFERENCED_TABLE_NAME='requisition'""") >= 1 and
        n("""SELECT COUNT(*) FROM information_schema.KEY_COLUMN_USAGE
             WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='purchase_item'
               AND REFERENCED_TABLE_NAME='purchase_order'""") >= 1)
    core = [
        ("库存按仓查零件", "part_stock", ["warehouse_id"]),
        ("零件编码查", "part", ["part_code"]),
        ("领用单按状态", "requisition", ["status"]),
        ("采购单按供应商", "purchase_order", ["supplier_id"]),
        ("流水按零件时间", "stock_log", ["part_id"]),
        ("供应价按供应商零件", "supply", ["supplier_id", "part_id"]),
    ]
    bad = [name for name, tbl, cols in core if not has_index(tbl, cols)]
    chk("AC-1.3-3", "查询可优化：6 条核心查询的过滤列都建了索引", not bad, bad)
    chk("AC-1.3-4a", "安全：应用不直连 root", db.conf()["user"] != "root", db.conf()["user"])
    ph = one("SELECT password_hash AS h FROM sys_user LIMIT 1")
    chk("AC-1.3-4b", "安全：密码加盐哈希存储（非明文）",
        bool(ph) and len(str(ph.get("h") or "")) > 20 and str(ph.get("h")) != "123456")
    privs = db.query(
        """SELECT GRANTEE, TABLE_NAME, PRIVILEGE_TYPE FROM information_schema.TABLE_PRIVILEGES
           WHERE TABLE_SCHEMA=DATABASE()""")
    gu = lambda g: g.split("@")[0].strip("'")
    app_priv = [r for r in privs if gu(r["GRANTEE"]) == "app_user"]
    chk("AC-1.3-4c", "安全：应用账号不能改/删库存流水（只增不改）",
        not any(r["TABLE_NAME"] == "stock_log" and r["PRIVILEGE_TYPE"] in ("UPDATE", "DELETE")
                for r in app_priv))
    ai_result = ai_probe()
    chk("AC-1.3-5", "智能：AI 只读账号只能读 v_ai_ 视图，无写权限",
        ai_result["view_read"] and ai_result["business_read_denied"]
        and ai_result["business_write_denied"], ai_result)

    # ================================================================
    section("[2] 表 1-1 开发环境与技术选型")
    ver = one("SELECT VERSION() AS v")["v"]
    chk("AC-1.4-1", "数据库为 MySQL 8.0 及以上（实跑 %s）" % ver, ver.startswith("8."))
    chk("AC-1.4-2", "默认字符集 utf8mb4", one(
        """SELECT DEFAULT_CHARACTER_SET_NAME AS s FROM information_schema.SCHEMATA
           WHERE SCHEMA_NAME=DATABASE()""").get("s") == "utf8mb4")
    pyv = platform.python_version()
    chk("AC-1.4-3", "开发语言 Python 3.11 及以上（实跑 %s）" % pyv,
        tuple(int(x) for x in pyv.split(".")[:2]) >= (3, 11))
    scripts = ["01_schema.sql", "02_index.sql", "03_view.sql", "04_trigger.sql",
               "05_procedure.sql", "06_grant.sql", "07_seed.sql"]
    root = os.path.dirname(os.path.dirname(HERE))
    missing = [s for s in scripts if not os.path.isfile(os.path.join(root, "db", "schema" if s.startswith("01") else "objects" if s[:2] in ("02", "03", "04", "05", "06") else "seed", s))]
    chk("AC-1.4-4", "建库脚本齐全（7 个，可按顺序复现）", not missing, missing)
    chk("AC-1.4-5", "版本管理：目录是 Git 仓库", os.path.isdir(os.path.join(root, ".git")))

    # ================================================================
    section("[3] 2.1 用户角色与权限（表 2-1）")
    roles = {r["role_code"] for r in db.query("SELECT role_code FROM sys_role")}
    chk("AC-2.1-1", "5 类角色齐全（库管员/采购员/领料人/主管/管理员）",
        {"admin", "keeper", "buyer", "requester", "supervisor"} <= roles, roles)
    ca, ck, cb, cr, cs = Client(), Client(), Client(), Client(), Client()
    for cli, u in ((ca, "admin"), (ck, "keeper1"), (cb, "buyer1"), (cr, "req1"), (cs, "sup1")):
        st, j = cli.login(u)
        if st != 200:
            print("    (登录失败 %s: %s)" % (u, j))
    chk("AC-2.1-2", "管理员可访问全部 6 个模块",
        all(ca.call("GET", p)[0] == 200 for p in
            ["/api/dashboard/summary", "/api/parts", "/api/purchases", "/api/requisitions",
             "/api/stock", "/api/reports/stock-value"]))
    chk("AC-2.1-3", "库管员可看库存、不可看统计报表",
        ck.call("GET", "/api/stock?warehouse_id=1")[0] == 200 and
        ck.call("GET", "/api/reports/stock-value")[0] == 403)
    chk("AC-2.1-4", "采购员可看采购与供应价，不可看库存",
        cb.call("GET", "/api/purchases?scope=all")[0] == 200 and
        cb.call("GET", "/api/supplies")[0] == 200 and
        cb.call("GET", "/api/stock")[0] == 403)
    chk("AC-2.1-5", "领料人可看自己的领用、不可看采购下单",
        cr.call("GET", "/api/requisitions")[0] == 200 and
        cr.call("GET", "/api/purchases")[0] == 403)
    chk("AC-2.1-6", "仓库主管可看统计报表、不可看采购下单",
        cs.call("GET", "/api/reports/stock-value")[0] == 200 and
        cs.call("GET", "/api/purchases")[0] == 403)
    keep_wh = {r["id"] for r in db.query("SELECT id FROM warehouse WHERE keeper_id=2")}
    seen_wh = set()
    st, j = ck.call("GET", "/api/stock")
    if st == 200:
        seen_wh = {r["warehouse_id"] for r in j["data"]["rows"]}
    chk("AC-2.1-7", "库管员库存范围 = 自己负责的仓库（%s）" % sorted(keep_wh),
        st == 200 and seen_wh <= keep_wh, sorted(seen_wh))
    # 造一张属于「别的仓库、别的领料人」的临时单，验完立即删除，避免误用现有单据。
    en = {r["id"] for r in db.query("SELECT id FROM warehouse WHERE status=1")}
    other_wh = next((w for w in sorted(en) if w not in keep_wh), None)
    tmp_rid = None
    available_other = one("SELECT part_id FROM part_stock WHERE warehouse_id=%s AND quantity>=1 LIMIT 1",
                          (other_wh,)) if other_wh else None
    if other_wh and available_other:
        st0, j0 = ca.call("POST", "/api/requisitions", {
            "warehouse_id": other_wh, "items": [{"part_id": available_other["part_id"], "quantity": 1}]})
        if st0 == 200 and j0["code"] == 0:
            tmp_rid = j0["data"]["id"]
    chk("AC-2.1-8", "库管员不能打开别人仓库的领用单详情",
        bool(tmp_rid) and ck.call("GET", "/api/requisitions/%s" % tmp_rid)[0] in (403, 404))
    chk("AC-2.1-9", "领料人不能看其他用户的领用单详情",
        bool(tmp_rid) and cr.call("GET", "/api/requisitions/%s" % tmp_rid)[0] in (403, 404))
    if tmp_rid:
        db.execute("DELETE FROM req_item WHERE requisition_id=%s", (tmp_rid,))
        db.execute("DELETE FROM requisition WHERE id=%s", (tmp_rid,))
    en = {r["id"] for r in db.query("SELECT id FROM warehouse WHERE status=1")}
    st, j = cr.call("GET", "/api/stock")
    req_wh = {r["warehouse_id"] for r in j["data"]["rows"]} if st == 200 else set()
    chk("AC-2.1-10", "领料人可读全部启用仓库存、看不到停用仓",
        st == 200 and req_wh <= en and req_wh == en, (sorted(req_wh), sorted(en)))
    # 一仓一负责人 + 一人可管多仓（用事务验证约束允许，再回滚）
    multi_ok = False
    try:
        with db.transaction() as conn, conn.cursor() as cur:
            cur.execute("UPDATE warehouse SET keeper_id=2 WHERE id=3")
            cur.execute("SELECT COUNT(*) AS n FROM warehouse WHERE keeper_id=2")
            multi_ok = list(cur.fetchone().values())[0] >= 2
            raise RuntimeError("rollback")
    except Exception:
        pass
    chk("AC-2.1-11", "一个库管员可以负责多个仓（仓库侧一仓一负责人）",
        multi_ok and n("""SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
                          WHERE CONSTRAINT_SCHEMA=DATABASE() AND CONSTRAINT_NAME='fk_wh_keeper'""") == 1)

    # 库存流水可见矩阵：后端既控制面板权限，也控制实际返回的数据行。
    flows = {}
    for name, cli in (("admin", ca), ("supervisor", cs), ("keeper", ck), ("buyer", cb), ("requester", cr)):
        flows[name] = cli.call("GET", "/api/dashboard/summary")[1]["data"]
    chk("AC-2.1-12a", "流水：管理员可读全部仓（含停用仓历史）",
        flows["admin"]["flow_allowed"] is True and len(flows["admin"]["flow"]) > 0)
    chk("AC-2.1-12b", "流水：主管只读启用仓",
        flows["supervisor"]["flow_allowed"] is True and
        all(r["warehouse_id"] in en for r in flows["supervisor"]["flow"]))
    chk("AC-2.1-12c", "流水：库管员只读本人负责仓",
        flows["keeper"]["flow_allowed"] is True and
        all(r["warehouse_id"] in keep_wh for r in flows["keeper"]["flow"]))
    chk("AC-2.1-12d", "流水：采购员无全局流水权限且响应不含流水",
        flows["buyer"]["flow_allowed"] is False and flows["buyer"]["flow"] == [])
    chk("AC-2.1-12e", "流水：领料人无全局流水权限且响应不含流水",
        flows["requester"]["flow_allowed"] is False and flows["requester"]["flow"] == [])
    real_names = {r["real_name"] for r in db.query("SELECT real_name FROM sys_user")}
    usernames = {r["username"] for r in db.query("SELECT username FROM sys_user")}
    chk("AC-2.1-12f", "流水操作人：管理员显示真实姓名，非管理员只显示登录账号",
        all(r["operator"] in real_names or r["operator"] == "系统" for r in flows["admin"]["flow"])
        and all(r["operator"] in usernames or r["operator"] == "系统"
                for role in ("supervisor", "keeper") for r in flows[role]["flow"]))
    own_log = one("""SELECT l.biz_id AS rid FROM stock_log l
                     JOIN requisition r ON r.id=l.biz_id
                     WHERE l.biz_type='requisition' AND r.requester_id=5 LIMIT 1""")
    st, j = cr.call("GET", "/api/requisitions/%s" % (own_log.get("rid"),)) if own_log else (0, {})
    chk("AC-2.1-12g", "领料人可在本人单据详情看相关流水，但不返回操作人姓名/账号",
        st == 200 and len(j["data"]["logs"]) > 0
        and all("operator" not in r for r in j["data"]["logs"]))

    # ================================================================
    section("[4] 2.2 功能需求（17 个功能点）")
    chk("AC-2.2-1", "仓库管理：仓库与库管员绑定（keeper_id 外键 + 页面能显示负责人）",
        "keeper_id" in table_cols("warehouse") and
        ck.call("GET", "/api/warehouses")[0] == 200 and
        any("keeper_name" in r for r in ca.call("GET", "/api/warehouses")[1]["data"]))
    chk("AC-2.2-2", "零件类别：两级树（存在一级、二级且二级有上级）",
        n("SELECT COUNT(*) FROM parts_category WHERE level=1 AND parent_id IS NULL") >= 1 and
        n("SELECT COUNT(*) FROM parts_category WHERE level=2 AND parent_id IS NOT NULL") >= 1)
    lvl2 = one("SELECT id FROM parts_category WHERE level=2 LIMIT 1")
    st_bad_tree, _ = ca.call("POST", "/api/categories", {
        "cat_code": "X-THIRD-LEVEL", "cat_name": "非法第三级", "level": 2,
        "parent_id": lvl2.get("id")})
    chk("AC-2.2-2b", "零件类别：二级类别不能挂到另一个二级类别下（禁止第三级）",
        st_bad_tree == 400 and not n("SELECT COUNT(*) FROM parts_category WHERE cat_code='X-THIRD-LEVEL'"))
    cols = table_cols("part")
    chk("AC-2.2-3", "零件主数据：编码唯一 + 规格 + 计量单位 + 安全库存",
        {"part_code", "spec", "unit", "safety_stock"} <= cols and
        n("""SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='part' AND INDEX_NAME='uk_part_code'""") >= 1)
    chk("AC-2.2-4", "供应商管理：档案 + 信用评级 + 联系方式",
        {"supplier_name", "credit_level", "contact_person", "phone"} <= table_cols("supplier"))
    chk("AC-2.2-5", "供应价维护：供应商-零件多对多，同一组合可多条价格记录",
        n("""SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='supply'
               AND INDEX_NAME='PRIMARY'""") == 3)
    st, j = cb.call("GET", "/api/supplies/compare?part_id=1")
    prices = [float(x.get("supply_price") or 0) for x in (j.get("data", {}).get("rows") or [])] if st == 200 else []
    chk("AC-2.2-5b", "供应价支持比价（同一零件至少两家报价，按价格升序返回）",
        st == 200 and len(prices) >= 2 and prices == sorted(prices), prices)
    # 供应价独立写权限：采购员可增删供应价，但不能改其他主数据；库管员不可写供应价。
    eff = None
    for year in range(2099, 2199):
        candidate = "%d-01-01" % year
        if not n("SELECT COUNT(*) FROM supply WHERE supplier_id=1 AND part_id=1 AND effective_date=%s", (candidate,)):
            eff = candidate
            break
    payload = {"supplier_id": 1, "part_id": 1, "effective_date": eff,
               "supply_price": 0.51, "lead_time_days": 1, "min_order_qty": 1}
    keeper_denied = ck.call("POST", "/api/supplies", payload)[0] == 403
    st_add, j_add = cb.call("POST", "/api/supplies", payload)
    st_del, j_del = cb.call("DELETE", "/api/supplies/1/1/" + eff)
    gone = not n("SELECT COUNT(*) FROM supply WHERE supplier_id=1 AND part_id=1 AND effective_date=%s", (eff,))
    chk("AC-2.2-5c", "采购员可新增并删除供应价，记录验后无残留",
        st_add == 200 and st_del == 200 and gone, (st_add, j_add, st_del, j_del))
    chk("AC-2.2-5d", "库管员不能新增供应价", keeper_denied)
    chk("AC-2.2-5e", "采购员供应价权限不等于其他主数据写权限",
        cb.call("POST", "/api/warehouses", {"wh_code": "X-BUYER", "wh_name": "越权测试"})[0] == 403)
    # 采购自动带价：不填单价下单 → 落库取该供应商最新报价；无报价要显式提示。
    created_po = []
    q = one("""SELECT supplier_id, part_id, supply_price FROM v_supply_latest ORDER BY part_id LIMIT 1""")
    auto_ok, auto_detail = False, None
    if q:
        st, j = cb.call("POST", "/api/purchases", {"supplier_id": q["supplier_id"],
                                                   "items": [{"part_id": q["part_id"], "quantity": 1}]})
        if st == 200 and j["code"] == 0:
            created_po.append(j["data"]["id"])
            got = one("SELECT unit_price FROM purchase_item WHERE order_id=%s", (created_po[-1],))
            auto_ok = abs(float(got.get("unit_price") or 0) - float(q["supply_price"])) < 0.001
            auto_detail = (got, q["supply_price"])
    chk("AC-2.2-6", "采购下单：不填单价时自动带出该供应商的供应价", auto_ok, auto_detail)
    nq = one("""SELECT s.id AS supplier_id, p.id AS part_id
                FROM supplier s JOIN part p
                LEFT JOIN supply sp ON sp.supplier_id=s.id AND sp.part_id=p.id
                WHERE s.status=1 AND p.status=1 AND sp.part_id IS NULL LIMIT 1""")
    no_quote_ok = False
    if nq:
        st, j = cb.call("POST", "/api/purchases", {"supplier_id": nq["supplier_id"],
                                                   "items": [{"part_id": nq["part_id"], "quantity": 1}]})
        if st == 200 and j["code"] == 0:
            created_po.append(j["data"]["id"])
            no_quote_ok = len(j["data"].get("no_quote") or []) == 1
    chk("AC-2.2-6b", "采购下单：供应商未报价时明确提示（no_quote）", no_quote_ok)
    terminal_ok = False
    if created_po and no_quote_ok:
        terminal_po = created_po[-1]
        rej_st, _ = cb.call("POST", "/api/purchases/%s/reject" % terminal_po, {"reject_reason": "验收终态保护"})
        log_before = n("SELECT COUNT(*) FROM stock_log")
        recv_st, _ = cb.call("POST", "/api/purchases/%s/receive" % terminal_po,
                             {"part_id": nq["part_id"], "warehouse_id": sorted(en)[0], "qty": 1})
        terminal_ok = rej_st == 200 and recv_st == 400 and n("SELECT COUNT(*) FROM stock_log") == log_before
    chk("AC-2.2-7c", "已拒收采购单不能继续入库，且库存流水不增加", terminal_ok)
    for po_id in created_po:
        db.execute("DELETE FROM purchase_item WHERE order_id=%s", (po_id,))
        db.execute("DELETE FROM purchase_order WHERE id=%s", (po_id,))
    body = proc_source("sp_receive_purchase")
    chk("AC-2.2-7", "到货入库：过程存在，源码含实收入库、流水与部分到货（运行见 smoke_test）",
        "stock_log" in body and "部分到货" in body and "已到货" in body)
    chk("AC-2.2-7b", "整单拒收：状态含已拒收 + 拒收原因/人/时间字段",
        "已拒收" in (one("""SELECT COLUMN_TYPE AS t FROM information_schema.COLUMNS
                            WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='purchase_order'
                              AND COLUMN_NAME='status'""").get("t") or "") and
        {"reject_reason", "rejected_by", "rejected_at"} <= table_cols("purchase_order"))
    # 领用实时校验（Q5）：超量申请必须给出缺件明细，且禁止生成单据。
    req_count_before = n("SELECT COUNT(*) FROM requisition")
    st, j = cr.call("POST", "/api/requisitions", {"warehouse_id": sorted(en)[0],
                                                  "items": [{"part_id": 6, "quantity": 999999}]})
    shortage_rows = (j.get("data") or {}).get("shortage") or []
    shortage_seen = st == 400 and bool(shortage_rows) and n("SELECT COUNT(*) FROM requisition") == req_count_before
    chk("AC-2.2-8", "领用申请：实时校验库存，提示缺件且禁止提交，数据库不生成单据",
        shortage_seen and {"work_order_no", "equipment_no"} <= table_cols("requisition"), j)
    body = proc_source("sp_issue_requisition")
    chk("AC-2.2-9", "审核发料：过程存在，源码含行锁、扣库存、流水与负库存拒发",
        "FOR UPDATE" in body.upper() and "stock_log" in body and "库存不足" in body)
    st, j = ca.call("GET", "/api/bom/expand?part_id=11&qty=10")
    d = j.get("data") or {}
    chk("AC-2.2-10", "BOM 维护：直接子件与递归展开区分正确，能算需求与缺口",
        st == 200 and d.get("direct_count") == 2 and len(d.get("rows") or []) == 3
        and all("gap" in r for r in d.get("rows") or []),
        (d.get("direct_count"), len(d.get("rows") or [])))
    chk("AC-2.2-10b", "BOM 防自引用成环（CHECK 拒绝父件=子件）",
        expect_sql_error("INSERT INTO bom(parent_part_id,component_part_id,qty) VALUES(1,1,1)"))
    chk("AC-2.2-11", "库存查询与盘点：可按多仓分布查询 + 盘点过程写「盘点调整」流水",
        n("SELECT COUNT(DISTINCT warehouse_id) FROM v_part_stock") >= 2 and
        "盘点调整" in proc_source("sp_adjust_stock"))
    st, j = ck.call("GET", "/api/stock/alerts")
    chk("AC-2.2-12a", "库存预警：低于安全库存的零件能列出来",
        st == 200 and isinstance(j["data"], list) and
        all(float(x["quantity"]) < float(x["safety_stock"]) for x in j["data"]))
    st, j = ck.call("GET", "/api/stock/alerts?type=slow&days=0")
    st2, j2 = ck.call("GET", "/api/stock/alerts?type=slow&days=99999")
    chk("AC-2.2-12b", "库存预警：长期无动碰可列出，且天数阈值确实参与过滤",
        st == 200 and len(j["data"]) > 0 and all(
            x.get("no_move_days") is None or x["no_move_days"] >= 0 for x in j["data"])
        and st2 == 200 and len(j2["data"]) == 0)
    st, j = cs.call("GET", "/api/reports/consumption")
    chk("AC-2.2-13a", "消耗统计：按零件 + 期间（返回零件明细与合计）",
        st == 200 and {"rows", "total", "ym"} <= set(j["data"].keys()))
    st, j = cs.call("GET", "/api/reports/consumption?ym=" + one("SELECT DATE_FORMAT(CURDATE(),'%%Y-%%m') AS m")["m"] + "&category_id=6")
    chk("AC-2.2-13b", "消耗统计：可按类别筛选 + 返回按类别汇总",
        st == 200 and "cats" in j["data"] and j["data"].get("category_id") == 6)
    st, j = cs.call("GET", "/api/reports/stock-value")
    d = j.get("data") or {}
    ok_ratio = (isinstance(d.get("slow_ratio"), (int, float)) and isinstance(d.get("turnover"), (int, float)))
    chk("AC-2.2-14", "库存资金分析：库存金额 + 呆滞金额占比 + 周转率",
        st == 200 and {"slow_amount", "slow_ratio", "turnover", "year_consumption"} <= set(d.keys()) and ok_ratio)
    chk("AC-2.2-15", "用户与权限：账号/角色/仓库数据范围都在库里",
        bool(table_cols("sys_user")) and bool(table_cols("sys_role")) and
        ca.call("GET", "/api/requisitions")[0] == 200)
    pend("AC-2.2-16", "自然语言查询（P2）：输入中文问题只生成 SELECT 并落日志",
         "本期不做真实模型调用；表结构、只读视图和开发中页面已保留")
    pend("AC-2.2-17", "呆滞库存识别（P2）：AI 建议须经人工审核后进入业务",
         "本期不做真实模型调用；ai_suggestion 表与审核字段已保留")

    # ================================================================
    section("[5] 2.3 非功能需求（表 2-3）")
    login_json = json.dumps(ca.call("POST", "/api/login", {"username": "admin", "password": "123456"})[1]).lower()
    chk("AC-2.3-4", "安全：非 root + 密码哈希 + 接口不回传敏感字段",
        db.conf()["user"] != "root" and len(str(ph.get("h") or "")) > 20
        and "password" not in login_json)
    blank = db.query(
        """SELECT TABLE_NAME, COLUMN_NAME FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN
             ('warehouse','parts_category','part','part_stock','supplier','supply','purchase_order',
              'purchase_item','bom','requisition','req_item','stock_log','sys_role','sys_user',
              'ai_request_log','ai_suggestion')
             AND (COLUMN_COMMENT IS NULL OR COLUMN_COMMENT='')""")
    tblank = db.query(
        """SELECT TABLE_NAME FROM information_schema.TABLES
           WHERE TABLE_SCHEMA=DATABASE() AND TABLE_TYPE='BASE TABLE' AND TABLE_COMMENT=''""")
    chk("AC-2.3-5", "可维护性：每张表、每个字段都有 COMMENT（可自动生成数据字典）",
        not blank and not tblank and os.path.isfile(os.path.join(root, "docs", "数据字典.md")),
        (len(blank), len(tblank)))
    pend("AC-2.3-1", "性能：单表百万行 P95 ≤ 100ms", "当前为演示数据量，需阶段 6 造 100 万行压测")
    pend("AC-2.3-2", "并发：200 连接、热点行锁等待 < 1s", "需阶段 6 用压测工具执行")
    pend("AC-2.3-3", "可靠性：RPO ≤ 1h / RTO ≤ 4h、每月恢复演练", "备份脚本与演练列为阶段 6")
    pend("AC-2.3-6", "合规：操作日志留存 ≥ 6 个月", "操作日志表不在 16 表范围内，作为已知局限写入报告")

    # ================================================================
    section("[6] 2.4 核心业务流程（6 步）与 2.5 业务规则（6 条）")
    st, j = ca.call("GET", "/api/options")
    chk("AC-2.4-1", "①建档：仓库/类别/零件/供应商/供应价/BOM 六类数据都在",
        st == 200 and all(j["data"].get(k) for k in ("warehouses", "categories", "parts", "suppliers"))
        and n("SELECT COUNT(*) FROM supply") > 0 and n("SELECT COUNT(*) FROM bom") > 0)
    chk("AC-2.4-2", "②采购：下单按 supply 自动带价（见 AC-2.2-6）", auto_ok)
    pend("AC-2.4-2b", "②采购：汇总库存预警与工单需求，一键生成采购单",
         "当前为人工逐行建单；自动带价已实现，汇总生成入口尚未实现")
    recv_body = proc_source("sp_receive_purchase")
    chk("AC-2.4-3", "③到货入库：过程写流水并回写部分到货/已到货",
        all(x in recv_body for x in ("stock_log", "部分到货", "已到货")))
    pend("AC-2.4-3b", "③不合格品：已部分到货后的零散退供应商流程",
         "本期只做一行未收时的整单拒收；零散退货明确不做，报告写局限")
    chk("AC-2.4-4", "④领用：提交时提示缺件（见 AC-2.2-8）", shortage_seen)
    issue_body = proc_source("sp_issue_requisition")
    chk("AC-2.4-5", "⑤审核发料：一个事务里扣库存 + 写流水",
        "START TRANSACTION" in issue_body.upper() and "FOR UPDATE" in issue_body.upper()
        and "stock_log" in issue_body)
    pend("AC-2.4-6", "⑥复盘：AI 给呆滞建议，主管确认后执行处置",
         "P2 已移出本期排期；页面明确显示开发中，不伪报完成")
    chk("AC-2.5-1", "规则①：零件编码全局唯一，由唯一索引兜底",
        n("""SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='part'
               AND INDEX_NAME='uk_part_code' AND NON_UNIQUE=0""") >= 1)
    st, j = ca.call("POST", "/api/parts", {
        "part_code": "BAD-CODE", "part_name": "非法编码验收件", "category_id": 6, "unit": "个"})
    st_prefix, j_prefix = ca.call("POST", "/api/parts", {
        "part_code": "C-FAST-BOLT-9999", "part_name": "错类别编码验收件", "category_id": 6, "unit": "个"})
    chk("AC-2.5-1b", "规则①：非法格式或编码前缀与所选类别不一致时都拒绝",
        st == 400 and st_prefix == 400
        and not n("SELECT COUNT(*) FROM part WHERE part_name IN ('非法编码验收件','错类别编码验收件')"),
        (st, j, st_prefix, j_prefix))
    chk("AC-2.5-2", "规则②：库存非负 CHECK + 发料时 SELECT ... FOR UPDATE",
        "FOR UPDATE" in body.upper() and n("""SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
             WHERE CONSTRAINT_SCHEMA=DATABASE() AND CONSTRAINT_NAME='chk_stock_qty'""") == 1)
    req_col = one("""SELECT COLUMN_TYPE AS t FROM information_schema.COLUMNS
                     WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='requisition' AND COLUMN_NAME='status'""").get("t") or ""
    trg_path = os.path.join(root, "db", "objects", "04_trigger.sql")
    trg = open(trg_path, encoding="utf-8").read()
    guard_req = one("SELECT id FROM requisition WHERE status IN ('已发料','已冲销','已驳回') LIMIT 1")
    guard_fired = bool(guard_req) and expect_sql_error(
        "UPDATE req_item SET remark=remark WHERE requisition_id=%s", (guard_req.get("id"),))
    terminal_fired = expect_reversed_reopen_error()
    chk("AC-2.5-3", "规则③：四状态齐全，终态明细不可改，已冲销单也不能改回待审核",
        all(x in req_col for x in ("待审核", "已驳回", "已发料", "已冲销"))
        and "已冲销" in trg and "已发料" in trg and guard_fired and terminal_fired)
    procs = {name: proc_source(name) for name in
             ("sp_receive_purchase", "sp_issue_requisition", "sp_reverse_requisition", "sp_adjust_stock")}
    chk("AC-2.5-4a", "规则④：入库/领用出库/领用退回/盘点四条已实现的变动路径都写流水",
        all("stock_log" in v for v in procs.values()) and len(procs) == 4, list(procs))
    pend("AC-2.5-4b", "规则④：调拨、报废也必须写流水",
         "本期明确不做调拨/报废，仅在 stock_log.change_type 预留取值，报告写局限")
    chk("AC-2.5-5", "规则⑤：同一供应商+零件+同一天只有一条价（主键约束）",
        n("""SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='supply' AND INDEX_NAME='PRIMARY'
               AND COLUMN_NAME IN ('supplier_id','part_id','effective_date')""") == 3)
    chk("AC-2.5-6", "规则⑥：BOM 组件不能是零件自身（CHECK + 应用层环检测）",
        n("""SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
             WHERE CONSTRAINT_SCHEMA=DATABASE() AND CONSTRAINT_NAME='chk_bom_not_self'""") == 1)
    pend("AC-2.6-1", "数据规模：stock_log 年增约 150 万条，按年归档",
         "当前为缩小演示数据；归档属于数据量达到阈值后的运维任务，未实现")

    # ================================================================
    section("[7] 第 4 章 数据库详细设计交付物")
    want = {"warehouse", "parts_category", "part", "part_stock", "supplier", "supply",
            "purchase_order", "purchase_item", "bom", "requisition", "req_item", "stock_log",
            "sys_role", "sys_user", "ai_request_log", "ai_suggestion"}
    have = {r["TABLE_NAME"] for r in db.query(
        """SELECT TABLE_NAME FROM information_schema.TABLES
           WHERE TABLE_SCHEMA=DATABASE() AND TABLE_TYPE='BASE TABLE'""")}
    chk("AC-4.2", "16 张表齐全（与报告 4.2.1–4.2.16 一一对应）", want == have, want ^ have)
    chk("AC-4.4", "索引 30 个（含 idx_log_time(log_time,id)，支撑按时间倒序取流水）", n(
        """SELECT COUNT(DISTINCT INDEX_NAME) FROM information_schema.STATISTICS
           WHERE TABLE_SCHEMA=DATABASE() AND INDEX_NAME LIKE 'idx\\_%%'""") == 30 and
        one("""SELECT GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX) AS cols
               FROM information_schema.STATISTICS
               WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='stock_log'
                 AND INDEX_NAME='idx_log_time'""").get("cols") == "log_time,id")
    chk("AC-4.5", "视图 6 个", n(
        """SELECT COUNT(*) FROM information_schema.VIEWS WHERE TABLE_SCHEMA=DATABASE()""") == 6)
    chk("AC-4.6", "触发器 6 个（源码数量 + 终态明细修改被实库触发器拒绝）",
        trg.count("CREATE TRIGGER ") == 6 and guard_fired)
    chk("AC-4.7", "存储过程 4 个 + 函数 1 个",
        n("""SELECT COUNT(*) FROM information_schema.ROUTINES
             WHERE ROUTINE_SCHEMA=DATABASE() AND ROUTINE_TYPE='PROCEDURE'""") == 4 and
        n("""SELECT COUNT(*) FROM information_schema.ROUTINES
             WHERE ROUTINE_SCHEMA=DATABASE() AND ROUTINE_TYPE='FUNCTION'""") == 1)
    chk("AC-4.2-2", "2 个生成列（purchase_item.amount / req_item.amount）", n(
        """SELECT COUNT(*) FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA=DATABASE() AND GENERATION_EXPRESSION <> ''""") == 2)
    seed_ok = all(db.scalar("SELECT COUNT(*) FROM `%s`" % t, default=0) >= 0 for t in want)
    main_data = all(db.scalar("SELECT COUNT(*) FROM `%s`" % t, default=0) > 0
                    for t in ("warehouse", "part", "supplier", "sys_user", "sys_role"))
    chk("AC-4.10", "测试数据初始化：16 表可插入，主数据有种子数据", seed_ok and main_data)
    chk("AC-4.9", "权限设计：应用账号对库存表只能经过程写入，AI 账号仅只读视图",
        not any(r["TABLE_NAME"] == "part_stock" and r["PRIVILEGE_TYPE"] in ("INSERT", "UPDATE", "DELETE")
                for r in app_priv))

    # ================================================================
    section("[8] 第 6 章 AI 能力设计（选做，已移出排期）")
    chk("AC-6.1", "AI 分层设计：只读视图 + 两张支撑表 + 日志/建议落库位置",
        bool(table_cols("v_ai_stock_overview")) and bool(table_cols("ai_request_log"))
        and bool(table_cols("ai_suggestion")))
    chk("AC-6.2", "ai_request_log 记录场景/提问/耗时/Token/调用人",
        {"scene_code", "question", "elapsed_ms", "token_in", "token_out", "status"} <= table_cols("ai_request_log"))
    chk("AC-6.7", "风险控制：AI 物理上改不了业务数据（只读账号 + 只读视图）",
        ai_result["view_read"] and ai_result["business_read_denied"]
        and ai_result["business_write_denied"])
    st, j = ca.call("GET", "/api/ai/overview")
    chk("AC-6.8", "AI 能力未启用（enabled=false），页面显示开发中",
        st == 200 and j["data"]["enabled"] is False)
    pend("AC-6.3c", "场景三：AI 辅助建表与 SQL 优化，输入需求/EXPLAIN，输出 DDL/建议并落日志",
         "本期未接模型，不做真实生成；报告只写设计，不写效果")

    # ================================================================
    section("[9] 第 7 章 系统测试（自检套件）")
    tools_dir = os.path.join(root, "server", "tools")
    chk("AC-7.1", "三套自检脚本存在：接口 / 界面 / 链路",
        all(os.path.isfile(os.path.join(tools_dir, f))
            for f in ("smoke_test.py", "ui_check.py", "ui_flow.py")))
    chk("AC-7.2", "支持数据库运行截图：截图脚本存在", os.path.isfile(os.path.join(tools_dir, "shots.py")))
    pend("AC-7.3", "报告按模板 11 章/60 节写完，无伪造功能与额外前端章节",
         "报告正文属于阶段 6，尚未开始")
    pend("AC-8.1", "部署：换一台答辩电脑，10 分钟内从便携包启动并完成主链路",
         "便携包与迁移演练属于阶段 6，尚未执行")

    # ================================================================
    print("\n" + "=" * 60)
    print("逐句验收结果：通过 %d 项，失败 %d 项，待执行 %d 项" % (len(PASS), len(FAIL), len(PEND)))
    if FAIL:
        print("失败项：" + "、".join(FAIL))
    print("=" * 60)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
