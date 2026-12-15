# -*- coding: utf-8 -*-
"""零件管理系统 · Flask 应用入口

形态：Jinja2 薄壳 + 原生 H5/CSS/JS，页面只做骨架，数据一律走 /api/*。
读写约定（对应 specs/ui-plan.md）：
  读 -> 只查视图（v_part_stock / v_stock_value / v_consumption_monthly / v_supply_latest）
  写 -> 只调存储过程（sp_receive_purchase / sp_issue_requisition / sp_adjust_stock），
        应用账号对 part_stock / stock_log 没有直接 UPDATE 权限。
"""
import os
import re
import secrets
import sys
from datetime import date, datetime
from decimal import Decimal

from flask import (Flask, g, jsonify, redirect, render_template, request,
                   session, url_for)
from flask.json.provider import DefaultJSONProvider

import db
import security as sec

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# 便携版（PyInstaller）下资源在解包目录，运行期文件（.session_key）要落在 exe 同级
_FROZEN = getattr(sys, "frozen", False)
RUNTIME_DIR = os.path.dirname(os.path.abspath(sys.executable)) if _FROZEN else BASE_DIR


# ------------------------------------------------------------------ JSON
class ApiJSON(DefaultJSONProvider):
    """让 Decimal / date / datetime 能直接进 JSON（MySQL 返回值常见类型）。"""

    @staticmethod
    def default(o):
        if isinstance(o, Decimal):
            return float(o)
        if isinstance(o, (date, datetime)):
            return o.strftime("%Y-%m-%d %H:%M:%S") if isinstance(o, datetime) else o.strftime("%Y-%m-%d")
        return DefaultJSONProvider.default(o)


app = Flask(
    __name__,
    template_folder=os.path.join(getattr(sys, "_MEIPASS", BASE_DIR), "templates"),
    static_folder=os.path.join(getattr(sys, "_MEIPASS", BASE_DIR), "static"),
)
app.json = ApiJSON(app)
app.json.sort_keys = False


def _secret_key():
    """会话密钥：优先环境变量，否则在 server/.session_key 落盘（不进仓库）。"""
    env = os.getenv("SECRET_KEY")
    if env:
        return env
    path = os.path.join(RUNTIME_DIR, ".session_key")
    if os.path.isfile(path):
        with open(path, "rb") as f:
            return f.read()
    key = secrets.token_bytes(32)
    with open(path, "wb") as f:
        f.write(key)
    return key


app.secret_key = _secret_key()


# ------------------------------------------------------------------ 通用
def ok(data=None, msg="ok"):
    return jsonify({"code": 0, "msg": msg, "data": data})


def fail(msg, http=400, code=None):
    return jsonify({"code": code or http, "msg": msg, "data": None}), http


def list_resp(rows, total):
    """列表接口：主体仍是数组，真实总条数走 X-Total 响应头（截断可见、老调用方不破）。"""
    resp = ok(rows)
    resp.headers["X-Total"] = str(total)
    return resp


def db_error(e):
    """把 MySQL 的 SIGNAL 消息翻成人话（存储过程里用 SQLSTATE 45000 抛业务错误）。"""
    args = getattr(e, "args", ())
    msg = args[1] if len(args) > 1 else (args[0] if args else str(e))
    if isinstance(msg, bytes):
        msg = msg.decode("utf-8", "replace")
    return str(msg)


def current_user():
    return {
        "id": session.get("uid"),
        "username": session.get("username"),
        "real_name": session.get("real_name"),
        "role_code": session.get("role_code"),
        "role_name": session.get("role_name"),
        "warehouse_id": session.get("warehouse_id"),
        "wh_name": session.get("wh_name"),
    }


# ------------------------------------------------------------------ 行级范围
# MySQL 8.0 没有行级权限（RLS），「库管员只看自己仓」只能靠应用层 WHERE 拼条件；
# 存储过程里再做一次同样的校验，防止绕过接口直接 CALL。库管员的仓库范围由
# warehouse.keeper_id 决定（一个仓一个负责人，一个库管员可负责多个仓）。
def keeper_wh_ids():
    """库管员负责的仓库 ID 列表（可多个）；非库管员返回 None（表示不限制）。
    直接查 warehouse.keeper_id，保证管理员刚分配的仓立刻生效；同一次请求内缓存。"""
    if session.get("role_code") != "keeper":
        return None
    if "keeper_wh_ids" not in g:
        g.keeper_wh_ids = [r["id"] for r in db.query(
            "SELECT id FROM warehouse WHERE keeper_id = %s ORDER BY id",
            (session.get("uid"),))] if session.get("uid") else []
    return g.keeper_wh_ids


def wh_scope(col, args=None):
    """给 SQL 追加仓库范围条件。col 例：'warehouse_id'、'r.warehouse_id'。"""
    args = list(args or [])
    ids = keeper_wh_ids()
    if ids is None:
        return "", args
    if not ids:
        return " AND 1=0", args
    ph = ",".join(["%s"] * len(ids))
    return " AND %s IN (%s)" % (col, ph), args + ids


def wh_allowed(wh_id):
    """库管员只能操作自己绑定的仓；其他角色不限。"""
    ids = keeper_wh_ids()
    return ids is None or (wh_id in ids)


def wh_enabled(wh_id):
    """仓库是否启用。停用仓一律只读：任何角色都不能再入库/盘点/发料/冲销。"""
    row = db.query_one("SELECT status FROM warehouse WHERE id = %s", (wh_id,))
    return bool(row and int(row["status"]) == 1)


def enabled_read_scope(col):
    """领料人的库存只读范围：能看到所有启用仓库，看不到停用仓库。"""
    if session.get("role_code") == "requester":
        return " AND %s IN (SELECT id FROM warehouse WHERE status = 1)" % col
    return ""


def api_login_required(fn):
    from functools import wraps

    @wraps(fn)
    def wrapper(*a, **kw):
        if not session.get("uid"):
            return fail("登录已过期，请重新登录", 401)
        return fn(*a, **kw)

    return wrapper


def require_perm(perm):
    from functools import wraps

    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if not session.get("uid"):
                return fail("登录已过期，请重新登录", 401)
            if not sec.has_perm(perm, session.get("role_code")):
                return fail("当前角色无权执行此操作", 403)
            return fn(*a, **kw)

        return wrapper

    return deco


def require_module(module):
    from functools import wraps

    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if not session.get("uid"):
                return fail("登录已过期，请重新登录", 401)
            if module not in sec.modules_of(session.get("role_code")):
                return fail("当前角色无权查看该模块", 403)
            return fn(*a, **kw)

        return wrapper

    return deco


# ------------------------------------------------------------------ 页面
@app.route("/login")
def page_login():
    if session.get("uid"):
        return redirect(url_for("page_app"))
    return render_template("login.html", error="")


@app.route("/")
def page_app():
    if not session.get("uid"):
        return redirect(url_for("page_login"))
    role_code = session.get("role_code")
    zh, en = sec.labels(role_code)
    ctx = {
        "user": current_user(),
        "perms": sec.modules_of(role_code),
        "wperms": sec.capabilities_of(role_code),
        "scope": sec.ROLE_SCOPE.get(role_code, "—"),
        "role_zh": zh,
        "role_en": en,
    }
    return render_template("app.html", **ctx)


@app.route("/logout")
def page_logout():
    session.clear()
    return redirect(url_for("page_login"))


# ------------------------------------------------------------------ 认证
@app.route("/api/login", methods=["POST"])
def api_login():
    body = request.get_json(silent=True) or request.form
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    if not username or not password:
        return fail("请输入账号和密码")

    row = db.query_one(
        """SELECT u.id, u.username, u.password_hash, u.real_name, u.role_id,
                  u.warehouse_id, u.status, r.role_code, r.role_name, w.wh_name
           FROM sys_user u
           JOIN sys_role r ON r.id = u.role_id
           LEFT JOIN warehouse w ON w.id = u.warehouse_id
           WHERE u.username = %s""",
        (username,),
    )
    if not row or not sec.verify_password(password, row["password_hash"]):
        return fail("账号或密码错误", 401)
    if int(row["status"]) != 1:
        return fail("该账号已停用", 403)

    session.clear()
    wh_name = row["wh_name"]
    if row["role_code"] == "keeper":
        # 库管员可能负责多个仓，登录时把仓名拼起来展示
        names = [r["wh_name"] for r in db.query(
            "SELECT wh_name FROM warehouse WHERE keeper_id = %s ORDER BY wh_code",
            (row["id"],))]
        wh_name = "、".join(names) if names else None
    session.update({
        "uid": row["id"], "username": row["username"], "real_name": row["real_name"],
        "role_code": row["role_code"], "role_name": row["role_name"],
        "warehouse_id": row["warehouse_id"], "wh_name": wh_name,
    })
    return ok({
        "user": current_user(),
        "perms": sec.modules_of(row["role_code"]),
        "scope": sec.ROLE_SCOPE.get(row["role_code"], "—"),
    })


@app.route("/api/me")
@api_login_required
def api_me():
    role_code = session.get("role_code")
    return ok({
        "user": current_user(),
        "perms": sec.modules_of(role_code),
        "wperms": sec.capabilities_of(role_code),
        "scope": sec.ROLE_SCOPE.get(role_code, "—"),
    })


@app.route("/api/health")
def api_health():
    try:
        v = db.scalar("SELECT VERSION()")
        n = db.scalar("SELECT COUNT(*) FROM part")
        return ok({"mysql": v, "parts": n})
    except Exception as e:
        return fail("数据库不可用：" + db_error(e), 503)


# ------------------------------------------------------------------ 总览
@app.route("/api/dashboard/summary")
@api_login_required
@require_module("dashboard")
def api_dashboard():
    ym = db.scalar("SELECT DATE_FORMAT(CURDATE(), '%%Y-%%m')")
    # 库管员只看自己仓；其他人看全公司。下面每一条统计都带同一个范围条件。
    ids = keeper_wh_ids()
    if ids is None:
        if session.get("role_code") == "requester":
            # 领料人看所有启用仓，停用仓不计入
            stock_value = db.scalar(
                """SELECT IFNULL(SUM(ps.quantity * p.unit_price),0)
                   FROM part_stock ps
                   JOIN part p ON p.id = ps.part_id
                   JOIN warehouse w ON w.id = ps.warehouse_id
                   WHERE w.status = 1""")
        else:
            stock_value = db.scalar("SELECT IFNULL(SUM(amount),0) FROM v_stock_value")
    else:
        w, a = wh_scope("ps.warehouse_id")
        stock_value = db.scalar(
            """SELECT IFNULL(SUM(ps.quantity * p.unit_price),0)
               FROM part_stock ps JOIN part p ON p.id = ps.part_id
               WHERE 1=1""" + w, a, default=0)

    w, a = wh_scope("warehouse_id")
    w += enabled_read_scope("warehouse_id")
    below = db.scalar("SELECT COUNT(*) FROM v_part_stock WHERE below_safety = 1" + w, a, default=0)

    w, a = wh_scope("warehouse_id")
    if session.get("role_code") == "requester":
        w += " AND requester_id = %s"
        a.append(session["uid"])
    pending = db.scalar("SELECT COUNT(*) FROM requisition WHERE status = '待审核'" + w, a, default=0)

    w, a = wh_scope("warehouse_id", [ym])
    month_cost = db.scalar(
        "SELECT IFNULL(SUM(amount),0) FROM v_consumption_monthly WHERE ym = %s" + w, a, default=0)

    # 流水是审计台账：无权限角色连数据都不返回，不用空表冒充“没有流水”。
    role = session.get("role_code")
    flow_allowed = sec.has_perm("stock_log.read", role)
    flow = []
    if flow_allowed:
        w, a = wh_scope("l.warehouse_id")
        if role == "supervisor":
            w += " AND l.warehouse_id IN (SELECT id FROM warehouse WHERE status = 1)"
        # 管理员显示真实姓名；主管/库管员只显示登录账号，不返回真实姓名。
        operator_expr = "IFNULL(u.real_name,'系统')" if role == "admin" else "IFNULL(u.username,'系统')"
        flow = db.query(
            """SELECT DATE_FORMAT(l.log_time,'%%m-%%d %%H:%%i') AS t,
                      l.warehouse_id, p.part_code, p.part_name, l.change_type, l.change_qty, l.after_qty,
                      """ + operator_expr + """ AS operator
               FROM stock_log l
               JOIN part p ON p.id = l.part_id
               LEFT JOIN sys_user u ON u.id = l.operator_id
               WHERE 1=1""" + w + " ORDER BY l.log_time DESC, l.id DESC LIMIT 6", a)

    w, a = wh_scope("r.warehouse_id")
    if session.get("role_code") == "requester":
        w += " AND r.requester_id = %s"
        a.append(session["uid"])
    todo = db.query(
        """SELECT r.req_no, r.work_order_no, r.equipment_no, r.total_amount, r.status,
                  IFNULL(u.real_name,'—') AS requester
           FROM requisition r LEFT JOIN sys_user u ON u.id = r.requester_id
           WHERE r.status = '待审核'""" + w + " ORDER BY r.apply_time LIMIT 4", a)

    w, a = wh_scope("warehouse_id")
    w += enabled_read_scope("warehouse_id")
    alerts = db.query(
        """SELECT part_code, part_name, unit, quantity, safety_stock,
                  (safety_stock - quantity) AS gap
           FROM v_part_stock WHERE below_safety = 1""" + w + " ORDER BY gap DESC LIMIT 4", a)

    w, a = wh_scope("warehouse_id", [ym])
    top = db.query(
        """SELECT part_code, part_name, unit, qty, amount FROM v_consumption_monthly
           WHERE ym = %s""" + w + " ORDER BY qty DESC LIMIT 4", a)

    return ok({
        "ym": ym, "stock_value": stock_value, "below": below,
        "pending": pending, "month_cost": month_cost,
        "flow_allowed": flow_allowed, "flow": flow, "todo": todo, "alerts": alerts, "top": top,
        "top_max": max([abs(float(r["qty"])) for r in top], default=1) if top else 1,
    })


# ------------------------------------------------------------------ 基础数据
# 零件列表允许排序的列（白名单：键 -> 真实列名）
PART_SORTS = {
    "code":      "p.part_code",
    "name":      "p.part_name",
    "cat":       "c.cat_name",
    "safety":    "p.safety_stock",
    "unit_price": "p.unit_price",
    "updated":   "p.updated_at",
}


@app.route("/api/parts")
@api_login_required
@require_module("master")
def api_parts():
    kw = (request.args.get("keyword") or "").strip()
    cat = request.args.get("category_id", type=int)
    base = """SELECT p.id, p.part_code, p.part_name, p.category_id, p.spec, p.unit,
                     p.safety_stock, p.unit_price, p.status, c.cat_name
              FROM part p JOIN parts_category c ON c.id = p.category_id WHERE 1=1"""
    where, args = "", []
    if kw:
        where += " AND (p.part_code LIKE %s OR p.part_name LIKE %s)"
        args += ["%" + kw + "%", "%" + kw + "%"]
    if cat:
        where += " AND p.category_id = %s"
        args.append(cat)

    # 表头排序：只接受白名单字段，避免拼串注入；同值时用编码兜底，保证翻页/重复请求顺序稳定
    sort = (request.args.get("sort") or "").strip()
    order = " ORDER BY p.part_code"
    if sort in PART_SORTS:
        order = " ORDER BY %s %s, p.part_code ASC" % (
            PART_SORTS[sort], "DESC" if (request.args.get("dir") or "").lower() == "desc" else "ASC")

    total = db.scalar(
        "SELECT COUNT(*) FROM part p JOIN parts_category c ON c.id = p.category_id WHERE 1=1" + where,
        args, default=0)
    rows = db.query(base + where + order + " LIMIT 200", args)
    # 用响应头把总条数带出去：JSON 主体仍是数组，老调用方不受影响
    return list_resp(rows, total)


# 类别列表允许排序的列（白名单）。注意：排序只在"同级"之间做——
# 一级类别排一级的，二级类别仍紧跟在自己的父级下面，不会把树拉平。
CAT_SORTS = {
    "code": "cat_code",
    "name": "cat_name",
    "sort": "sort_no",
}


@app.route("/api/categories")
@api_login_required
def api_categories():
    rows = db.query(
        """SELECT c.id, c.cat_code, c.cat_name, c.level, c.parent_id, c.sort_no,
                  COALESCE(pc.sort_no, c.sort_no) AS root_sort,
                  COALESCE(pc.id, c.id) AS root_id
           FROM parts_category c
           LEFT JOIN parts_category pc ON pc.id = c.parent_id""")

    sort = (request.args.get("sort") or "").strip()
    if sort in CAT_SORTS:
        key = CAT_SORTS[sort]
        desc = (request.args.get("dir") or "").lower() == "desc"
        roots = [r for r in rows if r["level"] == 1]
        kids = {}
        for r in rows:
            if r["level"] == 2:
                kids.setdefault(r["parent_id"], []).append(r)
        roots.sort(key=lambda r: (r[key], r["id"]), reverse=desc)
        out = []
        for root in roots:
            out.append(root)
            children = kids.pop(root["id"], [])
            children.sort(key=lambda r: (r[key], r["id"]), reverse=desc)
            out.extend(children)
        # 防御：理论上没有孤儿二级，真出现也排在最后，不丢数据
        for rest in kids.values():
            rest.sort(key=lambda r: (r[key], r["id"]), reverse=desc)
            out.extend(rest)
        return ok(out)

    # 默认：一级按排序号成组，二级紧跟父级，组内再按排序号
    rows.sort(key=lambda r: (r["root_sort"], r["root_id"], r["level"], r["sort_no"], r["id"]))
    return ok(rows)


@app.route("/api/warehouses")
@api_login_required
def api_warehouses():
    w, a = wh_scope("w.id")
    if session.get("role_code") == "requester":
        w += " AND w.status = 1"
    return ok(db.query(
        """SELECT w.id, w.wh_code, w.wh_name, w.address, w.status,
                  w.keeper_id, IFNULL(u.real_name, '—') AS keeper_name
           FROM warehouse w LEFT JOIN sys_user u ON u.id = w.keeper_id
           WHERE 1=1""" + w + " ORDER BY w.wh_code", a))


@app.route("/api/suppliers")
@api_login_required
@require_module("master")
def api_suppliers():
    return ok(db.query(
        """SELECT id, supplier_code, supplier_name, contact_person, phone,
                  credit_level, status FROM supplier ORDER BY supplier_code"""))


# ------------------------------------------------------------------ 采购
@app.route("/api/purchases")
@api_login_required
@require_module("purchase")
def api_purchases():
    orders = db.query(
        """SELECT o.id, o.order_no, s.supplier_name, o.total_amount, o.status, o.order_date,
                  IFNULL((SELECT SUM(received_qty) FROM purchase_item WHERE order_id=o.id),0) AS received,
                  IFNULL((SELECT SUM(quantity)     FROM purchase_item WHERE order_id=o.id),0) AS qty
           FROM purchase_order o JOIN supplier s ON s.id = o.supplier_id
           ORDER BY o.order_date DESC, o.id DESC LIMIT 8""")
    return ok({"orders": orders})


@app.route("/api/purchases/<int:oid>")
@api_login_required
@require_module("purchase")
def api_purchase_detail(oid):
    head = db.query_one(
        """SELECT o.id, o.order_no, s.supplier_name, o.status, o.order_date,
                  o.total_amount FROM purchase_order o
           JOIN supplier s ON s.id=o.supplier_id WHERE o.id=%s""", (oid,))
    if not head:
        return fail("采购单不存在", 404)
    items = db.query(
        """SELECT i.part_id, p.part_code, p.part_name, p.unit, i.quantity, i.received_qty,
                  i.unit_price, i.amount
           FROM purchase_item i JOIN part p ON p.id=i.part_id
           WHERE i.order_id=%s ORDER BY i.id""", (oid,))
    return ok({"head": head, "items": items})


@app.route("/api/purchases/<int:oid>/receive", methods=["POST"])
@api_login_required
@require_perm("purchase.receive")
def api_purchase_receive(oid):
    b = request.get_json(silent=True) or request.form
    try:
        part_id = int(b.get("part_id"))
        wh_id = int(b.get("warehouse_id") or session.get("warehouse_id") or 1)
        qty = Decimal(str(b.get("qty")))
    except Exception:
        return fail("参数不完整：part_id / warehouse_id / qty")
    if not wh_allowed(wh_id):
        return fail("无权入库到该仓库：库管员只能操作自己负责的仓库", 403)
    if not wh_enabled(wh_id):
        return fail("仓库已停用，只能查看，不能入库", 403)
    try:
        db.call_proc("sp_receive_purchase", (oid, part_id, wh_id, qty, session["uid"]))
    except Exception as e:
        return fail(db_error(e))
    return ok({"order_id": oid, "part_id": part_id, "qty": float(qty)}, "入库成功，已写库存流水")


@app.route("/api/supplies/compare")
@api_login_required
@require_module("purchase")
def api_compare():
    part_id = request.args.get("part_id", type=int)
    if not part_id:
        part_id = db.scalar("SELECT part_id FROM supply GROUP BY part_id ORDER BY COUNT(*) DESC LIMIT 1", default=None)
    if not part_id:
        return ok({"part": None, "rows": []})
    part = db.query_one("SELECT id, part_code, part_name, spec FROM part WHERE id=%s", (part_id,))
    rows = db.query(
        """SELECT s.supplier_name, s.credit_level, v.supply_price, v.lead_time_days,
                  v.min_order_qty, v.effective_date
           FROM v_supply_latest v JOIN supplier s ON s.id = v.supplier_id
           WHERE v.part_id = %s AND s.status = 1 ORDER BY v.supply_price ASC""", (part_id,))
    return ok({"part": part, "rows": rows})


# ------------------------------------------------------------------ 领用
@app.route("/api/requisitions")
@api_login_required
@require_module("requisition")
def api_requisitions():
    role = session.get("role_code")
    sql = """SELECT r.id, r.req_no, r.work_order_no, r.equipment_no,
                    IFNULL(u.real_name,'—') AS requester, r.total_amount, r.status,
                    DATE_FORMAT(r.apply_time,'%%m-%%d %%H:%%i') AS apply_time
             FROM requisition r LEFT JOIN sys_user u ON u.id = r.requester_id
             WHERE 1=1"""
    args = []
    # 领料人只看自己的单据；库管员只看自己仓的单据（行级范围：MySQL 无 RLS，应用层拼 WHERE）
    if role == "requester":
        sql += " AND r.requester_id = %s"
        args.append(session["uid"])
    scope, args = wh_scope("r.warehouse_id", args)
    sql += scope
    sql += " ORDER BY r.apply_time DESC, r.id DESC LIMIT 10"
    rows = db.query(sql, args)
    return ok({"rows": rows})


@app.route("/api/requisitions/<int:rid>")
@api_login_required
@require_module("requisition")
def api_requisition_detail(rid):
    head = db.query_one(
        """SELECT r.id, r.req_no, r.work_order_no, r.equipment_no, r.status,
                  r.warehouse_id, r.requester_id, w.wh_name, r.total_amount,
                  IFNULL(u.real_name,'—') AS requester
           FROM requisition r
           LEFT JOIN sys_user u ON u.id = r.requester_id
           LEFT JOIN warehouse w ON w.id = r.warehouse_id
           WHERE r.id = %s""", (rid,))
    if not head:
        return fail("领用单不存在", 404)
    # 行级范围：领料人只能看自己的单；库管员只能看自己仓的单
    if session.get("role_code") == "requester" and head["requester_id"] != session["uid"]:
        return fail("领用单不存在", 404)
    if not wh_allowed(head["warehouse_id"]):
        return fail("领用单不存在", 404)
    items = db.query(
        """SELECT ri.part_id, p.part_code, p.part_name, p.unit, ri.quantity,
                  ri.unit_price, ri.amount
           FROM req_item ri JOIN part p ON p.id = ri.part_id
           WHERE ri.requisition_id = %s ORDER BY ri.id""", (rid,))
    # 领料人不能看全局流水，但可以在自己的单据里看本单出入库；不返回操作人。
    # 其他有 stock_log.read 的角色可看本单流水；主管仍受“仅启用仓”限制。
    role = session.get("role_code")
    logs = []
    if role == "requester":
        logs = db.query(
            """SELECT DATE_FORMAT(l.log_time,'%%m-%%d %%H:%%i') AS t,
                      p.part_code, p.part_name, l.change_type, l.change_qty
               FROM stock_log l JOIN part p ON p.id = l.part_id
               WHERE l.biz_type='requisition' AND l.biz_id=%s
               ORDER BY l.log_time, l.id""", (rid,))
    elif sec.has_perm("stock_log.read", role) and (role != "supervisor" or wh_enabled(head["warehouse_id"])):
        operator_expr = "IFNULL(u.real_name,'系统')" if role == "admin" else "IFNULL(u.username,'系统')"
        logs = db.query(
            """SELECT DATE_FORMAT(l.log_time,'%%m-%%d %%H:%%i') AS t,
                      p.part_code, p.part_name, l.change_type, l.change_qty,
                      """ + operator_expr + """ AS operator
               FROM stock_log l JOIN part p ON p.id = l.part_id
               LEFT JOIN sys_user u ON u.id = l.operator_id
               WHERE l.biz_type='requisition' AND l.biz_id=%s
               ORDER BY l.log_time, l.id""", (rid,))
    return ok({"head": head, "items": items, "logs": logs})


@app.route("/api/requisitions/<int:rid>/approve", methods=["POST"])
@api_login_required
@require_perm("requisition.approve")
def api_requisition_approve(rid):
    try:
        db.call_proc("sp_issue_requisition", (rid, session["uid"]))
    except Exception as e:
        return fail(db_error(e))
    return ok({"requisition_id": rid}, "已审核发料，库存已扣减并写流水")


@app.route("/api/requisitions/<int:rid>/reverse", methods=["POST"])
@api_login_required
@require_perm("requisition.approve")
def api_requisition_reverse(rid):
    """冲销退回：已发料 -> 已冲销，整单全额把库存加回，写「领用退回」流水。"""
    try:
        db.call_proc("sp_reverse_requisition", (rid, session["uid"]))
    except Exception as e:
        return fail(db_error(e))
    return ok({"requisition_id": rid}, "已冲销，库存已加回并写「领用退回」流水")


# ------------------------------------------------------------------ 库存
# 库存列表允许排序的列（白名单：键 -> v_part_stock 的真实列名）
STOCK_SORTS = {
    "code":   "part_code",
    "name":   "part_name",
    "wh":     "wh_name",
    "cat":    "cat_name",
    "qty":    "quantity",
    "safety": "safety_stock",
    "status": "below_safety",
}


@app.route("/api/stock")
@api_login_required
@require_module("stock")
def api_stock():
    kw = (request.args.get("keyword") or "").strip()
    wh = request.args.get("warehouse_id", type=int)
    only = (request.args.get("below_safety") or "") == "1"

    where, args = " WHERE 1=1", []
    if kw:
        where += " AND (part_code LIKE %s OR part_name LIKE %s)"
        args += ["%" + kw + "%", "%" + kw + "%"]
    if wh:
        where += " AND warehouse_id = %s"
        args.append(wh)
    if only:
        where += " AND below_safety = 1"
    # 库管员只看自己仓；领料人可看所有启用仓（停用仓不展示）
    scope, args = wh_scope("warehouse_id", args)
    where += scope
    where += enabled_read_scope("warehouse_id")

    sort = (request.args.get("sort") or "").strip()
    order = " ORDER BY part_code, wh_code"
    if sort in STOCK_SORTS:
        order = " ORDER BY %s %s, part_code ASC, wh_code ASC" % (
            STOCK_SORTS[sort], "DESC" if (request.args.get("dir") or "").lower() == "desc" else "ASC")

    total = db.scalar("SELECT COUNT(*) FROM v_part_stock" + where, args, default=0)
    rows = db.query(
        """SELECT part_id, part_code, part_name, wh_code, wh_name, warehouse_id, quantity,
                  safety_stock, below_safety, unit, cat_name
           FROM v_part_stock""" + where + order + " LIMIT 300", args)
    # 保持原来的 {"rows": [...]} 形状，总条数照旧走 X-Total 响应头
    resp = ok({"rows": rows})
    resp.headers["X-Total"] = str(total)
    return resp


@app.route("/api/stock/alerts")
@api_login_required
@require_module("stock")
def api_stock_alerts():
    """库存预警。type=low（默认）低于安全库存；type=slow 长期没有动碰。
    对应模板 2.2「低于安全库存或长期无动碰的零件预警」。"""
    kind = (request.args.get("type") or "low").strip()
    days_arg = request.args.get("days", type=int)
    days = 90 if days_arg is None else max(0, days_arg)
    w, a = wh_scope("warehouse_id")
    w += enabled_read_scope("warehouse_id")
    if kind == "slow":
        return ok(db.query(
            """SELECT part_code, part_name, wh_name, quantity,
                      no_move_days, last_move_time, stock_amount
           FROM v_stock_slow
           WHERE quantity > 0 AND (no_move_days >= %s OR last_move_time IS NULL)""" + w +
            " ORDER BY stock_amount DESC LIMIT 50", [days] + a))
    return ok(db.query(
        """SELECT part_code, part_name, wh_name, quantity, safety_stock,
                  (safety_stock - quantity) AS gap
           FROM v_part_stock WHERE below_safety = 1""" + w +
        " ORDER BY gap DESC LIMIT 50", a))



@app.route("/api/stock/check", methods=["POST"])
@api_login_required
@require_perm("stock.check")
def api_stock_check():
    b = request.get_json(silent=True) or request.form
    try:
        wh_id = int(b.get("warehouse_id"))
        part_id = int(b.get("part_id"))
        new_qty = Decimal(str(b.get("new_qty")))
    except Exception:
        return fail("参数不完整：warehouse_id / part_id / new_qty")
    if not wh_allowed(wh_id):
        return fail("无权操作该仓库：库管员只能盘点自己负责的仓库", 403)
    if not wh_enabled(wh_id):
        return fail("仓库已停用，只能查看，不能盘点", 403)
    try:
        db.call_proc("sp_adjust_stock", (wh_id, part_id, new_qty, session["uid"]))
    except Exception as e:
        return fail(db_error(e))
    return ok({"warehouse_id": wh_id, "part_id": part_id, "new_qty": float(new_qty)},
              "盘点已调整，差异已写流水")


# ------------------------------------------------------------------ 报表
@app.route("/api/reports/stock-value")
@api_login_required
@require_module("report")
def api_report_value():
    """库存资金分析：按类别金额 + 呆滞金额占比 + 年周转率。
    呆滞口径：某仓某零件 90 天没动碰（或从未动碰）且库存 > 0。
    周转率口径：近 12 个月领用消耗金额 ÷ 当前库存金额（次/年）。"""
    rows = db.query(
        "SELECT cat_id, cat_name, qty, amount FROM v_stock_value ORDER BY amount DESC")
    total = sum(float(r["amount"]) for r in rows)
    slow = db.query_one(
        """SELECT IFNULL(SUM(stock_amount), 0) AS amt, COUNT(*) AS cnt
           FROM v_stock_slow
           WHERE quantity > 0 AND (no_move_days >= 90 OR last_move_time IS NULL)""") or {}
    slow_amt = float(slow.get("amt") or 0)
    t = date.today()
    y, m = t.year, t.month - 11
    while m <= 0:
        m += 12
        y -= 1
    start_ym = "%04d-%02d" % (y, m)
    year_cons = float(db.scalar(
        "SELECT IFNULL(SUM(amount), 0) FROM v_consumption_monthly WHERE ym >= %s",
        (start_ym,), default=0))
    return ok({"rows": rows, "total": total,
               "max": max([float(r["amount"]) for r in rows], default=1) if rows else 1,
               "slow_amount": slow_amt,
               "slow_count": int(slow.get("cnt") or 0),
               "slow_ratio": (slow_amt / total) if total else 0,
               "year_consumption": year_cons,
               "turnover": round((year_cons / total), 2) if total else 0})


@app.route("/api/reports/consumption")
@api_login_required
@require_module("report")
def api_report_consumption():
    """消耗统计：按期间（必填口径，默认本月）+ 可选类别过滤，给出
    零件明细与按类别汇总两段数据，对应模板 2.2「按零件/类别/期间统计消耗量与金额」。"""
    ym = request.args.get("ym") or db.scalar("SELECT DATE_FORMAT(CURDATE(), '%%Y-%%m')")
    cat = request.args.get("category_id", type=int)
    where, args = " WHERE v.ym = %s", [ym]
    if cat:
        where += " AND p.category_id = %s"
        args.append(cat)
    rows = db.query(
        """SELECT v.part_code, v.part_name, v.unit, v.qty, v.amount,
                  p.category_id, c.cat_name
           FROM v_consumption_monthly v
           JOIN part p ON p.id = v.part_id
           JOIN parts_category c ON c.id = p.category_id""" + where +
        " ORDER BY v.qty DESC", args)
    cats = db.query(
        """SELECT c.id AS category_id, c.cat_name,
                  SUM(v.qty) AS qty, SUM(v.amount) AS amount
           FROM v_consumption_monthly v
           JOIN part p ON p.id = v.part_id
           JOIN parts_category c ON c.id = p.category_id
           WHERE v.ym = %s
           GROUP BY c.id, c.cat_name ORDER BY amount DESC""", (ym,))
    total = sum(float(r["amount"]) for r in rows)
    return ok({"ym": ym, "rows": rows[:8], "count": len(rows), "cats": cats,
               "total": total,
               "max": max([abs(float(r["qty"])) for r in rows], default=1) if rows else 1,
               "category_id": cat})



# ==================================================================
# 阶段 4 收尾：主数据维护 + 单据创建（把原型页面接到真实表）
# ==================================================================
def _friendly(e):
    """把常见数据库报错翻成能给使用者看的话。"""
    m = db_error(e)
    low = m.lower()
    if "duplicate entry" in low:
        return "唯一编码重复，请换一个再试"
    if "foreign key constraint fails" in low:
        return "已被其他数据引用，不能删除"
    if "check constraint" in low:
        return "数据不满足约束：" + m
    if "cannot be null" in low:
        return "必填字段不能为空"
    if "out of range" in low:
        return "数值超出允许范围"
    return m


def _body():
    return request.get_json(silent=True) or request.form


def _keeper_id(b):
    """解析“负责库管员”字段：空 = 不指定；非空则必须是库管员账号。"""
    v = b.get("keeper_id")
    if v in (None, "", "0", 0):
        return None
    kid = int(v)
    row = db.query_one(
        """SELECT u.id FROM sys_user u JOIN sys_role r ON r.id = u.role_id
           WHERE u.id = %s AND r.role_code = 'keeper'""", (kid,))
    if not row:
        raise ValueError("keeper_id")
    return kid


def _dec(v, name, default=None):
    if v in (None, ""):
        if default is None:
            raise ValueError(name)
        return Decimal(str(default))
    return Decimal(str(v))


def _int(v, name, default=None):
    if v in (None, ""):
        if default is None:
            raise ValueError(name)
        return int(default)
    return int(v)


def _next_no(prefix, table, col):
    """生成 前缀+日期+3 位流水 的单号，如 PO20261206001。"""
    today = date.today().strftime("%Y%m%d")
    like = prefix + today + "%"
    seq = db.scalar(
        "SELECT IFNULL(MAX(CAST(RIGHT(%s, 3) AS UNSIGNED)), 0) FROM " % col +
        table + " WHERE " + col + " LIKE %s", (like,), default=0)
    return "%s%s%03d" % (prefix, today, int(seq) + 1)


# ------------------------------------------------------------------ 下拉选项
@app.route("/api/options")
@api_login_required
def api_options():
    """表单下拉用（登录即可，不要求 master 模块——领料人建单也要选零件/仓库）。"""
    # 库管员的仓库下拉只给自己的仓（含已停用的，至少让他知道自己在哪个仓）；
    # 其他角色仍只列启用中的仓。
    ids = keeper_wh_ids()
    if ids is None:
        wh_sql = "SELECT id, wh_code, wh_name FROM warehouse WHERE status = 1 ORDER BY wh_code"
        wh_args = []
    else:
        ph = ",".join(["%s"] * len(ids)) if ids else "0"
        wh_sql = ("SELECT id, wh_code, wh_name FROM warehouse WHERE id IN (" + ph +
                  ") ORDER BY wh_code")
        wh_args = ids
    return ok({
        "parts": db.query(
            """SELECT p.id, p.part_code, p.part_name, p.spec, p.unit,
                      p.unit_price, p.safety_stock, c.cat_name
               FROM part p JOIN parts_category c ON c.id = p.category_id
               WHERE p.status = 1 ORDER BY p.part_code"""),
        "warehouses": db.query(wh_sql, wh_args),
        "suppliers": db.query(
            "SELECT id, supplier_code, supplier_name, credit_level FROM supplier WHERE status = 1 ORDER BY supplier_code"),
        "categories": db.query(
            """SELECT c.id, c.cat_code, c.cat_name, c.level, c.parent_id
               FROM parts_category c
               LEFT JOIN parts_category pc ON pc.id = c.parent_id
               ORDER BY COALESCE(pc.sort_no, c.sort_no), COALESCE(pc.id, c.id),
                        c.level, c.sort_no, c.id"""),
        # 仓库表单里选“负责库管员”用
        "keepers": db.query(
            """SELECT u.id, u.real_name FROM sys_user u
               JOIN sys_role r ON r.id = u.role_id
               WHERE r.role_code = 'keeper' AND u.status = 1 ORDER BY u.id"""),
    })


# ------------------------------------------------------------------ 仓库
@app.route("/api/warehouses", methods=["POST"])
@api_login_required
@require_perm("master.write")
def api_warehouse_create():
    b = _body()
    code, name = (b.get("wh_code") or "").strip(), (b.get("wh_name") or "").strip()
    if not code or not name:
        return fail("仓库编码和仓库名称必填")
    try:
        keeper_id = _keeper_id(b)
    except ValueError:
        return fail("负责库管员不存在或不是库管员角色")
    try:
        db.execute(
            """INSERT INTO warehouse(wh_code, wh_name, address, status, keeper_id, remark)
               VALUES(%s,%s,%s,%s,%s,%s)""",
            (code, name, (b.get("address") or "").strip() or None,
             _int(b.get("status"), "status", 1), keeper_id,
             (b.get("remark") or "").strip() or None))
    except Exception as e:
        return fail(_friendly(e))
    return ok(None, "仓库已新增")


@app.route("/api/warehouses/<int:wid>", methods=["PUT", "DELETE"])
@api_login_required
@require_perm("master.write")
def api_warehouse_edit(wid):
    if request.method == "DELETE":
        try:
            db.execute("DELETE FROM warehouse WHERE id=%s", (wid,))
        except Exception as e:
            return fail(_friendly(e))
        return ok(None, "仓库已删除")
    b = _body()
    name = (b.get("wh_name") or "").strip()
    if not name:
        return fail("仓库名称必填")
    try:
        keeper_id = _keeper_id(b)
    except ValueError:
        return fail("负责库管员不存在或不是库管员角色")
    try:
        db.execute(
            """UPDATE warehouse SET wh_code=%s, wh_name=%s, address=%s, status=%s,
                      keeper_id=%s, remark=%s
               WHERE id=%s""",
            ((b.get("wh_code") or "").strip(), name, (b.get("address") or "").strip() or None,
             _int(b.get("status"), "status", 1), keeper_id,
             (b.get("remark") or "").strip() or None, wid))
    except Exception as e:
        return fail(_friendly(e))
    return ok(None, "仓库已保存")


# ------------------------------------------------------------------ 零件类别
@app.route("/api/categories", methods=["POST"])
@api_login_required
@require_perm("master.write")
def api_category_create():
    b = _body()
    level = _int(b.get("level"), "level", 1)
    parent = _int(b.get("parent_id"), "parent_id", None) if b.get("parent_id") else None
    if level == 1 and parent:
        return fail("一级类别不能有上级")
    if level == 2 and not parent:
        return fail("二级类别必须选择上级类别")
    if level == 2:
        pr = db.query_one("SELECT level FROM parts_category WHERE id=%s", (parent,))
        if not pr or int(pr["level"]) != 1:
            return fail("二级类别的上级必须是一级类别，不能再形成第三级")
    try:
        db.execute(
            """INSERT INTO parts_category(parent_id, cat_code, cat_name, level, sort_no, remark)
               VALUES(%s,%s,%s,%s,%s,%s)""",
            (parent, (b.get("cat_code") or "").strip(), (b.get("cat_name") or "").strip(),
             level, _int(b.get("sort_no"), "sort_no", 0), (b.get("remark") or "").strip() or None))
    except Exception as e:
        return fail(_friendly(e))
    return ok(None, "类别已新增")


@app.route("/api/categories/<int:cid>", methods=["PUT", "DELETE"])
@api_login_required
@require_perm("master.write")
def api_category_edit(cid):
    if request.method == "DELETE":
        used = db.scalar("SELECT COUNT(*) FROM part WHERE category_id=%s", (cid,))
        child = db.scalar("SELECT COUNT(*) FROM parts_category WHERE parent_id=%s", (cid,))
        if used or child:
            return fail("该类别下还有零件或子类别，不能删除")
        try:
            db.execute("DELETE FROM parts_category WHERE id=%s", (cid,))
        except Exception as e:
            return fail(_friendly(e))
        return ok(None, "类别已删除")
    b = _body()
    level = _int(b.get("level"), "level", 1)
    parent = _int(b.get("parent_id"), "parent_id", None) if b.get("parent_id") else None
    if level == 1 and parent:
        return fail("一级类别不能有上级")
    if level == 2 and not parent:
        return fail("二级类别必须选择上级类别")
    if parent == cid:
        return fail("上级类别不能选自己")
    if level == 2:
        pr = db.query_one("SELECT level FROM parts_category WHERE id=%s", (parent,))
        if not pr or int(pr["level"]) != 1:
            return fail("二级类别的上级必须是一级类别，不能再形成第三级")
        if db.scalar("SELECT COUNT(*) FROM parts_category WHERE parent_id=%s", (cid,)):
            return fail("该类别已有子类，不能改成二级，否则会形成第三级")
    try:
        db.execute(
            """UPDATE parts_category SET parent_id=%s, cat_code=%s, cat_name=%s,
                      level=%s, sort_no=%s, remark=%s WHERE id=%s""",
            (parent, (b.get("cat_code") or "").strip(), (b.get("cat_name") or "").strip(),
             level, _int(b.get("sort_no"), "sort_no", 0), (b.get("remark") or "").strip() or None, cid))
    except Exception as e:
        return fail(_friendly(e))
    return ok(None, "类别已保存")


# ------------------------------------------------------------------ 零件
# 编码规则：字母/数字/短横线组成的类别与名称段 + 末尾数字流水号，例如 C-FAST-BOLT-0001。
PART_CODE_RE = re.compile(r"^[A-Z0-9]+(?:-[A-Z0-9]+)*-\d+$")


def _valid_part_code(code):
    return bool(PART_CODE_RE.fullmatch(code or ""))


@app.route("/api/parts", methods=["POST"])
@api_login_required
@require_perm("master.write")
def api_part_create():
    b = _body()
    code = (b.get("part_code") or "").strip().upper()
    if not _valid_part_code(code):
        return fail("零件编码须由大写字母、数字和短横线组成，并以数字流水号结尾，例如 C-FAST-BOLT-0002")
    try:
        category_id = _int(b.get("category_id"), "category_id")
    except ValueError:
        return fail("请选择零件类别")
    cat = db.query_one("SELECT cat_code FROM parts_category WHERE id=%s", (category_id,))
    if not cat:
        return fail("零件类别不存在")
    if not code.startswith(cat["cat_code"] + "-"):
        return fail("零件编码须以所选类别编码开头，例如 %s-0001" % cat["cat_code"])
    try:
        db.execute(
            """INSERT INTO part(part_code, part_name, category_id, spec, unit,
                      safety_stock, unit_price, status, remark)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (code, (b.get("part_name") or "").strip(),
             category_id, (b.get("spec") or "").strip() or None,
             (b.get("unit") or "").strip(), _dec(b.get("safety_stock"), "safety_stock", 0),
             _dec(b.get("unit_price"), "unit_price", 0), _int(b.get("status"), "status", 1),
             (b.get("remark") or "").strip() or None))
    except ValueError:
        return fail("请填写完整：零件编码 / 名称 / 类别 / 单位")
    except Exception as e:
        return fail(_friendly(e))
    return ok(None, "零件已新增")


@app.route("/api/parts/<int:pid>", methods=["PUT", "DELETE"])
@api_login_required
@require_perm("master.write")
def api_part_edit(pid):
    if request.method == "DELETE":
        refs = db.scalar(
            """SELECT (SELECT COUNT(*) FROM part_stock WHERE part_id=%s)
                    + (SELECT COUNT(*) FROM purchase_item WHERE part_id=%s)
                    + (SELECT COUNT(*) FROM req_item WHERE part_id=%s)
                    + (SELECT COUNT(*) FROM supply WHERE part_id=%s)
                    + (SELECT COUNT(*) FROM bom WHERE parent_part_id=%s OR component_part_id=%s)""",
            (pid, pid, pid, pid, pid, pid))
        if refs:
            return fail("该零件已有库存或单据引用，不能删除；请把状态改为「停用」")
        try:
            db.execute("DELETE FROM part WHERE id=%s", (pid,))
        except Exception as e:
            return fail(_friendly(e))
        return ok(None, "零件已删除")
    b = _body()
    raw_code = (b.get("part_code") or "").strip()
    old = db.query_one("SELECT part_code, category_id FROM part WHERE id=%s", (pid,))
    if not old:
        return fail("零件不存在", 404)
    try:
        category_id = _int(b.get("category_id"), "category_id")
    except ValueError:
        return fail("请选择零件类别")
    cat = db.query_one("SELECT cat_code FROM parts_category WHERE id=%s", (category_id,))
    if not cat:
        return fail("零件类别不存在")
    # 历史手工编码和原类别都不变时允许改其他字段；改编码或换类别则必须遵守完整规则。
    code = old["part_code"] if raw_code == old["part_code"] else raw_code.upper()
    unchanged_identity = code == old["part_code"] and category_id == old["category_id"]
    if not unchanged_identity:
        if not _valid_part_code(code):
            return fail("零件编码须由大写字母、数字和短横线组成，并以数字流水号结尾，例如 C-FAST-BOLT-0002")
        if not code.startswith(cat["cat_code"] + "-"):
            return fail("零件编码须以所选类别编码开头，例如 %s-0001" % cat["cat_code"])
    try:
        db.execute(
            """UPDATE part SET part_code=%s, part_name=%s, category_id=%s, spec=%s, unit=%s,
                      safety_stock=%s, unit_price=%s, status=%s, remark=%s WHERE id=%s""",
            (code, (b.get("part_name") or "").strip(),
             category_id, (b.get("spec") or "").strip() or None,
             (b.get("unit") or "").strip(), _dec(b.get("safety_stock"), "safety_stock", 0),
             _dec(b.get("unit_price"), "unit_price", 0), _int(b.get("status"), "status", 1),
             (b.get("remark") or "").strip() or None, pid))
    except ValueError:
        return fail("请填写完整：零件编码 / 名称 / 类别 / 单位")
    except Exception as e:
        return fail(_friendly(e))
    return ok(None, "零件已保存")


# ------------------------------------------------------------------ 供应商
@app.route("/api/suppliers", methods=["POST"])
@api_login_required
@require_perm("master.write")
def api_supplier_create():
    b = _body()
    code, name = (b.get("supplier_code") or "").strip(), (b.get("supplier_name") or "").strip()
    if not code or not name:
        return fail("供应商编码和名称必填")
    try:
        db.execute(
            """INSERT INTO supplier(supplier_code, supplier_name, contact_person, phone, email,
                      credit_level, address, status, remark)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (code, name, (b.get("contact_person") or "").strip() or None,
             (b.get("phone") or "").strip() or None, (b.get("email") or "").strip() or None,
             _int(b.get("credit_level"), "credit_level", 3), (b.get("address") or "").strip() or None,
             _int(b.get("status"), "status", 1), (b.get("remark") or "").strip() or None))
    except Exception as e:
        return fail(_friendly(e))
    return ok(None, "供应商已新增")


@app.route("/api/suppliers/<int:sid>", methods=["PUT", "DELETE"])
@api_login_required
@require_perm("master.write")
def api_supplier_edit(sid):
    if request.method == "DELETE":
        refs = db.scalar(
            """SELECT (SELECT COUNT(*) FROM supply WHERE supplier_id=%s)
                    + (SELECT COUNT(*) FROM purchase_order WHERE supplier_id=%s)""", (sid, sid))
        if refs:
            return fail("该供应商已有供应价或采购单，不能删除；请把状态改为「停用」")
        try:
            db.execute("DELETE FROM supplier WHERE id=%s", (sid,))
        except Exception as e:
            return fail(_friendly(e))
        return ok(None, "供应商已删除")
    b = _body()
    name = (b.get("supplier_name") or "").strip()
    if not name:
        return fail("供应商名称必填")
    try:
        db.execute(
            """UPDATE supplier SET supplier_code=%s, supplier_name=%s, contact_person=%s,
                      phone=%s, email=%s, credit_level=%s, address=%s, status=%s, remark=%s
               WHERE id=%s""",
            ((b.get("supplier_code") or "").strip(), name,
             (b.get("contact_person") or "").strip() or None, (b.get("phone") or "").strip() or None,
             (b.get("email") or "").strip() or None, _int(b.get("credit_level"), "credit_level", 3),
             (b.get("address") or "").strip() or None, _int(b.get("status"), "status", 1),
             (b.get("remark") or "").strip() or None, sid))
    except Exception as e:
        return fail(_friendly(e))
    return ok(None, "供应商已保存")


# ------------------------------------------------------------------ 供应价（价格记录）
# 只记录"某供应商对某零件在某天报的价"，不再在页面上判断"最新/历史"：
# 取哪一条由人工判断（同一零件可能有多家供应商、多家多条记录）。视图 v_supply_latest
# 仍保留给「比价」用，但供应价列表不再依赖它。
SUPPLY_SORTS = {
    "code":     "p.part_code",
    "supplier": "s.supplier_name",
    "price":    "sp.supply_price",
    "date":     "sp.effective_date",
    "lead":     "sp.lead_time_days",
    "moq":      "sp.min_order_qty",
}


@app.route("/api/supplies")
@api_login_required
@require_module("master")
def api_supplies():
    kw = (request.args.get("keyword") or "").strip()
    part_id = request.args.get("part_id", type=int)
    base = """SELECT sp.supplier_id, sp.part_id, sp.effective_date, sp.supply_price,
                     sp.lead_time_days, sp.min_order_qty,
                     s.supplier_code, s.supplier_name, s.credit_level,
                     p.part_code, p.part_name, p.unit
              FROM supply sp
              JOIN supplier s ON s.id = sp.supplier_id
              JOIN part     p ON p.id = sp.part_id
              WHERE 1=1"""
    where, args = "", []
    if kw:
        where += " AND (p.part_code LIKE %s OR p.part_name LIKE %s OR s.supplier_name LIKE %s)"
        args += ["%" + kw + "%"] * 3
    if part_id:
        where += " AND sp.part_id = %s"
        args.append(part_id)

    # 以前按 sp.part_id（内部自增主键）排，和页面上的编码无关，看起来毫无规律；
    # 默认按"零件编码 → 供应商 → 价格记录日期倒序"，同一零件的各供应商记录自然挨在一起
    sort = (request.args.get("sort") or "").strip()
    order = " ORDER BY p.part_code, s.supplier_name, sp.effective_date DESC"
    if sort in SUPPLY_SORTS:
        order = " ORDER BY %s %s, p.part_code ASC, sp.effective_date DESC" % (
            SUPPLY_SORTS[sort], "DESC" if (request.args.get("dir") or "").lower() == "desc" else "ASC")

    total = db.scalar(
        """SELECT COUNT(*) FROM supply sp
           JOIN supplier s ON s.id = sp.supplier_id
           JOIN part     p ON p.id = sp.part_id
           WHERE 1=1""" + where, args, default=0)
    return list_resp(db.query(base + where + order + " LIMIT 300", args), total)


@app.route("/api/supplies/quotes")
@api_login_required
@require_module("master")
def api_supply_quotes():
    """某个供应商对所有零件的最新报价（采购下单自动带价用，取 v_supply_latest）。"""
    sid = request.args.get("supplier_id", type=int)
    if not sid:
        return ok([])
    return ok(db.query(
        """SELECT part_id, supply_price, lead_time_days, min_order_qty
           FROM v_supply_latest WHERE supplier_id = %s""", (sid,)))



@app.route("/api/supplies", methods=["POST"])
@api_login_required
@require_perm("supply.write")
def api_supply_create():
    b = _body()
    try:
        sid = _int(b.get("supplier_id"), "supplier_id")
        pid = _int(b.get("part_id"), "part_id")
        eff = (b.get("effective_date") or "").strip()
        price = _dec(b.get("supply_price"), "supply_price")
        lead = _int(b.get("lead_time_days"), "lead_time_days", 0)
        moq = _dec(b.get("min_order_qty"), "min_order_qty", 0)
    except ValueError:
        return fail("请填写完整：供应商 / 零件 / 价格记录日期 / 供应价")
    target = db.query_one(
        """SELECT s.status AS supplier_status, p.status AS part_status
           FROM supplier s JOIN part p ON p.id=%s WHERE s.id=%s""", (pid, sid))
    if not target:
        return fail("供应商或零件不存在")
    if int(target["supplier_status"]) != 1 or int(target["part_status"]) != 1:
        return fail("供应商或零件已停用，不能新增供应价")
    try:
        db.execute(
            """INSERT INTO supply(supplier_id, part_id, effective_date, supply_price,
                      lead_time_days, min_order_qty, remark)
               VALUES(%s,%s,%s,%s,%s,%s,%s)""",
            (sid, pid, eff, price, lead, moq, (b.get("remark") or "").strip() or None))
    except Exception as e:
        return fail(_friendly(e))
    return ok(None, "供应价记录已新增")


@app.route("/api/supplies/<int:sid>/<int:pid>/<eff>", methods=["DELETE"])
@api_login_required
@require_perm("supply.write")
def api_supply_delete(sid, pid, eff):
    try:
        db.execute("DELETE FROM supply WHERE supplier_id=%s AND part_id=%s AND effective_date=%s",
                   (sid, pid, eff))
    except Exception as e:
        return fail(_friendly(e))
    return ok(None, "供应价记录已删除")


# ------------------------------------------------------------------ BOM
@app.route("/api/bom")
@api_login_required
@require_module("master")
def api_bom():
    pid = request.args.get("part_id", type=int)
    sql = """SELECT b.id, b.parent_part_id, pp.part_code AS parent_code, pp.part_name AS parent_name,
                    b.component_part_id, cp.part_code AS comp_code, cp.part_name AS comp_name,
                    cp.unit, b.qty
             FROM bom b
             JOIN part pp ON pp.id = b.parent_part_id
             JOIN part cp ON cp.id = b.component_part_id"""
    args = []
    if pid:
        sql += " WHERE b.parent_part_id = %s"
        args.append(pid)
    sql += " ORDER BY b.parent_part_id, b.id LIMIT 200"
    return ok(db.query(sql, args))


@app.route("/api/bom/expand")
@api_login_required
def api_bom_expand():
    """BOM 展开算缺件：按「成品 × 数量」递归展开所有层级子件，汇总需求量，
    再对比启用仓库的现有库存，算出缺口。对应模板 2.2「支持展开计算缺件」、
    表 2-1 领料人「bom 缺件查询」。只读，不改任何数据。"""
    pid = request.args.get("part_id", type=int)
    try:
        qty = Decimal(str(request.args.get("qty") or 1))
    except Exception:
        return fail("展开数量必须是数字")
    if not pid:
        return fail("请选择要展开的成品零件")
    if qty <= 0:
        return fail("展开数量必须大于 0")
    parent = db.query_one("SELECT id, part_code, part_name, unit FROM part WHERE id=%s", (pid,))
    if not parent:
        return fail("零件不存在", 404)
    direct_count = db.scalar("SELECT COUNT(*) FROM bom WHERE parent_part_id=%s", (pid,), default=0)
    # 递归展开：同一零件可能通过多条路径出现，SUM 汇总每个零件在整棵结构里的总用量
    rows = db.query(
        """WITH RECURSIVE t(part_id, need, lvl) AS (
               SELECT component_part_id, qty, 1 FROM bom WHERE parent_part_id = %s
               UNION ALL
               SELECT b.component_part_id, t.need * b.qty, t.lvl + 1
               FROM bom b JOIN t ON b.parent_part_id = t.part_id
               WHERE t.lvl < 10
           )
           SELECT p.id AS part_id, p.part_code, p.part_name, p.unit,
                  SUM(t.need) AS unit_need,
                  IFNULL((SELECT SUM(ps.quantity)
                            FROM part_stock ps JOIN warehouse w ON w.id = ps.warehouse_id
                           WHERE ps.part_id = p.id AND w.status = 1), 0) AS stock_qty
           FROM t JOIN part p ON p.id = t.part_id
           GROUP BY p.id, p.part_code, p.part_name, p.unit
           ORDER BY p.part_code""", (pid,))
    shortage = []
    for r in rows:
        need = Decimal(str(r["unit_need"])) * qty
        stock = Decimal(str(r["stock_qty"]))
        r["unit_need"] = float(r["unit_need"])
        r["need_qty"] = float(need)
        r["stock_qty"] = float(stock)
        r["gap"] = float(need - stock) if need > stock else 0.0
        if r["gap"] > 0:
            shortage.append({"part_code": r["part_code"], "part_name": r["part_name"],
                             "gap": r["gap"], "unit": r["unit"]})
    return ok({"parent": parent, "qty": float(qty), "direct_count": direct_count,
               "rows": rows, "shortage": shortage})


def _bom_would_cycle(parent_id, comp_id):
    """加一条 父→子 之前，检查沿「子件展开」是否已能走回父件（应用层防多级循环，对应规则⑥）。"""
    rows = db.query(
        """WITH RECURSIVE t(pid) AS (
               SELECT component_part_id FROM bom WHERE parent_part_id = %s
               UNION
               SELECT b.component_part_id FROM bom b JOIN t ON b.parent_part_id = t.pid
           )
           SELECT pid FROM t""", (comp_id,))
    return any(int(r["pid"]) == int(parent_id) for r in rows)


@app.route("/api/bom", methods=["POST"])
@api_login_required
@require_perm("master.write")
def api_bom_create():
    b = _body()
    try:
        parent = _int(b.get("parent_part_id"), "parent_part_id")
        comp = _int(b.get("component_part_id"), "component_part_id")
        qty = _dec(b.get("qty"), "qty", 1)
    except ValueError:
        return fail("请选择父件、子件并填写单位用量")
    if parent == comp:
        return fail("父件与子件不能是同一个零件")
    if _bom_would_cycle(parent, comp):
        return fail("该结构会让 BOM 形成循环（子件最终又用回父件），已拒绝")
    try:
        db.execute("INSERT INTO bom(parent_part_id, component_part_id, qty, remark) VALUES(%s,%s,%s,%s)",
                   (parent, comp, qty, (b.get("remark") or "").strip() or None))
    except Exception as e:
        return fail(_friendly(e))
    return ok(None, "BOM 已新增")


@app.route("/api/bom/<int:bid>", methods=["DELETE"])
@api_login_required
@require_perm("master.write")
def api_bom_delete(bid):
    try:
        db.execute("DELETE FROM bom WHERE id=%s", (bid,))
    except Exception as e:
        return fail(_friendly(e))
    return ok(None, "BOM 行已删除")


# ------------------------------------------------------------------ 采购下单
@app.route("/api/purchases", methods=["POST"])
@api_login_required
@require_perm("purchase.create")
def api_purchase_create():
    b = _body()
    items = b.get("items") or []
    if not items:
        return fail("请至少添加一条采购明细")
    try:
        supplier_id = _int(b.get("supplier_id"), "supplier_id")
    except ValueError:
        return fail("请选择供应商")
    sup = db.query_one("SELECT id, supplier_name FROM supplier WHERE id=%s AND status=1", (supplier_id,))
    if not sup:
        return fail("供应商不存在或已停用")

    seen, rows, total, no_quote = set(), [], Decimal("0"), []
    for it in items:
        try:
            pid = _int(it.get("part_id"), "part_id")
            qty = _dec(it.get("quantity"), "quantity")
            price = _dec(it.get("unit_price"), "unit_price", 0)
        except ValueError:
            return fail("明细里有空的零件或数量")
        if qty <= 0:
            return fail("采购数量必须大于 0")
        if pid in seen:
            return fail("同一零件在一张单里只能出现一次")
        seen.add(pid)
        # 自动带出供应价（模板 2.2 / 2.4 第 2 步）：没手填单价时，取该供应商对该零件
        # 最新的一条报价；该供应商没有报价就记 0 并回报 no_quote，由页面提示。
        if price <= 0:
            q = db.query_one(
                "SELECT supply_price FROM v_supply_latest WHERE supplier_id=%s AND part_id=%s",
                (supplier_id, pid))
            if q:
                price = Decimal(str(q["supply_price"]))
            else:
                p = db.query_one("SELECT part_code, part_name FROM part WHERE id=%s", (pid,)) or {}
                no_quote.append({"part_id": pid, "part_code": p.get("part_code"),
                                 "part_name": p.get("part_name")})
        rows.append((pid, qty, price))
        total += qty * price

    order_no = _next_no("PO", "purchase_order", "order_no")
    try:
        with db.transaction() as c, c.cursor() as cur:
            cur.execute(
                """INSERT INTO purchase_order(order_no, supplier_id, status, order_date,
                          expected_date, total_amount, created_by, remark)
                   VALUES(%s,%s,'已下单',CURDATE(),%s,%s,%s,%s)""",
                (order_no, supplier_id, (b.get("expected_date") or "").strip() or None,
                 total, session["uid"], (b.get("remark") or "").strip() or None))
            oid = cur.lastrowid
            for pid, qty, price in rows:
                cur.execute(
                    """INSERT INTO purchase_item(order_id, part_id, quantity, unit_price)
                       VALUES(%s,%s,%s,%s)""", (oid, pid, qty, price))
    except Exception as e:
        return fail(_friendly(e))
    msg = "采购单已创建：" + order_no
    if no_quote:
        msg += "；注意：" + "、".join((x["part_name"] or x["part_code"] or "零件") for x in no_quote) + " 该供应商未报价"
    return ok({"id": oid, "order_no": order_no, "total": float(total), "no_quote": no_quote}, msg)


@app.route("/api/purchases/<int:oid>/cancel", methods=["POST"])
@api_login_required
@require_perm("purchase.create")
def api_purchase_cancel(oid):
    head = db.query_one(
        """SELECT o.status,
                  IFNULL((SELECT SUM(received_qty) FROM purchase_item WHERE order_id=o.id),0) AS received
           FROM purchase_order o WHERE o.id=%s""", (oid,))
    if not head:
        return fail("采购单不存在", 404)
    if head["status"] not in ("草稿", "已下单"):
        return fail("只有「草稿 / 已下单」的单据可以取消")
    if float(head["received"]) > 0:
        return fail("已经到货过，不能取消")
    db.execute("UPDATE purchase_order SET status='已取消' WHERE id=%s", (oid,))
    return ok(None, "采购单已取消")


@app.route("/api/purchases/<int:oid>/reject", methods=["POST"])
@api_login_required
@require_perm("purchase.receive")
def api_purchase_reject(oid):
    """整单拒收：一行都没收过才能做；不写库存、不写流水（货没进库，账面未发生）。"""
    b = _body()
    head = db.query_one(
        """SELECT o.status,
                  IFNULL((SELECT MAX(received_qty) FROM purchase_item WHERE order_id=o.id),0) AS max_recv
           FROM purchase_order o WHERE o.id=%s""", (oid,))
    if not head:
        return fail("采购单不存在", 404)
    if head["status"] == "已拒收":
        return fail("该单已整单拒收")
    if head["status"] not in ("草稿", "已下单"):
        return fail("只有「草稿 / 已下单」的单据可以整单拒收")
    if float(head["max_recv"] or 0) > 0:
        return fail("这张单已经收过货，不能整单拒收（零散退货这一版不支持）")
    reason = (b.get("reject_reason") or "").strip() or None
    try:
        db.execute(
            """UPDATE purchase_order SET status='已拒收', reject_reason=%s,
                      rejected_by=%s, rejected_at=NOW() WHERE id=%s""",
            (reason, session["uid"], oid))
    except Exception as e:
        return fail(_friendly(e))
    return ok(None, "已整单拒收，库存与流水未变动")


# ------------------------------------------------------------------ 领用申请 / 驳回
@app.route("/api/requisitions", methods=["POST"])
@api_login_required
@require_perm("requisition.create")
def api_requisition_create():
    b = _body()
    items = b.get("items") or []
    if not items:
        return fail("请至少添加一条领用明细")
    try:
        wh_id = _int(b.get("warehouse_id") or session.get("warehouse_id"), "warehouse_id")
    except ValueError:
        return fail("请选择发料仓库")
    if not wh_allowed(wh_id):
        return fail("无权向该仓库领料：库管员只能操作自己负责的仓库", 403)
    if not db.query_one("SELECT id FROM warehouse WHERE id=%s AND status=1", (wh_id,)):
        return fail("仓库不存在或已停用，不能建领用单")

    seen, rows, total = set(), [], Decimal("0")
    names = {}
    for it in items:
        try:
            pid = _int(it.get("part_id"), "part_id")
            qty = _dec(it.get("quantity"), "quantity")
        except ValueError:
            return fail("明细里有空的零件或数量")
        if qty <= 0:
            return fail("领用数量必须大于 0")
        if pid in seen:
            return fail("同一零件在一张单里只能出现一次")
        seen.add(pid)
        p = db.query_one("SELECT id, part_code, part_name, unit_price, status FROM part WHERE id=%s", (pid,))
        if not p:
            return fail("零件不存在")
        if int(p["status"]) != 1:
            return fail("零件已停用，不能领用")
        price = Decimal(str(p["unit_price"]))
        rows.append((pid, qty, price))
        names[pid] = (p["part_code"], p["part_name"])
        total += qty * price

    # 实时校验本仓可用库存（模板 2.2/2.4 第 4 步）。Q5 定案：提示缺件并禁止提交；
    # 审核发料过程会再做一次硬校验，防止申请后库存被别人领走。
    shortage = []
    for pid, qty, _price in rows:
        avail = Decimal(str(db.scalar(
            """SELECT IFNULL(SUM(ps.quantity), 0) FROM part_stock ps
               JOIN warehouse w ON w.id = ps.warehouse_id
               WHERE ps.part_id = %s AND ps.warehouse_id = %s AND w.status = 1""",
            (pid, wh_id), default=0)))
        if avail < qty:
            code, name = names[pid]
            shortage.append({"part_id": pid, "part_code": code, "part_name": name,
                             "need": float(qty), "available": float(avail),
                             "gap": float(qty - avail)})

    if shortage:
        # 用户定案（Q5）：既要明确提示缺件，也禁止生成申请单；审核发料时仍再校验一次。
        msg = "库存不足，禁止提交：" + "、".join(
            "%s 需 %g、可用 %g、缺 %g" % (s["part_name"], s["need"], s["available"], s["gap"])
            for s in shortage)
        return jsonify({"code": 400, "msg": msg, "data": {"shortage": shortage}}), 400

    req_no = _next_no("RQ", "requisition", "req_no")
    try:
        with db.transaction() as c, c.cursor() as cur:
            cur.execute(
                """INSERT INTO requisition(req_no, warehouse_id, requester_id, work_order_no,
                          equipment_no, status, apply_time, total_amount, remark)
                   VALUES(%s,%s,%s,%s,%s,'待审核',NOW(),%s,%s)""",
                (req_no, wh_id, session["uid"], (b.get("work_order_no") or "").strip() or None,
                 (b.get("equipment_no") or "").strip() or None, total,
                 (b.get("remark") or "").strip() or None))
            rid = cur.lastrowid
            for pid, qty, price in rows:
                cur.execute(
                    """INSERT INTO req_item(requisition_id, part_id, quantity, unit_price)
                       VALUES(%s,%s,%s,%s)""", (rid, pid, qty, price))
    except Exception as e:
        return fail(_friendly(e))
    msg = "领用单已提交：" + req_no
    if shortage:
        msg += "；提示缺件：" + "、".join(
            "%s 缺 %g" % (s["part_name"], s["gap"]) for s in shortage)
    return ok({"id": rid, "req_no": req_no, "total": float(total), "shortage": shortage}, msg)


@app.route("/api/requisitions/<int:rid>/reject", methods=["POST"])
@api_login_required
@require_perm("requisition.approve")
def api_requisition_reject(rid):
    head = db.query_one("SELECT id, status FROM requisition WHERE id=%s", (rid,))
    if not head:
        return fail("领用单不存在", 404)
    if head["status"] != "待审核":
        return fail("只有「待审核」的单据可以驳回")
    try:
        db.execute(
            """UPDATE requisition SET status='已驳回', reviewer_id=%s, review_time=NOW()
               WHERE id=%s""", (session["uid"], rid))
    except Exception as e:
        return fail(_friendly(e))
    return ok(None, "已驳回（作废），库存未发生变动")


# ==================================================================
# AI 助手（选做）· 预留接口
#   本期只读：不接大模型、不执行用户输入的 SQL，只把「已经留好的结构」展示出来。
#   开关：环境变量 AI_ENABLED=1 才认为"已启用"，否则页面显示「未启用」。
# ==================================================================
@app.route("/api/ai/overview")
@api_login_required
def api_ai_overview():
    enabled = os.getenv("AI_ENABLED", "0") == "1"
    w, a = wh_scope("warehouse_id")
    w += enabled_read_scope("warehouse_id")
    view = db.query(
        """SELECT part_code, part_name, wh_name, quantity, safety_stock,
                  below_safety, no_move_days
           FROM v_ai_stock_overview WHERE 1=1""" + w +
        " ORDER BY part_code LIMIT 20", a)
    return ok({
        "enabled": enabled,
        "readonly_user": "ai_readonly",
        "view_name": "v_ai_stock_overview",
        "view": view,
        "logs": db.query(
            """SELECT scene_code, question, elapsed_ms, token_in, token_out, status,
                      DATE_FORMAT(created_at, '%%m-%%d %%H:%%i') AS t
               FROM ai_request_log ORDER BY id DESC LIMIT 5"""),
        "suggestions": db.query(
            """SELECT suggest_type, content, confidence, review_status
               FROM ai_suggestion ORDER BY id DESC LIMIT 5"""),
    })


# ------------------------------------------------------------------ 启动
if __name__ == "__main__":
    host = os.getenv("APP_HOST", "127.0.0.1")
    port = int(os.getenv("APP_PORT", "5000"))
    app.run(host=host, port=port, debug=bool(os.getenv("APP_DEBUG")))
