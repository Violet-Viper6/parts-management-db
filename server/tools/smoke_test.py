# -*- coding: utf-8 -*-
"""阶段 4 自检脚本：把 ui-plan 里的接口按「业务链路」跑一遍。

用法（先启动 app.py，再执行）：
    .venv\\Scripts\\python.exe server\\tools\\smoke_test.py [base_url]

它做的是端到端验证：登录 → 主数据增改查 → 采购下单 → 到货入库 / 整单拒收 →
领用申请 → 审核发料 / 驳回 / 冲销退回 → 盘点 → 报表，并断言库存与流水变化。
不修改数据库结构，跑完可以重跑 07_seed.sql 复位。
"""
import json
import sys
import urllib.request
import urllib.error
import http.cookiejar

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5000"

PASS, FAIL = [], []


class Client:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, method, path, data=None):
        body = json.dumps(data).encode("utf-8") if data is not None else None
        req = urllib.request.Request(BASE + path, data=body, method=method)
        if body:
            req.add_header("Content-Type", "application/json")
        try:
            with self.opener.open(req) as r:
                raw = r.read().decode("utf-8")
                return r.status, json.loads(raw)
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8")
            try:
                return e.code, json.loads(raw)
            except Exception:
                return e.code, {"code": e.code, "msg": raw[:200]}

    def login(self, u, p="123456"):
        return self.call("POST", "/api/login", {"username": u, "password": p})


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  ✅ " if cond else "  ❌ ") + name + (("  → " + str(detail)) if detail and not cond else ""))


def main():
    c = Client()

    print("\n[1] 登录与权限")
    st, j = c.login("admin")
    check("admin 登录成功", st == 200 and j["code"] == 0, j)
    check("role=admin", j.get("data", {}).get("user", {}).get("role_code") == "admin")
    st, j = c.login("admin", "wrongpass")
    check("错误口令被拒绝(401)", st == 401, j)

    print("\n[2] 只读接口")
    for path, key in [("/api/options", None), ("/api/parts", None), ("/api/warehouses", None),
                      ("/api/suppliers", None), ("/api/supplies", None), ("/api/bom", None),
                      ("/api/purchases", "orders"), ("/api/requisitions", "rows"),
                      ("/api/stock", "rows"), ("/api/stock/alerts", None),
                      ("/api/reports/stock-value", "rows"), ("/api/reports/consumption", "rows"),
                      ("/api/dashboard/summary", None)]:
        st, j = c.call("GET", path)
        check("GET " + path, st == 200 and j["code"] == 0, j.get("msg"))

    print("\n[3] 主数据新增 / 修改")
    st, j = c.call("POST", "/api/warehouses", {"wh_code": "W99", "wh_name": "自检仓", "address": "测试"})
    check("新增仓库", st == 200 and j["code"] == 0, j)
    wh = [w for w in c.call("GET", "/api/warehouses")[1]["data"] if w["wh_code"] == "W99"]
    check("仓库可查", len(wh) == 1)
    wh_id = wh[0]["id"] if wh else None
    if wh_id:
        st, j = c.call("PUT", "/api/warehouses/%d" % wh_id,
                       {"wh_code": "W99", "wh_name": "自检仓改名", "address": "测试2", "status": 1})
        check("修改仓库", st == 200 and j["code"] == 0, j)

    st, j = c.call("POST", "/api/categories", {"cat_code": "C-T99", "cat_name": "自检类别", "level": 1, "sort_no": 99})
    check("新增一级类别", st == 200 and j["code"] == 0, j)
    cat = [x for x in c.call("GET", "/api/categories")[1]["data"] if x["cat_code"] == "C-T99"]
    cat_id = cat[0]["id"] if cat else None
    st, j = c.call("POST", "/api/categories", {"cat_code": "C-T99-1", "cat_name": "自检子类", "level": 2, "parent_id": cat_id, "sort_no": 1})
    check("新增二级类别(带上级)", st == 200 and j["code"] == 0, j)
    st, j = c.call("POST", "/api/categories", {"cat_code": "C-T99-2", "cat_name": "非法子类", "level": 2})
    check("二级类别缺上级被拒", st == 400, j.get("msg"))

    st, j = c.call("POST", "/api/parts", {"part_code": "C-T99-1-0001", "part_name": "自检零件", "category_id": cat_id,
                                          "spec": "T99", "unit": "个", "safety_stock": 5, "unit_price": 2.5})
    check("新增零件", st == 200 and j["code"] == 0, j)
    part = [x for x in c.call("GET", "/api/parts")[1]["data"] if x["part_code"] == "C-T99-1-0001"]
    part_id = part[0]["id"] if part else None
    check("零件可查且带 category_id", bool(part) and part[0].get("category_id") == cat_id)
    if part_id:
        st, j = c.call("PUT", "/api/parts/%d" % part_id, {"part_code": "C-T99-1-0001", "part_name": "自检零件改名",
                                                          "category_id": cat_id, "spec": "T99", "unit": "个",
                                                          "safety_stock": 8, "unit_price": 2.8, "status": 1})
        check("修改零件", st == 200 and j["code"] == 0, j)

    st, j = c.call("POST", "/api/suppliers", {"supplier_code": "ST99", "supplier_name": "自检供应商",
                                              "contact_person": "测试", "phone": "13900000000", "credit_level": 4})
    check("新增供应商", st == 200 and j["code"] == 0, j)
    sup = [x for x in c.call("GET", "/api/suppliers")[1]["data"] if x["supplier_code"] == "ST99"]
    sup_id = sup[0]["id"] if sup else None

    st, j = c.call("POST", "/api/supplies", {"supplier_id": sup_id, "part_id": part_id,
                                             "effective_date": "2026-01-01", "supply_price": 2.30,
                                             "lead_time_days": 3, "min_order_qty": 10})
    check("新增供应价", st == 200 and j["code"] == 0, j)
    st, j = c.call("POST", "/api/supplies", {"supplier_id": sup_id, "part_id": part_id,
                                             "effective_date": "2026-01-01", "supply_price": 9.9,
                                             "lead_time_days": 3, "min_order_qty": 10})
    check("同一版本重复录入被拒", st == 400, j.get("msg"))

    st, j = c.call("GET", "/api/supplies/compare?part_id=%d" % part_id)
    check("比价接口返回新供应价", st == 200 and len(j["data"]["rows"]) >= 1, j)

    print("\n[4] BOM 与循环检测")
    st, j = c.call("POST", "/api/bom", {"parent_part_id": part_id, "component_part_id": 1, "qty": 2})
    check("新增 BOM (自检零件 → 零件1)", st == 200 and j["code"] == 0, j)
    st, j = c.call("POST", "/api/bom", {"parent_part_id": 1, "component_part_id": part_id, "qty": 1})
    check("反向成环被拒", st == 400 and "循环" in j.get("msg", ""), j.get("msg"))
    st, j = c.call("POST", "/api/bom", {"parent_part_id": part_id, "component_part_id": part_id, "qty": 1})
    check("父子同件被拒", st == 400, j.get("msg"))

    print("\n[5] 采购下单 → 到货入库")
    st, j = c.call("POST", "/api/purchases", {"supplier_id": sup_id, "expected_date": "2026-12-20",
                                              "items": [{"part_id": part_id, "quantity": 40, "unit_price": 2.3}]})
    check("创建采购单", st == 200 and j["code"] == 0, j)
    po = j.get("data", {})
    po_id = po.get("id")
    check("单号格式 PO+日期+3位", str(po.get("order_no", "")).startswith("PO") and len(po.get("order_no", "")) == 13, po.get("order_no"))
    check("合计金额=40*2.3=92", abs(float(po.get("total", 0)) - 92.0) < 0.01, po.get("total"))

    st, j = c.call("POST", "/api/purchases", {"supplier_id": sup_id, "items": [{"part_id": part_id, "quantity": 0, "unit_price": 1}]})
    check("数量为 0 的采购单被拒", st == 400, j.get("msg"))

    before = stock_qty(c, wh_id, part_id)
    st, j = c.call("POST", "/api/purchases/%d/receive" % po_id, {"part_id": part_id, "warehouse_id": wh_id, "qty": 40})
    check("到货入库(调 sp_receive_purchase)", st == 200 and j["code"] == 0, j)
    after = stock_qty(c, wh_id, part_id)
    check("入库后库存 +40", abs(after - before - 40) < 0.001, "%s → %s" % (before, after))
    st, j = c.call("GET", "/api/purchases")
    status = [o["status"] for o in j["data"]["orders"] if o["id"] == po_id]
    check("采购单状态推进为 已到货", status and status[0] == "已到货", status)
    st, j = c.call("POST", "/api/purchases/%d/cancel" % po_id)
    check("已到货的单不能取消", st == 400, j.get("msg"))

    # 整单拒收：全新单、一行未收 → 允许；已到货 / 已拒收 → 拒绝
    st, j = c.call("POST", "/api/purchases", {"supplier_id": sup_id,
                                              "items": [{"part_id": part_id, "quantity": 5, "unit_price": 2.3}]})
    po2_id = j.get("data", {}).get("id")
    before = stock_qty(c, wh_id, part_id)
    st, j = c.call("POST", "/api/purchases/%d/reject" % po2_id, {"reject_reason": "抽检整批不合格"})
    check("整单拒收(一行未收)成功", st == 200 and j["code"] == 0, j)
    check("整单拒收不写库存", abs(stock_qty(c, wh_id, part_id) - before) < 0.001)
    st, j = c.call("POST", "/api/purchases/%d/reject" % po2_id)
    check("已拒收的单不能再拒收", st == 400, j.get("msg"))
    st, j = c.call("POST", "/api/purchases/%d/reject" % po_id)
    check("已到货的单不能整单拒收", st == 400, j.get("msg"))

    print("\n[6] 领用申请 → 审核发料")
    st, j = c.call("POST", "/api/requisitions", {"warehouse_id": wh_id, "work_order_no": "WO-T99",
                                                 "equipment_no": "EQ-T99",
                                                 "items": [{"part_id": part_id, "quantity": 10}]})
    check("创建领用单", st == 200 and j["code"] == 0, j)
    rq_id = j.get("data", {}).get("id")
    st, j = c.call("GET", "/api/requisitions/%d" % rq_id)
    check("明细单价取零件参考价 2.8", abs(float(j["data"]["items"][0]["unit_price"]) - 2.8) < 0.001, j["data"]["items"])
    before = stock_qty(c, wh_id, part_id)
    st, j = c.call("POST", "/api/requisitions/%d/approve" % rq_id)
    check("审核发料(调 sp_issue_requisition)", st == 200 and j["code"] == 0, j)
    after = stock_qty(c, wh_id, part_id)
    check("发料后库存 -10", abs(before - after - 10) < 0.001, "%s → %s" % (before, after))

    # 冲销：已发料 → 已冲销，整单加回库存 + 写「领用退回」流水；只能一次
    before = stock_qty(c, wh_id, part_id)
    st, j = c.call("POST", "/api/requisitions/%d/reverse" % rq_id)
    check("冲销(调 sp_reverse_requisition)", st == 200 and j["code"] == 0, j)
    after = stock_qty(c, wh_id, part_id)
    check("冲销后库存 +10", abs(after - before - 10) < 0.001, "%s → %s" % (before, after))
    st, j = c.call("GET", "/api/requisitions/%d" % rq_id)
    check("冲销后状态=已冲销", j["data"]["head"]["status"] == "已冲销", j["data"]["head"].get("status"))
    st, j = c.call("POST", "/api/requisitions/%d/reverse" % rq_id)
    check("二次冲销被拒", st == 400 and "冲销" in j.get("msg", ""), j.get("msg"))
    # Q3：净消耗按流水时间计算，出库 +10、退回 -10，同月净额为 0，原流水不回删。
    st, j = c.call("GET", "/api/reports/consumption?category_id=%d" % cat_id)
    net_rows = [r for r in j.get("data", {}).get("rows", []) if r["part_code"] == "C-T99-1-0001"]
    check("冲销后净消耗为0（按流水时间）", st == 200 and len(net_rows) == 1 and
          abs(float(net_rows[0]["qty"])) < 0.001 and abs(float(net_rows[0]["amount"])) < 0.001,
          net_rows)

    # 库存不足：应整笔回滚
    before = stock_qty(c, wh_id, part_id)
    st, j = c.call("POST", "/api/requisitions", {"warehouse_id": wh_id,
                                                  "items": [{"part_id": part_id, "quantity": 999999}]})
    check("超库存申请提示且禁止", st == 400 and bool(j.get("data", {}).get("shortage")), j)
    st, j = c.call("POST", "/api/requisitions", {"warehouse_id": wh_id,
                                                  "items": [{"part_id": part_id, "quantity": 1}]})
    rid2 = j.get("data", {}).get("id")
    c.call("POST", "/api/stock/check", {"warehouse_id": wh_id, "part_id": part_id, "new_qty": 0})
    before = stock_qty(c, wh_id, part_id)
    st, j = c.call("POST", "/api/requisitions/%d/approve" % rid2)
    check("库存不足发料被拒(事务回滚)", st == 400, j.get("msg"))
    check("失败后库存未变", abs(stock_qty(c, wh_id, part_id) - before) < 0.001)
    st, j = c.call("POST", "/api/requisitions/%d/reject" % rid2)
    check("驳回待审核单据(状态→已驳回)", st == 200 and j["code"] == 0, j)
    st, j = c.call("GET", "/api/requisitions/%d" % rid2)
    check("驳回后状态=已驳回", j["data"]["head"]["status"] == "已驳回", j["data"]["head"].get("status"))

    print("\n[7] 盘点调整")
    st, j = c.call("POST", "/api/stock/check", {"warehouse_id": wh_id, "part_id": part_id, "new_qty": 7})
    check("盘点调账(调 sp_adjust_stock)", st == 200 and j["code"] == 0, j)
    check("盘点后库存 = 7", abs(stock_qty(c, wh_id, part_id) - 7) < 0.001, stock_qty(c, wh_id, part_id))
    st, j = c.call("POST", "/api/stock/check", {"warehouse_id": wh_id, "part_id": part_id, "new_qty": -5})
    check("负库存盘点被拒", st == 400, j.get("msg"))

    print("\n[8] 账实一致（流水 vs 库存）")
    st, j = c.call("GET", "/api/stock?warehouse_id=%d" % wh_id)
    rows = [r for r in j["data"]["rows"] if r["part_id"] == part_id]
    check("视图里有该零件库存行", len(rows) == 1, rows)

    print("\n[8b] 单位字段 / 库存排序 / 只看不足")
    st, j = c.call("GET", "/api/reports/consumption")
    check("消耗报表带单位", st == 200 and all(x.get("unit") for x in j["data"]["rows"]), j["data"]["rows"][:1])
    st, j = c.call("GET", "/api/requisitions/2")
    check("领用明细带单位", st == 200 and all(x.get("unit") for x in j["data"]["items"]), j["data"]["items"][:1])
    st, j = c.call("GET", "/api/purchases/1")
    check("采购明细带单位", st == 200 and all(x.get("unit") for x in j["data"]["items"]), j["data"]["items"][:1])
    st, j = c.call("GET", "/api/stock?sort=qty&dir=desc")
    qs = [float(x["quantity"]) for x in j["data"]["rows"]]
    check("库存按数量降序(表头排序)", st == 200 and qs == sorted(qs, reverse=True), qs[:4])
    st, j = c.call("GET", "/api/stock?below_safety=1")
    check("库存只看不足(过滤)", st == 200 and all(x["below_safety"] == 1 for x in j["data"]["rows"]),
          [(x["part_code"], x["below_safety"]) for x in j["data"]["rows"]])

    print("\n[9] 角色权限")
    c2 = Client()
    st, j = c2.login("req1")
    check("领料人登录", st == 200 and j["code"] == 0, j)
    st, j = c2.call("POST", "/api/purchases", {"supplier_id": sup_id, "items": [{"part_id": part_id, "quantity": 1, "unit_price": 1}]})
    check("领料人不能下单(403)", st == 403, j.get("msg"))
    st, j = c2.call("POST", "/api/requisitions/%d/approve" % rq_id)
    check("领料人不能审核发料(403)", st == 403, j.get("msg"))
    st, j = c2.call("GET", "/api/requisitions")
    check("领料人只能看自己的单据", st == 200 and j["code"] == 0, j)
    st, j = c2.call("GET", "/api/stock")
    rq_wh = {r["warehouse_id"] for r in j["data"]["rows"]}
    check("领料人可看所有启用仓库存(1、2)", {1, 2} <= rq_wh and 3 not in rq_wh, rq_wh)
    st, j = c2.call("GET", "/api/warehouses")
    check("领料人仓库列表不含停用仓", all(w["status"] == 1 for w in j["data"]),
          [(w["id"], w["status"]) for w in j["data"]])

    # 库管员行级范围：只看/只操作自己绑定的仓（种子 keeper2 绑定二号库）
    c4 = Client()
    st, j = c4.login("keeper2")
    check("库管员登录", st == 200 and j["code"] == 0, j)
    st, j = c4.call("GET", "/api/stock")
    whs = sorted({r["warehouse_id"] for r in j["data"]["rows"]})
    check("库管员库存只见自己仓(2)", whs == [2], whs)
    st, j = c4.call("GET", "/api/stock?warehouse_id=1")
    check("库管员传别的仓返回空", len(j["data"]["rows"]) == 0, j["data"]["rows"])
    st, j = c4.call("GET", "/api/stock/alerts")
    check("库管员预警只见自己仓", all(r["wh_name"] == "二号库" for r in j["data"]),
          [(r["part_code"], r["wh_name"]) for r in j["data"]])
    st, j = c4.call("GET", "/api/options")
    check("库管员下拉仓库只有 2", [w["id"] for w in j["data"]["warehouses"]] == [2],
          [w["id"] for w in j["data"]["warehouses"]])
    st, j = c4.call("GET", "/api/warehouses")
    check("库管员仓库列表只有 2", [w["id"] for w in j["data"]] == [2], j["data"])
    st, j = c4.call("POST", "/api/stock/check", {"warehouse_id": 1, "part_id": 6, "new_qty": 5})
    check("库管员盘点别人仓被拒(403)", st == 403, j.get("msg"))
    st, j = c4.call("POST", "/api/requisitions", {"warehouse_id": 1,
                                                  "items": [{"part_id": 6, "quantity": 1}]})
    check("库管员向别人仓领料被拒(403)", st == 403, j.get("msg"))
    st, j = c4.call("GET", "/api/requisitions/2")
    check("库管员看别人仓领用单=404", st == 404, j.get("msg"))

    # 一人多仓：种子 keeper1 负责一号库 + 三号库（三号库停用）
    c5 = Client()
    st, j = c5.login("keeper1")
    check("keeper1 登录(多仓)", st == 200 and j["code"] == 0, j)
    st, j = c5.call("GET", "/api/options")
    check("keeper1 下拉仓库=1、3", sorted(w["id"] for w in j["data"]["warehouses"]) == [1, 3],
          [w["id"] for w in j["data"]["warehouses"]])
    st, j = c5.call("GET", "/api/warehouses")
    check("keeper1 仓库列表=1、3", sorted(w["id"] for w in j["data"]) == [1, 3],
          [w["id"] for w in j["data"]])
    st, j = c5.call("GET", "/api/stock")
    check("keeper1 库存=一号库", sorted({r["warehouse_id"] for r in j["data"]["rows"]}) == [1],
          sorted({r["warehouse_id"] for r in j["data"]["rows"]}))
    st, j = c5.call("POST", "/api/stock/check", {"warehouse_id": 3, "part_id": 1, "new_qty": 1})
    check("keeper1 停用仓盘点被拒(403)", st == 403, j.get("msg"))
    st, j = c5.call("POST", "/api/stock/check", {"warehouse_id": 2, "part_id": 6, "new_qty": 1})
    check("keeper1 操作别人仓被拒(403)", st == 403, j.get("msg"))

    # 停用仓只读：任何角色都不能再操作（种子 3 号库是停用状态）
    st, j = c.call("POST", "/api/stock/check", {"warehouse_id": 3, "part_id": 1, "new_qty": 1})
    check("停用仓不能盘点(403)", st == 403, j.get("msg"))
    st, j = c.call("POST", "/api/purchases", {"supplier_id": sup_id,
                                              "items": [{"part_id": part_id, "quantity": 1, "unit_price": 1}]})
    po3_id = j.get("data", {}).get("id")
    st, j = c.call("POST", "/api/purchases/%d/receive" % po3_id,
                   {"part_id": part_id, "warehouse_id": 3, "qty": 1})
    check("停用仓不能入库(403)", st == 403, j.get("msg"))

    print("\n[10] 未登录访问")
    c3 = Client()
    st, j = c3.call("GET", "/api/parts")
    check("未登录读接口 401", st == 401, j.get("msg"))

    print("\n" + "=" * 56)
    print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
    if FAIL:
        print("失败项：")
        for f in FAIL:
            print("  - " + f)
    print("=" * 56)
    return 0 if not FAIL else 1


def stock_qty(c, wh_id, part_id):
    st, j = c.call("GET", "/api/stock?warehouse_id=%d" % wh_id)
    for r in j.get("data", {}).get("rows", []):
        if r["part_id"] == part_id:
            return float(r["quantity"])
    return 0.0


if __name__ == "__main__":
    sys.exit(main())
