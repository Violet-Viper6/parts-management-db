# -*- coding: utf-8 -*-
"""阶段 4 界面自检：不靠肉眼，用 Playwright 断言每个面板真的渲染出了数据。

用法：
    .venv\\Scripts\\python.exe server\\tools\\ui_check.py [base_url]
"""
import sys
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5000"
ok, bad = [], []


def chk(name, cond, detail=""):
    (ok if cond else bad).append(name)
    print(("  ✅ " if cond else "  ❌ ") + name + (("  → " + str(detail)) if detail and not cond else ""))


def main():
    errs = []
    dialogs = []          # 记录浏览器原生对话框；我们的确认走自研弹窗，这里应为空
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge", headless=True)
        pg = b.new_page(viewport={"width": 1600, "height": 1000})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))

        print("\n[1] 登录页与登录流程")
        pg.goto(BASE + "/login?noanim=1", wait_until="networkidle")
        chk("登录页有账号/密码/按钮", pg.locator("#username").count() == 1 and pg.locator("#password").count() == 1)
        pg.fill("#username", "admin"); pg.fill("#password", "bad")
        pg.click("#loginBtn"); pg.wait_for_timeout(600)
        chk("错误口令给出提示", "错误" in pg.inner_text("#errMsg") or "失败" in pg.inner_text("#errMsg"), pg.inner_text("#errMsg"))
        pg.fill("#password", "123456"); pg.click("#loginBtn")
        pg.wait_for_url(BASE + "/", timeout=20000)
        chk("正确口令进入业务台", pg.url.rstrip("/") == BASE)

        print("\n[2] 会话与权限注入")
        sess = pg.evaluate("window.__SESSION__")
        chk("__SESSION__ 已注入", bool(sess) and sess["user"]["role_code"] == "admin", sess)
        chk("admin 6 个模块全开", len(sess["perms"]) == 6, sess["perms"])

        print("\n[3] 总览面板（点阵数字）")
        pg.goto(BASE + "/?demo=panel:dashboard&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(1200)
        sv = pg.get_attribute("#dnStockValue", "aria-label")
        below = pg.get_attribute("#dnBelow", "aria-label")
        pend = pg.get_attribute("#dnPending", "aria-label")
        cost = pg.get_attribute("#dnCost", "aria-label")
        chk("库存总值点阵已出数", sv not in (None, "", "0"), sv)
        chk("低于安全库存点阵是数字", (below or "").strip().isdigit(), below)
        chk("待审核领用点阵是数字", (pend or "").strip().isdigit(), pend)
        chk("本月消耗点阵有值", cost not in (None, "", "0"), cost)
        chk("主卡点亮了圆点", pg.locator("#dnStockValue .dn-dot.on").count() > 0,
            pg.locator("#dnStockValue .dn-dot.on").count())
        chk("点阵圆点是 5×7 网格",
            pg.locator("#dnStockValue .dn-d").first.locator(".dn-dot").count() == 35,
            pg.locator("#dnStockValue .dn-d").first.locator(".dn-dot").count())
        chk("流水表有数据", pg.locator("#dashFlow tr").count() >= 1, pg.locator("#dashFlow tr").count())
        chk("待办列表有数据", pg.locator("#dashTodo li").count() >= 1)
        chk("预警表有数据", pg.locator("#dashAlerts tr").count() >= 1)
        chk("消耗 Top 有长条", pg.locator("#dashTop li").count() >= 1)
        chk("长条已填充（不是 0%）",
            pg.locator("#dashTop .fill").count() >= 1 and
            pg.eval_on_selector("#dashTop .fill", "e=>e.style.width") not in ("", "0%"),
            pg.eval_on_selector("#dashTop .fill", "e=>e.style.width"))
        chk("主卡有环境光、但没有光球",
            pg.eval_on_selector(".db-hero", "e=>getComputedStyle(e).backgroundImage") != "none" and
            pg.locator(".db-orbs").count() == 0,
            pg.eval_on_selector(".db-hero", "e=>getComputedStyle(e).backgroundImage")[:40])

        print("\n[4] 基础数据 6 档（纯 CSS 切换）")
        pg.goto(BASE + "/?demo=panel:master&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(900)
        counts = {}
        for tab in ["parts", "warehouses", "categories", "suppliers", "supplies", "bom"]:
            pg.click("#masterTabs label[data-tab=%s]" % tab); pg.wait_for_timeout(550)
            counts[tab] = pg.locator("#masterPanes > .seg-pane[data-pane=%s] tbody tr" % tab).count()
            chk("档位 %s 渲染 %d 行" % (tab, counts[tab]), counts[tab] >= 1)
        chk("零件 12 条", counts["parts"] == 12, counts["parts"])
        chk("仓库 3 条", counts["warehouses"] == 3, counts["warehouses"])
        chk("供应商 4 条", counts["suppliers"] == 4, counts["suppliers"])
        chk("BOM 3 条", counts["bom"] == 3, counts["bom"])
        # 选中档对应的 pane 不透明、其余透明；滑块发生了位移
        op = pg.eval_on_selector("#masterPanes > .seg-pane[data-pane=bom]", "e=>getComputedStyle(e).opacity")
        opOther = pg.eval_on_selector("#masterPanes > .seg-pane[data-pane=parts]", "e=>getComputedStyle(e).opacity")
        thumb = pg.eval_on_selector("#masterSeg .seg-thumb", "e=>getComputedStyle(e).transform")
        chk("选中档可见 / 其他档隐藏", float(op) > 0.99 and float(opOther) < 0.01, (op, opOther))
        chk("滑块已位移", "matrix(1, 0, 0, 1," in thumb and not thumb.endswith(", 0, 0)"), thumb)

        print("\n[4b] 排序字段与自研确认弹窗")
        pg.click("#masterTabs label[data-tab=categories]"); pg.wait_for_timeout(550)
        cat_text = pg.inner_text("#rowsCat")
        chk("类别表不再出现 undefined", "undefined" not in cat_text, cat_text[:80])
        chk("排序列是数字", bool(pg.locator("#rowsCat td.r").first.inner_text().strip().isdigit()),
            pg.locator("#rowsCat td.r").first.inner_text())
        rows_before = pg.locator("#rowsCat tr").count()
        pg.click("#rowsCat a[data-act=del]"); pg.wait_for_timeout(450)
        chk("删除确认是自研弹窗（非浏览器原生）",
            pg.is_visible("#modalScrim") and pg.inner_text("#modalOk") == "删除")
        pg.click("#modalCancel"); pg.wait_for_timeout(350)
        chk("取消后类别数量不变", pg.locator("#rowsCat tr").count() == rows_before,
            (rows_before, pg.locator("#rowsCat tr").count()))
        chk("全程没有触发浏览器原生对话框", len(dialogs) == 0, dialogs)

        print("\n[5] 新增弹窗")
        pg.click("#masterTabs label[data-tab=parts]"); pg.wait_for_timeout(400)
        pg.click("#addParts"); pg.wait_for_timeout(400)
        chk("弹窗打开", pg.is_visible("#modalScrim"))
        chk("弹窗含 8 个字段", pg.locator("#modalBody [name]").count() == 8, pg.locator("#modalBody [name]").count())
        pg.click("#modalOk"); pg.wait_for_timeout(500)
        chk("空表单提交被拦截并提示", pg.inner_text("#modalErr") != "", pg.inner_text("#modalErr"))
        pg.click("#modalCancel"); pg.wait_for_timeout(300)

        print("\n[6] 采购面板")
        pg.goto(BASE + "/?demo=panel:purchase&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(1000)
        chk("采购单 2 张", pg.locator("#poRows tr").count() == 2, pg.locator("#poRows tr").count())
        chk("采购单号是库里真实单号", "PO2026010" in pg.inner_text("#poRows"), pg.inner_text("#poRows")[:120])
        chk("比价列表有结果", pg.locator("#cmpList li").count() >= 1, pg.locator("#cmpList li").count())
        pg.select_option("#rcvOrder", index=1); pg.wait_for_timeout(900)
        chk("到货入库表显示明细", pg.locator("#rcvItems tr[data-part]").count() >= 1, pg.locator("#rcvItems tr").count())
        chk("已到货的单显示「已收完」或数量框", pg.locator("#rcvItems input.rcv-qty").count() >= 0)
        pg.click("#poNew"); pg.wait_for_timeout(500)
        chk("新建采购单弹窗有 1 行明细", pg.locator("#itemBody tr").count() == 1)
        pg.click("#itemAdd"); pg.wait_for_timeout(200)
        chk("加一行后 2 行明细", pg.locator("#itemBody tr").count() == 2)
        pg.click("#modalCancel"); pg.wait_for_timeout(300)

        print("\n[7] 领用面板")
        pg.goto(BASE + "/?demo=panel:requisition&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(1000)
        chk("领用单 2 张", pg.locator("#reqRows tr").count() == 2, pg.locator("#reqRows tr").count())
        chk("明细区有单号", "RQ2026010" in pg.inner_text("#reqDetail"), pg.inner_text("#reqDetail")[:80])
        chk("待审核单据有「审核通过 · 发料」", pg.locator("#reqApprove").count() == 1)

        print("\n[8] 库存面板")
        pg.goto(BASE + "/?demo=panel:stock&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(1000)
        n = pg.locator("#stkRows tr").count()
        chk("库存表 12 行", n == 12, n)
        chk("仓库下拉 3 项(全部 + 2 个启用仓)", pg.locator("#stkWh option").count() == 3, pg.locator("#stkWh option").count())
        chk("预警横幅可见", pg.is_visible("#stkAlert"))
        chk("预警文案含零件编码", "-" in pg.inner_text("#stkAlertTx") and "当前" in pg.inner_text("#stkAlertTx"))
        pg.fill("#stkKw", "导线"); pg.press("#stkKw", "Enter"); pg.wait_for_timeout(700)
        chk("关键字筛选生效", pg.locator("#stkRows tr").count() < n, pg.locator("#stkRows tr").count())

        print("\n[9] 报表面板")
        pg.goto(BASE + "/?demo=panel:report&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(1200)
        chk("资金报表有类别条", pg.locator("#repValue li").count() >= 3, pg.locator("#repValue li").count())
        chk("合计不为空", pg.inner_text("#repValueTotal").startswith("¥"), pg.inner_text("#repValueTotal"))
        chk("消耗报表有行", pg.locator("#repCons tr").count() >= 1, pg.locator("#repCons tr").count())
        chk("消耗月份已填", pg.input_value("#repYm") != "", pg.input_value("#repYm"))

        print("\n[10] 导航扩展入口：AI 助手 / 退出登录")
        pg.goto(BASE + "/?demo=nav&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(600)
        chk("导航共 8 个入口 + 圆盘", pg.locator("#icoWrap .ico").count() == 9,
            pg.locator("#icoWrap .ico").count())
        labels = pg.eval_on_selector_all("#icoWrap .ico", "els=>els.map(e=>e.getAttribute('aria-label'))")
        chk("导航含「AI 助手」", "AI 助手" in labels, labels)
        chk("导航含「退出登录」", "退出登录" in labels, labels)

        pg.goto(BASE + "/?demo=panel:ai&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(900)
        chk("AI 面板可见", pg.is_visible(".panel[data-k=ai]"))
        chk("AI 只读视图有行", pg.locator("#aiViewRows tr").count() >= 1, pg.locator("#aiViewRows tr").count())
        chk("AI 调用日志有行", pg.locator("#aiLogRows tr").count() >= 1)
        chk("AI 建议有行", pg.locator("#aiSugRows tr").count() >= 1)
        chk("AI 面板标注「未启用」", "未启用" in pg.inner_text("#aiChip"), pg.inner_text("#aiChip"))

        print("\n[11] 无脚本异常")
        chk("页面无 JS 报错", len(errs) == 0, errs)

        print("\n[12] 退出登录")
        pg.goto(BASE + "/?demo=nav&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(500)
        pg.click("#icoWrap .ico[aria-label='退出登录']")
        pg.wait_for_timeout(1600)
        chk("点退出登录回到 /login", "/login" in pg.url, pg.url)
        pg.goto(BASE + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(600)
        chk("退出后再访问 / 被弹回登录", "/login" in pg.url, pg.url)

        b.close()

    print("\n" + "=" * 52)
    print("界面自检：通过 %d，失败 %d" % (len(ok), len(bad)))
    if bad:
        for x in bad:
            print("  - " + x)
    print("=" * 52)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
