# -*- coding: utf-8 -*-
"""阶段 6A：用 Playwright 采集网页界面截图到 prototype/shots-stage6/。"""
import os
import sys

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5000"
OUT = os.path.join("prototype", "shots-stage6", "web")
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

        pg.goto(BASE + "/?demo=panel:master&noanim=1", wait_until="networkidle")
        pg.wait_for_timeout(600)
        try:
            pg.click("#masterTabs label[data-tab=supplies]")
            pg.wait_for_timeout(900)
            pg.screenshot(path=os.path.join(OUT, "07-master-supplies.png"))
            print("shot master/supplies")
        except Exception as e:
            print("supplies tab fail:", e)

        pg.goto(BASE + "/?demo=panel:master&noanim=1", wait_until="networkidle")
        pg.wait_for_timeout(600)
        try:
            pg.click("#masterTabs label[data-tab=bom]")
            pg.wait_for_timeout(800)
            pg.screenshot(path=os.path.join(OUT, "08-master-bom.png"))
            print("shot master/bom")
        except Exception as e:
            print("bom tab fail:", e)

        pg.goto(BASE + "/?demo=panel:purchase&noanim=1", wait_until="networkidle")
        pg.wait_for_timeout(700)
        try:
            pg.click("#poNew")
            pg.wait_for_timeout(700)
            pg.screenshot(path=os.path.join(OUT, "09-purchase-modal.png"))
            print("shot purchase modal")
            pg.click("#modalCancel")
        except Exception as e:
            print("purchase modal fail:", e)

        pg.goto(BASE + "/?demo=panel:ai&noanim=1", wait_until="networkidle")
        pg.wait_for_timeout(1000)
        pg.screenshot(path=os.path.join(OUT, "10-ai-placeholder.png"))
        print("shot ai placeholder")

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
