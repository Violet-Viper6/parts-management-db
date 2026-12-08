# -*- coding: utf-8 -*-
"""阶段 4 视觉自检：用 Playwright（复用本机 Edge）登录并逐面板截图。

用法：
    .venv\\Scripts\\python.exe server\\tools\\shots.py [base_url]
输出：prototype/shots-stage4/*.png
"""
import os
import sys
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5000"
OUT = os.path.join("prototype", "shots-stage4")
os.makedirs(OUT, exist_ok=True)

PANELS = ["dashboard", "master", "purchase", "requisition", "stock", "report"]


def main():
    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge", headless=True)
        pg = b.new_page(viewport={"width": 1600, "height": 1000})
        pg.on("console", lambda m: errors.append("[console:%s] %s" % (m.type, m.text))
              if m.type in ("error", "warning") else None)
        pg.on("pageerror", lambda e: errors.append("[pageerror] %s" % e))

        pg.goto(BASE + "/login?noanim=1", wait_until="networkidle")
        pg.screenshot(path=os.path.join(OUT, "00-login.png"))

        pg.fill("#username", "admin")
        pg.fill("#password", "123456")
        pg.click("#loginBtn")
        pg.wait_for_url(BASE + "/", timeout=20000)
        pg.wait_for_timeout(800)

        for i, key in enumerate(PANELS, start=1):
            pg.goto("%s/?demo=panel:%s&noanim=1" % (BASE, key), wait_until="networkidle")
            pg.wait_for_timeout(1200)
            pg.screenshot(path=os.path.join(OUT, "%02d-%s.png" % (i, key)))
            print("shot", key)

        # 额外：基础数据的「供应价」页签
        pg.goto(BASE + "/?demo=panel:master&noanim=1", wait_until="networkidle")
        pg.wait_for_timeout(600)
        try:
            pg.click("#masterTabs label[data-tab=supplies]")
            pg.wait_for_timeout(900)
            pg.screenshot(path=os.path.join(OUT, "07-master-supplies.png"))
            print("shot master/supplies")
        except Exception as e:
            print("supplies tab fail:", e)

        # 额外：新建采购单弹窗
        pg.goto(BASE + "/?demo=panel:purchase&noanim=1", wait_until="networkidle")
        pg.wait_for_timeout(600)
        try:
            pg.click("#poNew")
            pg.wait_for_timeout(700)
            pg.screenshot(path=os.path.join(OUT, "08-purchase-modal.png"))
            print("shot purchase modal")
            pg.click("#modalCancel")
        except Exception as e:
            print("purchase modal fail:", e)

        # 额外：AI 助手（选做预留页）
        pg.goto(BASE + "/?demo=panel:ai&noanim=1", wait_until="networkidle")
        pg.wait_for_timeout(1200)
        pg.screenshot(path=os.path.join(OUT, "09-ai.png"))
        print("shot ai")

        # 额外：展开 MENU（8 个入口）
        pg.goto(BASE + "/?demo=nav&noanim=1", wait_until="networkidle")
        pg.wait_for_timeout(900)
        pg.screenshot(path=os.path.join(OUT, "10-nav-open.png"))
        print("shot nav open")

        # 额外：零件表头排序（点两次「参考单价」→ 降序）
        pg.goto(BASE + "/?demo=panel:master&noanim=1", wait_until="networkidle")
        pg.wait_for_timeout(700)
        pg.click("#masterTabs label[data-tab=parts]"); pg.wait_for_timeout(600)
        th = "#masterPanes section[data-pane=parts] th[data-sort-key=unit_price]"
        pg.click(th); pg.wait_for_timeout(450)
        pg.click(th); pg.wait_for_timeout(800)
        pg.screenshot(path=os.path.join(OUT, "16-master-parts-sort.png"))
        print("shot master/parts-sort")

        # 额外：BOM 按父件合并（一个成品多个子件）
        pg.click("#masterTabs label[data-tab=bom]"); pg.wait_for_timeout(800)
        pg.screenshot(path=os.path.join(OUT, "17-bom-grouped.png"))
        print("shot master/bom-grouped")

        # 额外：比价可搜索下拉（输入 WIRE 过滤）
        pg.goto(BASE + "/?demo=panel:purchase&noanim=1", wait_until="networkidle")
        pg.wait_for_timeout(900)
        pg.click("#cmpKw"); pg.wait_for_timeout(300)
        pg.fill("#cmpKw", "WIRE"); pg.wait_for_timeout(550)
        pg.screenshot(path=os.path.join(OUT, "18-compare-combo.png"))
        print("shot purchase/compare-combo")

        b.close()

    print("\n=== console errors / warnings ===")
    if errors:
        for e in errors:
            print(" ", e)
    else:
        print("  (none)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
