# -*- coding: utf-8 -*-
"""五角色权限与库存流水界面自检。

用法：.venv\\Scripts\\python.exe server\\tools\\permission_check.py [base_url]
输出：prototype/shots-stage4/perm-{admin,supervisor,keeper,buyer,requester}.png
另验证采购员供应价按钮边界、领料人本人单据流水。
"""
import os
import sys

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import db  # noqa: E402
from acceptance import Client  # noqa: E402

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5000"
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(ROOT, "prototype", "shots-stage4")
os.makedirs(OUT, exist_ok=True)
PASS, FAIL = [], []


def chk(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  ✅ " if cond else "  ❌ ") + name + (("  → " + str(detail)) if detail and not cond else ""))


def main():
    roles = [
        ("admin", "admin", True), ("sup1", "supervisor", True),
        ("keeper1", "keeper", True), ("buyer1", "buyer", False),
        ("req1", "requester", False),
    ]
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        for username, role, allowed in roles:
            c = Client()
            st, _ = c.login(username)
            chk("%s 登录" % role, st == 200)
            st, j = c.call("GET", "/api/dashboard/summary")
            chk("%s 流水接口权限=%s" % (role, allowed),
                st == 200 and j["data"]["flow_allowed"] is allowed
                and (len(j["data"]["flow"]) > 0 if allowed else j["data"]["flow"] == []))

            pg = browser.new_page(viewport={"width": 1600, "height": 1000})
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(BASE + "/login?noanim=1", wait_until="networkidle")
            pg.fill("#username", username); pg.fill("#password", "123456")
            pg.click("#loginBtn"); pg.wait_for_url(BASE + "/", timeout=20000)
            pg.goto(BASE + "/?demo=panel:dashboard&noanim=1", wait_until="networkidle")
            pg.wait_for_timeout(900)
            chk("%s 流水面板按权限显示/锁定" % role,
                pg.is_visible("#dashFlowTable") == allowed and pg.is_visible("#dashFlowLock") == (not allowed))
            pg.screenshot(path=os.path.join(OUT, "perm-%s.png" % role), full_page=True)

            if role == "buyer":
                pg.goto(BASE + "/?demo=panel:master&noanim=1", wait_until="networkidle")
                pg.click("label[for=mt-price]"); pg.wait_for_timeout(800)
                chk("采购员可看到「新增供应价」", pg.is_visible("#addPrice"))
                add_parts_display = pg.eval_on_selector("#addParts", "e => e.style.display")
                chk("采购员其他主数据写按钮被权限隐藏", add_parts_display == "none", add_parts_display)
                pg.screenshot(path=os.path.join(OUT, "perm-buyer-supply.png"), full_page=True)

            if role == "requester":
                own = db.query_one("""SELECT DISTINCT r.id FROM requisition r
                                      JOIN stock_log l ON l.biz_type='requisition' AND l.biz_id=r.id
                                      WHERE r.requester_id=5 LIMIT 1""")
                pg.goto(BASE + "/?demo=panel:requisition&noanim=1", wait_until="networkidle")
                pg.wait_for_timeout(800)
                if own:
                    pg.click('#reqRows tr[data-id="%s"]' % own["id"]); pg.wait_for_timeout(700)
                txt = pg.inner_text("#reqDetail")
                chk("领料人本人单据显示相关流水", bool(own) and "本单库存流水" in txt)
                chk("领料人本单流水不显示操作人", bool(own) and "操作人" not in txt)
                pg.screenshot(path=os.path.join(OUT, "perm-requester-own-log.png"), full_page=True)
            chk("%s 页面无 JS 异常" % role, not errors, errors)
            pg.close()
        browser.close()

    print("\n权限/流水自检：通过 %d，失败 %d" % (len(PASS), len(FAIL)))
    for f in FAIL:
        print("  - " + f)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
