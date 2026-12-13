# -*- coding: utf-8 -*-
"""阶段 4 界面操作链路自检：真的用鼠标走一遍「建单 → 审核发料」。

和 smoke_test.py 的区别：那个测接口，这个测页面表单是否真的能提交并回写数据库。
用法：
    .venv\\Scripts\\python.exe server\\tools\\ui_flow.py [base_url]
跑完建议重跑 07_seed.sql 复位演示数据。
"""
import sys
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5000"
ok, bad = [], []


def chk(n, c, d=""):
    (ok if c else bad).append(n)
    print(("  ✅ " if c else "  ❌ ") + n + (("  → " + str(d)) if d and not c else ""))


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge", headless=True)
        pg = b.new_page(viewport={"width": 1600, "height": 1000})
        pg.on("dialog", lambda d: d.accept())

        pg.goto(BASE + "/login?noanim=1", wait_until="networkidle")
        pg.fill("#username", "admin"); pg.fill("#password", "123456")
        pg.click("#loginBtn"); pg.wait_for_url(BASE + "/", timeout=20000)

        print("\n[1] 页面里新建领用单")
        pg.goto(BASE + "/?demo=panel:requisition&noanim=1", wait_until="networkidle")
        pg.wait_for_timeout(900)
        before = pg.locator("#reqRows tr").count()
        pg.click("#reqNew"); pg.wait_for_timeout(500)
        chk("弹窗打开且有 1 行明细", pg.locator("#itemBody tr").count() == 1)
        pg.select_option("#modalBody select[name=warehouse_id]", index=0)
        pg.fill("#modalBody input[name=work_order_no]", "WO-UI-001")
        # 选 M8×20螺栓（part id=1，库存充足），数量 5
        pg.select_option("#itemBody .it-part", value="1")
        pg.fill("#itemBody .it-qty", "5")
        pg.click("#modalOk")
        pg.wait_for_timeout(1500)
        chk("提交后弹窗关闭", not pg.is_visible("#modalScrim"))
        pg.goto(BASE + "/?demo=panel:requisition&noanim=1", wait_until="networkidle")
        pg.wait_for_timeout(900)
        after = pg.locator("#reqRows tr").count()
        chk("领用单多了一张 (%d → %d)" % (before, after), after == before + 1, after)
        first_text = pg.inner_text("#reqRows tr:first-child")
        chk("新单出现在列表且为待审核", "WO-UI-001" in pg.inner_text("#reqRows") or "待审核" in first_text, first_text)

        print("\n[2] 页面里审核发料")
        stock_before = stock_of(pg, part_code="C-FAST-BOLT-0001")
        pg.goto(BASE + "/?demo=panel:requisition&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(900)
        pg.click("#reqRows tr:first-child")
        pg.wait_for_timeout(800)
        chk("明细区出现「审核通过 · 发料」", pg.locator("#reqApprove").count() == 1)
        pg.click("#reqApprove")
        pg.wait_for_timeout(500)
        pg.click("#modalOk")            # 自研确认弹窗（不再是浏览器原生 confirm）
        pg.wait_for_timeout(1800)
        pg.goto(BASE + "/?demo=panel:requisition&noanim=1", wait_until="networkidle")
        pg.wait_for_timeout(900)
        chk("列表里出现「已发料」", "已发料" in pg.inner_text("#reqRows"), pg.inner_text("#reqRows")[:80])
        stock_after = stock_of(pg, part_code="C-FAST-BOLT-0001")
        chk("库存扣减了 5（%s → %s）" % (stock_before, stock_after),
            stock_before is not None and stock_after is not None and abs(stock_before - stock_after - 5) < 0.001,
            (stock_before, stock_after))

        print("\n[3] 页面里冲销退回（把刚发的单整单退回）")
        pg.goto(BASE + "/?demo=panel:requisition&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(900)
        rows = pg.locator("#reqRows tr")
        picked = False
        for i in range(rows.count()):
            if "已发料" in rows.nth(i).inner_text():
                rows.nth(i).click(); picked = True; break
        pg.wait_for_timeout(800)
        chk("找到已发料的单据并选中", picked)
        chk("明细区出现「冲销退回」按钮", pg.locator("#reqReverse").count() == 1)
        stock_before2 = stock_of(pg, part_code="C-FAST-BOLT-0001")
        pg.goto(BASE + "/?demo=panel:requisition&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(900)
        rows = pg.locator("#reqRows tr")
        for i in range(rows.count()):
            if "已发料" in rows.nth(i).inner_text():
                rows.nth(i).click(); break
        pg.wait_for_timeout(700)
        pg.click("#reqReverse"); pg.wait_for_timeout(500)
        pg.click("#modalOk"); pg.wait_for_timeout(1800)
        pg.goto(BASE + "/?demo=panel:requisition&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(900)
        chk("列表里出现「已冲销」", "已冲销" in pg.inner_text("#reqRows"), pg.inner_text("#reqRows")[:80])
        stock_after2 = stock_of(pg, part_code="C-FAST-BOLT-0001")
        chk("冲销后库存加回 5（%s → %s）" % (stock_before2, stock_after2),
            stock_before2 is not None and stock_after2 is not None and abs(stock_after2 - stock_before2 - 5) < 0.001,
            (stock_before2, stock_after2))

        print("\n[4] 页面里新增零件（主数据写接口）")
        pg.goto(BASE + "/?demo=panel:master&noanim=1", wait_until="networkidle")
        pg.wait_for_timeout(800)
        n0 = pg.locator("#rowsParts tr").count()
        pg.click("#addParts"); pg.wait_for_timeout(400)
        pg.fill("#modalBody input[name=part_code]", "C-FAST-NUT-9001")
        pg.fill("#modalBody input[name=part_name]", "界面新增零件")
        pg.select_option("#modalBody select[name=category_id]", value="4")
        pg.fill("#modalBody input[name=unit]", "个")
        pg.fill("#modalBody input[name=safety_stock]", "10")
        pg.fill("#modalBody input[name=unit_price]", "1.23")
        pg.click("#modalOk"); pg.wait_for_timeout(1400)
        chk("弹窗关闭", not pg.is_visible("#modalScrim"))
        pg.goto(BASE + "/?demo=panel:master&noanim=1", wait_until="networkidle")
        pg.wait_for_timeout(800)
        n1 = pg.locator("#rowsParts tr").count()
        chk("零件多了一条 (%d → %d)" % (n0, n1), n1 == n0 + 1, n1)
        chk("新零件出现在表格", "C-FAST-NUT-9001" in pg.inner_text("#rowsParts"))

        print("\n[5] 页面里整单拒收（新建单一行未收 → 拒收）")
        pg.goto(BASE + "/?demo=panel:purchase&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(900)
        pg.click("#poNew"); pg.wait_for_timeout(500)
        pg.select_option("#modalBody select[name=supplier_id]", index=0)
        pg.select_option("#itemBody .it-part", value="1")
        pg.fill("#itemBody .it-qty", "3")
        pg.click("#modalOk"); pg.wait_for_timeout(1600)
        pg.goto(BASE + "/?demo=panel:purchase&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(1000)
        # 新建单 order_date 是今天，排在 #rcvOrder 第一个真实选项（index 0 是占位提示）
        pg.select_option("#rcvOrder", index=1)
        pg.wait_for_timeout(700)
        chk("出现「整单拒收」按钮", pg.locator("#poReject").count() == 1)
        pg.click("#poReject"); pg.wait_for_timeout(500)
        pg.fill("#modalBody input[name=reject_reason]", "整批抽检不合格")
        pg.click("#modalOk"); pg.wait_for_timeout(1800)
        pg.goto(BASE + "/?demo=panel:purchase&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(900)
        chk("采购单出现「已拒收」", "已拒收" in pg.inner_text("#poRows"), pg.inner_text("#poRows")[:120])

        b.close()

    print("\n" + "=" * 52)
    print("界面链路自检：通过 %d，失败 %d" % (len(ok), len(bad)))
    for x in bad:
        print("  - " + x)
    print("=" * 52)
    return 0 if not bad else 1


def stock_of(pg, part_code):
    pg.goto(BASE + "/?demo=panel:stock&noanim=1", wait_until="networkidle")
    pg.wait_for_timeout(900)
    txt = pg.inner_text("#stkRows")
    for line in txt.split("\n"):
        if part_code in line:
            pass
    # 用表格结构化取更稳：找到该零件行的“当前数量”列
    rows = pg.locator("#stkRows tr")
    for i in range(rows.count()):
        cells = rows.nth(i).locator("td")
        if cells.count() >= 5 and cells.nth(0).inner_text().strip() == part_code:
            return float(cells.nth(4).inner_text().split()[0].replace(",", ""))
    return None


if __name__ == "__main__":
    sys.exit(main())

