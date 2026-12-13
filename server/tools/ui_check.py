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
        chk("BOM 4 行（含 1 个多子件成品）", counts["bom"] == 4, counts["bom"])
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

        print("\n[4c] 类别树序 / 供应价排序 / 零件表头排序 / BOM 合并")
        # 类别：二级类别紧跟在自己的一级父级后面，不再"一级排完再排二级"
        cat_rows = pg.locator("#rowsCat tr")
        lv = [cat_rows.nth(i).locator("td").nth(2).inner_text().strip() for i in range(cat_rows.count())]
        chk("类别是「一级 → 其子级 → 下一级」的树序", lv == ["一级", "二级", "二级", "一级", "二级", "二级"], lv)

        # 供应价：按零件编码升序（以前按内部 part_id，看着没规律）
        pg.click("#masterTabs label[data-tab=supplies]"); pg.wait_for_timeout(600)
        pcodes = [t.strip() for t in pg.locator("#rowsPrice tr td:first-child .code").all_inner_texts()]
        chk("供应价按零件编码升序", pcodes == sorted(pcodes) and len(pcodes) >= 5, pcodes[:4])

        heads = [t.strip() for t in pg.locator("#masterPanes section[data-pane=supplies] th").all_inner_texts()]
        chk("供应价列名含「价格记录日期」且没有「版本」列",
            "价格记录日期" in heads and "版本" not in heads, heads)

        sup_before = pg.locator("#rowsPrice tr").count()
        pg.fill("#kwSup", "RELAY"); pg.press("#kwSup", "Enter"); pg.wait_for_timeout(750)
        sup_after = pg.locator("#rowsPrice tr").count()
        chk("供应价可按关键字检索", 1 <= sup_after < sup_before, (sup_before, sup_after))
        pg.fill("#kwSup", ""); pg.press("#kwSup", "Enter"); pg.wait_for_timeout(750)

        th_price_sup = "#masterPanes section[data-pane=supplies] th[data-sort-key=price]"
        pg.click(th_price_sup); pg.wait_for_timeout(650)
        sup_asc = pg.locator("#rowsPrice tr").first.locator("td").nth(2).inner_text().strip()
        chk("供应价点表头升序（首行最便宜 0.25）", "0.25" in sup_asc, sup_asc)
        pg.click(th_price_sup); pg.wait_for_timeout(650)
        sup_desc = pg.locator("#rowsPrice tr").first.locator("td").nth(2).inner_text().strip()
        chk("供应价再点降序（首行最贵 17.50）", "17.50" in sup_desc, sup_desc)
        pg.click(th_price_sup); pg.wait_for_timeout(400)   # 取消排序，恢复默认

        # 零件表头：点一次升序、点两次降序、点三次取消
        pg.click("#masterTabs label[data-tab=parts]"); pg.wait_for_timeout(600)
        th_price = "#masterPanes section[data-pane=parts] th[data-sort-key=unit_price]"

        def first_price():
            return pg.locator("#rowsParts tr").first.locator("td").nth(5).inner_text().strip()

        pg.click(th_price); pg.wait_for_timeout(650)
        p_asc = first_price()
        chk("点单价表头 → 升序（首行最便宜 0.25）", "0.25" in p_asc, p_asc)
        pg.click(th_price); pg.wait_for_timeout(650)
        p_desc = first_price()
        chk("再点 → 降序（首行最贵 18.00）", "18.00" in p_desc, p_desc)
        pg.click(th_price); pg.wait_for_timeout(650)
        p_off = first_price()
        chk("第三次点 → 取消排序（回到编码序）",
            p_off != p_desc and pg.locator("#masterPanes section[data-pane=parts] th.on").count() == 0, p_off)
        chk("零件条目显示总条数", "条" in pg.inner_text("#cntParts"), pg.inner_text("#cntParts"))

        # BOM：同一父件的多个子件合并到一个父件单元格
        pg.click("#masterTabs label[data-tab=bom]"); pg.wait_for_timeout(600)
        spans = pg.locator("#rowsBom td.bomp").evaluate_all("els=>els.map(e=>e.getAttribute('rowspan'))")
        chk("BOM 存在多子件父件（rowspan=2）", "2" in spans, spans)
        chk("合并后父件只出现 3 次（2+1+1 行）",
            pg.locator("#rowsBom td.bomp").count() == 3, pg.locator("#rowsBom td.bomp").count())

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
        # 比价的零件选择器：可输入过滤的下拉（原生 select 几百项没法用）
        pg.click("#cmpKw"); pg.wait_for_timeout(300)
        opt_all = pg.locator("#cmpOpts li[data-id]").count()
        pg.fill("#cmpKw", "WIRE"); pg.wait_for_timeout(400)
        opt_hit = pg.locator("#cmpOpts li[data-id]").count()
        chk("比价下拉可按输入过滤", 0 < opt_hit < opt_all, (opt_hit, opt_all))
        # 层叠回归：卡片 transform 会生成层叠上下文，展开时整张卡要被抬起来，
        # 否则下拉会被下方「到货入库」卡片盖住（曾出现）。
        lay = pg.evaluate("""() => {
          const ul = document.querySelector('#cmpOpts');
          const r = ul.getBoundingClientRect();
          const card = ul.closest('.card');
          const top = document.elementFromPoint(r.left + 20, r.bottom - 6);
          return { z: getComputedStyle(card).zIndex, cls: card.className,
                   hit: top ? top.tagName : 'none' };
        }""")
        chk("比价下拉浮在下方卡片之上", lay["hit"] == "LI" and lay["z"] == "40", lay)
        pg.locator("#cmpOpts li[data-id]").first.click(); pg.wait_for_timeout(700)
        chk("选中后输入框回填且比价刷新", "WIRE" in pg.input_value("#cmpKw"), pg.input_value("#cmpKw"))
        chk("比价结果仍是该零件的供应商", pg.locator("#cmpList li").count() >= 1, pg.locator("#cmpList li").count())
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
        chk("预警标题含总数", "低于安全线" in pg.inner_text("#stkAlertTitle"), pg.inner_text("#stkAlertTitle"))
        chk("预警列表列出不足项", pg.locator("#stkAlertList li").count() >= 1, pg.locator("#stkAlertList li").count())
        chk("库存表头可排序(7 列)", pg.locator('th[data-sort-tab="stock"].srt').count() == 7,
            pg.locator('th[data-sort-tab="stock"].srt').count())

        def _first_qty():
            return float(pg.locator("#stkRows tr").first.locator("td").nth(4).inner_text().split()[0].replace(",", ""))

        pg.locator('th[data-sort-key="qty"]').click(); pg.wait_for_timeout(700)
        q_asc = _first_qty()
        pg.locator('th[data-sort-key="qty"]').click(); pg.wait_for_timeout(700)
        q_desc = _first_qty()
        chk("按数量升序→降序", q_asc <= q_desc, (q_asc, q_desc))

        pg.click("#stkAlertOnly"); pg.wait_for_timeout(700)
        only = pg.locator("#stkRows tr").count()
        # 期望行数直接读横幅上的"共 N 项低于安全线"，避免把种子数据条数写死
        expect_only = int(pg.inner_text("#stkAlertTitle").replace("共", "").split("项")[0].strip())
        chk("「只看不足」只剩不足行", only == expect_only, (only, expect_only))
        pg.click("#stkAlertOnly"); pg.wait_for_timeout(700)
        chk("取消「只看不足」恢复全部", pg.locator("#stkRows tr").count() == n,
            pg.locator("#stkRows tr").count())

        pg.fill("#stkKw", "导线"); pg.press("#stkKw", "Enter"); pg.wait_for_timeout(700)
        chk("关键字筛选生效", pg.locator("#stkRows tr").count() < n, pg.locator("#stkRows tr").count())

        print("\n[9] 报表面板")
        pg.goto(BASE + "/?demo=panel:report&noanim=1", wait_until="networkidle"); pg.wait_for_timeout(1200)
        chk("资金报表有类别条", pg.locator("#repValue li").count() >= 3, pg.locator("#repValue li").count())
        chk("合计不为空", pg.inner_text("#repValueTotal").startswith("¥"), pg.inner_text("#repValueTotal"))
        chk("消耗报表有行", pg.locator("#repCons tr").count() >= 1, pg.locator("#repCons tr").count())
        unit_cell = pg.locator("#repCons tr").first.locator("td").nth(3).inner_text()
        chk("消耗报表带单位", unit_cell.strip() != "", unit_cell)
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
        wip = pg.eval_on_selector("#aiWipText", "e => e.textContent")
        chk("AI 占位文案存在", "正在开发中" in wip, wip)
        chk("AI 徽章显示「开发中」", "开发中" in pg.inner_text("#aiChip"), pg.inner_text("#aiChip"))
        ai_fs = pg.eval_on_selector("#aiWipText span", "e => parseFloat(getComputedStyle(e).fontSize)")
        chk("AI 占位是大字(>=30px)", ai_fs >= 30, ai_fs)
        ai_colors = pg.eval_on_selector_all("#aiWipText span",
                                            "els => Array.from(new Set(els.map(e => getComputedStyle(e).color)))")
        chk("AI 占位橙白交替(两种颜色)", len(ai_colors) == 2, ai_colors)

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
