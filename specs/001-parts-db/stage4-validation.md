# 阶段 4 验证记录（应用最小闭环）

> 日期：2026-12-07 ｜ 对应报告：5.1 功能实现、5.6 系统界面、7.x 测试
> 结论：**接口 56 项、界面 57 项、界面操作链路 10 项全部通过；6 项账实一致性检查全部为 0。**

## 一、本阶段做了什么

把原型（6 个面板、液态玻璃导航）从「静态假数据」接到真实数据库：

1. 登录改为真的查 `sys_user` + 校验密码哈希，会话里带角色与权限；`/` 由 Flask 渲染并注入 `__SESSION__`。
2. 6 个面板全部改为 `fetch('/api/*')` 取数，读一律走视图，库存改动一律走存储过程。
3. 补齐原型需要但契约里没写的写接口（见 `ui-plan.md` §5）：
   基础数据 6 张表的增改删、供应价新版本、BOM（含循环检测）、采购下单、领用申请、驳回。
4. 表格里的「编辑 / 停用 / 删除」、表单弹窗、动态明细行（可加行删行）、盘点/发料确认，全部接上。

## 二、验证环境

| 项 | 值 |
| --- | --- |
| 数据库 | MySQL 8.0.40（MySQL Shell 沙盒实例，端口 3311，独立于本机 3306） |
| 应用账号 | `app_user`（仅 SELECT + 主数据 DML + EXECUTE，无 part_stock/stock_log 写权） |
| 脚本 | `01→07` 全量导入，7 个脚本退出码均为 0 |
| 后端 | Flask 3.1.3 + PyMySQL 2.2.8 + Python 3.x（venv） |
| 浏览器 | 本机 Edge（Playwright 驱动，1600×1000） |

## 三、自检结果

### 3.1 接口链路（`server/tools/smoke_test.py`）—— 56/56

| 分组 | 覆盖内容 |
| --- | --- |
| 登录与权限 | 正确/错误口令、401 |
| 只读接口 | options、零件、仓库、供应商、供应价、BOM、采购、领用、库存、预警、两张报表、总览（13 个） |
| 主数据 | 仓库/类别/零件/供应商增改查；二级类别缺上级被拒；供应价新版本；重复版本被拒 |
| BOM | 新增；反向成环被拒；父子同件被拒 |
| 采购 | 建单、单号格式、金额计算、数量 0 被拒、到货入库、状态推进、已到货不可取消 |
| 领用 | 建单、单价快照、审核发料、**库存不足整笔回滚且库存不变**、驳回 |
| 盘点 | 调账、负数被拒 |
| 角色 | 领料人下单 403、审核 403、只看自己单据 |
| 未登录 | 读接口 401 |

### 3.2 界面渲染（`server/tools/ui_check.py`）—— 45/45

- 登录页元素、错误提示、登录跳转；`__SESSION__` 注入、admin 6 模块全开。
- 总览：4 个 KPI 均出数、流水/待办/预警/消耗 Top 均有行。
- 基础数据 6 个页签行数正确（零件 12、仓库 3、类别 6、供应商 4、供应价 14、BOM 3）。
- 新增弹窗：打开、8 个字段、空表单提交被拦截并显示原因。
- 采购：2 张单、单号来自数据库、比价有结果、入库明细随单切换、新建弹窗可加行。
- 领用：2 张单、明细区有单号、待审核单有「审核通过 · 发料」。
- 库存：12 行、仓库下拉、预警横幅、关键字筛选生效。
- 报表：资金条、合计、消耗行、月份默认值。
- **页面 0 个 JS 异常**。

### 3.3 界面操作链路（`server/tools/ui_flow.py`）—— 10/10

真实鼠标操作，不是调接口：

1. 领用面板 → 新建领用单（选仓、填工单、选零件、填数量）→ 提交成功、列表 2→3 张。
2. 点第一张待审核 → 「审核通过 · 发料」→ 状态变「已发料」→ **库存 500 → 495**（扣 5）。
3. 基础数据 → 新增零件 → 列表 12→13 条，新编码出现在表格里。

### 3.4 账实一致与不变量（SQL 直查）

| 检查 | 结果 |
| --- | --- |
| 库存 = 该仓该零件最后一条流水 `after_qty` | **0 条不一致** |
| 库存 = 全部流水 `change_qty` 累计 | **0 条不一致** |
| 负库存 | 0 |
| 已发料但无审核人 | 0 |
| 已到货但未收完 | 0 |
| 流水 `before_qty + change_qty = after_qty` | 0 条不符 |
| 低于安全库存 | 2 条（演示预警用） |
| 规模 | 零件 12 / 库存行 12 / 流水 14 / 采购单 2 / 领用单 2 |

### 3.5 截图（`prototype/shots-stage4/`）

`00-login`、`01-dashboard`、`02-master`、`03-purchase`、`04-requisition`、`05-stock`、`06-report`、
`07-master-supplies`、`08-purchase-modal`。报告 5.6 从中挑登录 / 库存 / 领用 / 报表四张。

## 四、过程中发现并修掉的问题

| # | 问题 | 处理 |
| --- | --- | --- |
| 1 | `07_seed.sql` 里密码是 `bcrypt` 占位串，应用侧用 PBKDF2 校验 → **任何人都登不进去** | 重新生成 6 个 PBKDF2 哈希写进 seed，演示口令统一 `123456` |
| 2 | 原型 `app.js` 调用了 `loadPanel()`，但工程里**根本没有这个函数** → 打开面板即报错 | 新增 `static/panels.js`，实现全部面板取数与渲染 |
| 3 | `app.html` 没把服务端会话注入前端，`__SESSION__` 恒为游客 → 6 个模块全部上锁 | 模板里注入 `window.__SESSION__`（user/perms/wperms/scope） |
| 4 | `/api/stock` 少了 `part_id`，前端无法按零件定位库存行 | SQL 补 `part_id` |
| 5 | `/api/parts` 少了 `category_id`，编辑保存必失败 | SQL 补 `category_id` |
| 6 | 弹窗里 `#modalErr` 只挂在部分表单里 → 提交时 `null.textContent` 抛错，弹窗关不掉 | 把错误位固定到弹窗结构里 |
| 7 | 无 GSAP（断网）时点开面板会在 `gsap.*` 报错 | `openPanel/closePanel` 加无动效分支，无 GSAP 也能正常用 |
| 8 | Flask 非 debug 模式缓存模板，改完 HTML 不重启看不到效果 | 记录为运行须知（改模板要重启） |
| 9 | seed 里全部零件都高于安全库存，预警页永远是空 | 把 2 个零件的安全库存调到略高于期初库存（M12×50 螺栓 100、固态继电器 25），只改 `safety_stock`，数量与账实一致结论不变 |

## 五、已知限制 / 未在本阶段做

- AI 只做了**预留入口 + 只读样例**（`/api/ai/overview`），没有接大模型、没有做 NL2SQL 与建议审核落库；属选做范围，留阶段 5 决定是否打开。
- GSAP 仍走 CDN；断网时自动降级为无动效（功能不受影响）。本地化打包放到阶段 6。
- 报表「导出」按钮未接（模板未要求，仅界面占位）。
- 行级数据范围（库管只看本仓、领料人只看自己单据）在应用层 `WHERE` 实现，MySQL 8 无 RLS，这一点写进报告 4.9。

## 六、AI 助手（预留）与退出登录

按「导航只保留一套、样式统一」的原则，把这两个入口加进右上角 MENU 扇形，不另做一套导航。

| 入口 | 类型 | 行为 |
| --- | --- | --- |
| AI 助手 | 选做预留（只读） | 打开 `data-k="ai"` 面板：只读视图 `v_ai_stock_overview` 样例 + `ai_request_log` 调用日志 + `ai_suggestion` 建议；顶部标「未启用」 |
| 退出登录 | 动作（无面板） | 收起 MENU 后跳 `/logout`，服务端 `session.clear()` 再回登录页；退出后直接访问 `/` 会被弹回 `/login` |

- 接口：`GET /api/ai/overview`，仅要求登录；`AI_ENABLED=1` 时才显示"已启用"，本期不接大模型、**不执行用户输入的 SQL**。
- 几何：入口从 6 个变 8 个，扇形参数改为 `R=268 / 186° 起 / 每档 13.6°`；实测相邻球中心距 **63.5px**（球径 56px，goo 会把它们连成一片），8 个球全部在视口内，悬停标签正常。
- 权限：AI 与退出登录**不计入** 6 个业务模块，不参与角色判定；领料人登录时锁定项仍只有「基础数据/采购/报表」3 个，可用模块文案仍是「3 / 6」。
- 验证：新增界面断言 10 项（导航 8 入口、含 AI/退出、AI 三张表有行、标注未启用、退出回登录页、退出后 / 被弹回），界面自检从 45 项增至 **55 项，全过，0 JS 报错**。

## 八、分段切换组件（纯 CSS）

基础数据面板的 6 个页签原来是 JS 切换 + 生硬显隐，现改为**纯 CSS 分段切换**：

| 项 | 实现 |
| --- | --- |
| 结构 | `input[type=radio] × 6` + `.seg-bar > label` + `.seg-panes > .seg-pane × 6`，radio 只承担状态，切换逻辑不写在 JS 里 |
| 外观 | **胶囊形**：轨道与滑块 `border-radius:999px`，顶部橙色 hairline 用 inset shadow 随圆角走 |
| 滑块 | 有 GSAP 时 `xPercent`（`0.46s power2.inOut`，起步慢→中段快→末段收住）；无 GSAP 时退回 CSS `translateX(calc(100% * var(--seg-i)))` 0.42s ease-in-out |
| 内容 | 有 GSAP 时**按方向滑动**：旧页朝移动方向滑出 26px 并淡出（0.24s），新页从反方向 30px 处滑入（0.46s）；无 GSAP 时 CSS `opacity + translateY` |
| 档位 | `--seg-n` 控制等分宽度；`--seg-i` 由第 n 个 radio `:checked` 赋值，新增档位只补两条规则 |
| 变量 | `--seg-n / --seg-h / --seg-pad / --seg-dur / --seg-ease / --seg-fade-ease`，颜色沿用全局 token |
| 无障碍 | radio 保留键盘可达（方向键可切档），`:focus-visible` 有焦点环；`prefers-reduced-motion` 下降级为 0.18s 快速滑，不硬切 |

**互斥与降级（两处真冲突，已修）**：
1. **CSS 与 GSAP 抢同一个 transform**：`:checked` 规则原本会在 GSAP 生效时也写 `--seg-i`（位移）与 pane 显隐。现在这些规则全部收在 `.seg:not(.seg--anim)` 下 —— GSAP 接管时 CSS 完全不碰 `transform` / `opacity`，实测 GSAP 模式下 `--seg-i` 为空、只有内联 `transform: translate(...)`。两套动画不再互相覆盖。
2. **系统"关闭动画效果"会杀掉滑块**：`@media (prefers-reduced-motion: reduce)` 原来把过渡设成 `none`，在关闭了 Windows 动画效果的机器上就会看到"瞬移 + 页面直接替换"。现在降级为 **0.18s 快速滑**（不硬切），并加 `?motion=1` 可强制播完整动画、`motion=0` 可强制关。

**GSAP 增强层**（`server/static/seg.js`，按 gsap-core / gsap-timeline 技能写）：
- 只有检测到 `window.gsap` 且非 `?noanim`、非 `prefers-reduced-motion` 时才给 `.seg` 加 `seg--anim`，CSS 过渡同时被关掉，避免两套动画叠加。
- 用 timeline + position 参数把「滑块位移 / 旧档淡出 / 新档上浮」压在同一段时间里；快速连点时 `kill()` 旧时间线只留最新一条。
- 用 transform 别名 `xPercent` 与 `autoAlpha`，不碰 `left/width`；`autoAlpha:0` 自带 `visibility:hidden`，隐藏档不会挡住点击。
- 窗口尺寸变化时只 `gsap.set` 归位，不重播。

**实测**：点击后 150ms 采样，旧档 opacity 0.24、新档 0.78（CSS 模式）——两档确实在交叉过渡；GSAP 模式下 40ms 间隔采样位移曲线为 0→3→4→51→110→202→334→483→602→661→708→727→734（S 形、无跳变），约 520ms 落位；最终精确落在 3 格；连点「零件→BOM」后落到第 5 格、BOM 档 opacity 1；方向键可从零件切到仓库。另测：reduce 默认下仍有中间态（0→31→168→453→635→702），`?motion=1` 时按 GSAP 走完整曲线（0→5→7→48→92→…）。6 档行数 12/3/6/4/14/3 全对，界面自检 **57 项**、链路 **10 项**全过、0 JS 报错。

另有一份**独立可跑的组件演示页** `prototype/switch-demo.html`（不依赖本系统，直接双击打开）：
套餐定价 2 档 / 仓库状况 3 档（WH01/WH02/WH03，含停用仓空状态）/ 库存视图 3 档，三套都复用同一段 CSS。

> 顺带修掉一个真问题：无 GSAP（断网）时，扇形导航的 8 个球原来一直浮在面板上且 `pointer-events:auto`，
> 会**挡住面板里的点击**（实测点「供应价」被「采购」球拦截）。现在静态兜底改为「点 MENU 显示、点球收起」，
> 默认收起，离线也点得动。

## 九、可复现步骤

> 跑界面断言前**先重灌一次 `07_seed.sql`**：`ui_check` 的部分断言依赖初始单据状态（如"首张待审核领用单"），
> 手工演示或上一轮 `ui_flow` 改过状态后会误报。

```
# 1) 建库（root）
mysql --host=127.0.0.1 --port=3311 --user=root --password=*** --default-character-set=utf8mb4 < db/schema/01_schema.sql
... 02~06 ...
mysql ... < db/seed/07_seed.sql

# 2) 起服务
cd server && ..\.venv\Scripts\python.exe app.py

# 3) 三项自检 + 截图
..\.venv\Scripts\python.exe server\tools\smoke_test.py
..\.venv\Scripts\python.exe server\tools\ui_check.py
..\.venv\Scripts\python.exe server\tools\ui_flow.py
..\.venv\Scripts\python.exe server\tools\shots.py
```


