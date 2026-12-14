# 前端接口契约（ui-plan.md）v2.3

> **v2.3（2026-12-14 晚，ADR-028）**：消耗按流水时间计净额；比价标“最低报价”；缺件申请提示且禁止；BOM 区分直接与递归子件；Q1/Q2 保持现状，Q6～Q8 不增加工作。
> **v2.2（2026-12-14）**：新增独立 `supply.write` 与 `stock_log.read`；落地五角色流水矩阵、领用单相关流水、类别严格两级、编码类别前缀、采购终态入库拦截；新增 `idx_log_time(log_time,id)`。
> **v2.1（2026-12-14）**：按 ADR-026 补入 BOM 展开、慢动预警、类别消耗、资金指标、领用缺件提示与采购自动带价；验收以 `docs/需求逐句验收矩阵.md` 为准。
> **v2.0 重写说明（2026-12-10）**：本版**以现有实现为准**，从这一版起作为后续开发的契约。
> 写它的原因：v1.0（阶段 3）是按"每个功能一个页面"设想的，里面有三条和实现不一致——18 个独立页面路由、列表接口支持 `page/size`、供应价列表含 `is_latest`。
> 用户决定：**不必再维持 v1 那套设计**，按现在的代码重写契约，历史上那版作废。
> 前端形态：Jinja2 薄壳 + 原生 H5/CSS/JS，**单页 + 面板**，不是"一个功能一个网址"。

---

## 一、页面形态（按实现写）

### 1.1 真实路由只有三个

| 路由 | 方法 | 作用 |
| --- | --- | --- |
| `/login` | GET | 登录页（未登录时访问任何页面都会被弹到这里） |
| `/` | GET | 业务台：登录后所有功能都在这一页里，靠面板切换 |
| `/logout` | GET | 清会话，跳回登录页 |

除此之外**没有** `/warehouses`、`/parts`、`/purchases` 这样的独立路由。v1.0 列的 18 个页面路由全部作废。

### 1.2 业务台内部：6 个业务面板 + AI 预留面板 + 退出

| 面板 key | 面板名 | 负责的模块 | 取数接口 |
| --- | --- | --- | --- |
| `dashboard` | 总览 | dashboard | `/api/dashboard/summary` |
| `master` | 基础数据 | master | `/api/parts`、`/api/categories`、`/api/warehouses`、`/api/suppliers`、`/api/supplies`、`/api/bom`、`/api/options` |
| `purchase` | 采购 | purchase | `/api/purchases`、`/api/purchases/<id>`、`/api/supplies/compare` |
| `requisition` | 领用 | requisition | `/api/requisitions`、`/api/requisitions/<id>` |
| `stock` | 库存 | stock | `/api/stock`、`/api/stock/alerts` |
| `report` | 报表 | report | `/api/reports/stock-value`、`/api/reports/consumption` |
| `ai` | AI 助手 | 无（**不在本项目排期**） | `/api/ai/overview`（占位，永远显示"未启用"） |

基础数据面板内部还有 6 个页签（零件 / 仓库 / 类别 / 供应商 / 供应价 / BOM），页签切换由纯 CSS 完成，不重新请求页面。

### 1.3 调试用 URL 参数（方便演示与截图）

| 参数 | 作用 |
| --- | --- |
| `?demo=panel:<key>` | 登录后直接打开某个面板，例如 `?demo=panel:purchase` |
| `?demo=nav` | 自动展开右上角 MENU |
| `?noanim=1` | 关掉进场动画，截图用 |
| `?motion=1` | 强制走完整 GSAP 动画（默认会尊重系统"减少动态效果"设置） |

---

## 二、通用约定

1. **返回体统一**：`{ "code": 0, "msg": "ok", "data": ... }`。`code` 为 0 表示成功，非 0 时 `msg` 是给人看的中文错误原因，前端直接展示。
2. **状态码**：`401` 未登录（前端跳 `/login`）；`403` 已登录但没有该权限；`400` 参数或业务校验失败（同时 `code` 非 0）。
3. **列表接口不分页**：v1.0 写的 `page`、`size` **不存在**，调用时传了也会被忽略。所有列表一次取固定上限（零件 200 条、供应价 300 条、库存 300 条、采购单 8 张、领用单 10 张）。
4. **总数走响应头**：带上限的列表接口会在响应头里放 `X-Total`（真实总条数）。当 `X-Total` 大于返回条数时，界面必须显示"已截断"，不能假装数据只有这么多。
5. **返回形状两种，按接口定**：
   - 数组：`/api/parts`、`/api/categories`、`/api/warehouses`、`/api/suppliers`、`/api/supplies`、`/api/bom`、`/api/stock/alerts`
   - 对象：`/api/purchases` 返回 `{orders:[...]}`；`/api/requisitions`、`/api/stock` 返回 `{rows:[...]}`；两个报表接口返回 `{rows, total, max, ...}`
6. **不支持跨域**：前端与接口同源（同一个 Flask 进程），请求带 `credentials: same-origin`。

---

## 三、接口总表

> 权限列的含义：`登录` = 只要登录就能调；`模块:xxx` = 该角色必须能看到这个模块（`require_module`）；`写权限:xxx` = 必须具备这个写权限（`require_perm`）。

### 3.1 会话与公共

| 方法与路径 | 权限 | 关键入参 | 出参 | 依赖 |
| --- | --- | --- | --- | --- |
| `POST /api/login` | 无 | `username`、`password` | `user{id,real_name,role_code,role_name,username,warehouse_id,wh_name}` | `sys_user`、`sys_role` |
| `GET /api/me` | 登录 | — | 当前用户 + `perms`（可见模块）+ `wperms`（写权限）+ `scope` | 同上 |
| `GET /api/health` | 无 | — | `{mysql, parts}`（库版本、零件数），用于探活 | 无 |
| `GET /api/options` | 登录 | — | 启用中的零件 / 仓库 / 供应商 / 类别，供表单下拉；**库管员的仓库下拉=自己负责的仓（可多个，含已停用）**；另返回 `keepers`（可选负责人的库管员列表） | `part`、`warehouse`、`supplier`、`parts_category`、`sys_user` |

> `/api/options` 故意只要登录权限：生产领料人也要建领用单，必须能拿到零件和仓库下拉。

### 3.2 总览

| 方法与路径 | 权限 | 关键入参 | 出参 | 依赖 |
| --- | --- | --- | --- | --- |
| `GET /api/dashboard/summary` | 模块:dashboard | `ym`（可选，默认本月） | 库存总值、预警、待办、消耗、最近流水等；`flow_allowed` 决定流水面板是否锁定；管理员看全部仓，主管仅启用仓，库管员仅本人仓，采购员/领料人 `flow=[]`；管理员显示真实姓名，主管/库管只显示 username | `v_part_stock`、`v_stock_value`、`v_consumption_monthly`、`stock_log`、`requisition` |

### 3.3 基础数据（master）

| 方法与路径 | 权限 | 关键入参 | 说明 |
| --- | --- | --- | --- |
| `GET /api/parts` | 模块:master | `keyword`（编码/名称模糊）、`category_id`、`sort`、`dir` | 数组；`sort` 只接受白名单 `code / name / cat / safety / unit_price / updated`；默认按编码升序；上限 200，带 `X-Total` |
| `POST /api/parts` | 写权限:master.write | 编码、名称、类别、单位、安全库存、参考单价、状态 | 编码唯一；须为 `所选类别编码-数字流水号`，大写字母/数字/短横线 |
| `PUT /api/parts/<id>` | 写权限:master.write | 同上 | 改编码或换类别时校验完整规则；历史编码和类别均不变时允许改其他字段 |
| `DELETE /api/parts/<id>` | 写权限:master.write | — | 被库存或单据引用时拒绝，应改"停用" |
| `GET /api/categories` | 登录 | `sort`、`dir`（可选） | 数组；两级树，二级紧跟其父级返回。`sort ∈ {code,name,sort}`：**只在同级之间排序**——一级排一级的、二级仍紧跟自己的父级，不会把树拉平；不传 `sort` 时按「父级排序号 → 一级 → 组内排序号」成组返回 |
| `POST /api/categories` | 写权限:master.write | `level`、`parent_id`、编码、名称、`sort_no` | 一级不能有父；二级必须有一级父级；禁止第三级 |
| `PUT/DELETE /api/categories/<id>` | 写权限:master.write | — | 二级父级仍须是一级；有子类者不能降为二级；有子类或零件时拒绝删除 |
| `GET /api/warehouses` | 登录 | — | 数组；**库管员只返回自己负责的仓（可多个）；领料人只返回启用仓**，其他角色返回全部；含 `keeper_id`、`keeper_name` |
| `POST /api/warehouses` | 写权限:master.write | 编码、名称、地址、状态、`keeper_id`（负责库管员，可空） | 一个仓一个负责人；`keeper_id` 必须是库管员账号 |
| `PUT/DELETE /api/warehouses/<id>` | 写权限:master.write | 同上 | 被库存/单据引用时拒绝删除 |
| `GET /api/suppliers` | 模块:master | — | 数组（含联系人、电话、信用等级） |
| `POST /api/suppliers` | 写权限:master.write | 编码、名称、联系人、信用等级(1–5) | — |
| `PUT/DELETE /api/suppliers/<id>` | 写权限:master.write | — | 有供应价/采购单时拒绝删除 |
| `GET /api/supplies` | 模块:master | `keyword`（零件编码/名称/供应商）、`part_id`、`sort`、`dir` | 数组；`sort` 白名单 `code / supplier / price / date / lead / moq`；默认"零件编码 → 供应商 → 价格记录日期倒序"；上限 300，带 `X-Total` |
| `POST /api/supplies` | 写权限:**supply.write**（管理员、采购员） | `supplier_id`、`part_id`、`effective_date`、`supply_price`、`lead_time_days`、`min_order_qty` | 同一供应商×零件×日期只能有一条；供应商与零件均须启用 |
| `DELETE /api/supplies/<sid>/<pid>/<eff>` | 写权限:**supply.write**（管理员、采购员） | — | 按"供应商 + 零件 + 价格记录日期"三个键删一条；不授予其他主数据写权限 |
| `GET /api/bom` | 模块:master | — | 数组；按父件分组返回，界面用 `rowspan` 合并父件单元格 |
| `GET /api/bom/expand` | 登录（领料人也可查缺件） | `part_id`、`qty` | `{parent, qty, direct_count, rows, shortage}`；递归展开全部层级，按零件汇总需求，对比启用仓可用量并计算缺口；页面区分直接子件数与递归零件数；只读 |
| `POST /api/bom` | 写权限:master.write | `parent_part_id`、`component_part_id`、`qty` | 应用层做多级成环检测；父件=子件被 CHECK 拒绝 |
| `DELETE /api/bom/<bid>` | 写权限:master.write | — | — |

> **供应价口径（重要）**：`supply.effective_date` 在本系统里表示**"这条价格是哪天记录的"**，页面列名是「价格记录日期」。
> 价格记录页不标“最新/当前生效”，取哪条由人判断；**采购下单例外地需要一个默认值**：取日期最新的一条供应价填入，但允许人工覆盖，无报价则提示。见 ADR-026。

### 3.4 采购

| 方法与路径 | 权限 | 关键入参 | 说明 |
| --- | --- | --- | --- |
| `GET /api/purchases` | 模块:purchase | — | `{orders:[...]}`，按下单日期倒序取前 8 张 |
| `GET /api/purchases/<id>` | 模块:purchase | — | `{head, items}`，明细含订购量/已收量 |
| `POST /api/purchases` | 写权限:purchase.create | `supplier_id`、`items[{part_id,quantity,unit_price}]`、`expected_date`、`remark` | 主表+明细一个事务；单号 `PO+YYYYMMDD+3位`；同一零件在一张单里只能出现一次；单价为空/0 时取该供应商日期最新报价，返回 `no_quote` 提示未报价零件 |
| `GET /api/supplies/quotes` | 模块:master | `supplier_id` | 返回该供应商对各零件的日期最新报价，供建单页选中供应商后自动填价 |
| `POST /api/purchases/<id>/receive` | 写权限:purchase.receive | `part_id`、`warehouse_id`、`qty` | **调 `sp_receive_purchase`**：先锁采购单并仅允许「已下单/部分到货」，再锁库存行 → 加库存 → 写「入库」流水 → 回写已收量 → 改状态；已取消/已拒收/草稿/已到货均拒绝；库管员只能入自己仓，**停用仓一律 403** |
| `POST /api/purchases/<id>/cancel` | 写权限:purchase.create | — | 只有「草稿 / 已下单」且未到货过才能取消 |
| `GET /api/supplies/compare?part_id=` | 模块:purchase | `part_id`（不传则取供应关系最多的零件） | `{part, rows}`，按价格升序，仅列启用供应商，第一行标“最低报价”（不是综合最优） |

> **契约边界**：自动带出的是可修改的默认报价，不是不可争议的“当前生效价”；无报价只提示并允许人工补价，不做硬禁止。

### 3.5 领用

| 方法与路径 | 权限 | 关键入参 | 说明 |
| --- | --- | --- | --- |
| `GET /api/requisitions` | 模块:requisition | — | `{rows:[...]}`，前 10 张；**领料人只看自己的单据；库管员只看自己仓的单据**（应用层拼 `WHERE`） |
| `GET /api/requisitions/<id>` | 模块:requisition | — | `{head, items, logs}`；明细含单位；`logs` 只含本单流水：领料人必须本人单据且不返回操作人；管理员显示真实姓名，主管/库管显示 username；主管仍仅启用仓 |
| `POST /api/requisitions` | 写权限:requisition.create | `warehouse_id`、`work_order_no`、`equipment_no`、`items[{part_id,quantity}]` | 单价取零件参考价快照；实时查询所选仓可用库存，**不足则返回 400 + `data.shortage` 缺口明细，禁止生成单据**；单号 `RQ+YYYYMMDD+3位`；状态「待审核」；库管员只能给自己仓建单（403），停用仓拒绝；发料时再次硬校验 |
| `POST /api/requisitions/<id>/approve` | 写权限:requisition.approve | — | **调 `sp_issue_requisition`**：逐行校验库存 → 行锁扣减 → 写「领用出库」流水 → 状态「已发料」；任一行不足则整单回滚；**停用仓拒绝** |
| `POST /api/requisitions/<id>/reject` | 写权限:requisition.approve | — | 只允许「待审核」的单据；状态置「已驳回」（不记账的作废），**库存不动、不写流水** |
| `POST /api/requisitions/<id>/reverse` | 写权限:requisition.approve | — | **调 `sp_reverse_requisition`**：只允许「已发料」，逐行行锁把库存加回 → 写「领用退回」流水 → 状态「已冲销」；整单全额、只能冲一次；**停用仓拒绝**（需先启用仓库） |

> **状态语义（已实施）**：「已驳回」= 不记账的作废（待审核阶段驳回）；「已冲销」= 发料后整单退回（库存加回 + 写「领用退回」）。两者都是终态，均不得改回待审核。状态迁移仅允许待审核→已发料/已驳回、已发料→已冲销，见 ADR-023 与 2026-12-14 状态加固。

### 3.6 库存

| 方法与路径 | 权限 | 关键入参 | 说明 |
| --- | --- | --- | --- |
| `GET /api/stock` | 模块:stock | `keyword`、`warehouse_id`、`below_safety=1`、`sort`、`dir` | `{rows:[...]}` + `X-Total`；`sort` 白名单 `code/name/wh/cat/qty/safety/status`（服务端拼列，不接受任意串）；**库管员只能看到自己仓**（传别的仓=空）；**领料人可看所有启用仓，停用仓不返回**；上限 300 |
| `GET /api/stock/alerts` | 模块:stock | `type=low|slow`、`days`（slow 默认 90） | `low` 为低于安全库存清单；`slow` 为超过天数未动碰（含从未动碰）且有库存的清单；**库管员只返回自己仓**；页面支持低安全线横幅与「慢动预警」 |
| `POST /api/stock/check` | 写权限:stock.check | `warehouse_id`、`part_id`、`new_qty` | **调 `sp_adjust_stock`**：把账面改成实盘数，差额写「盘点调整」流水；新数量不能为负；库管员只能盘点自己仓，**停用仓一律 403** |

> **流水可见唯一真源**：管理员=全部仓（含停用历史）；主管=全部启用仓；库管员=本人负责仓；采购员=无全局流水；领料人=无全局流水，但本人单据详情可看本单出入库且无操作人。面板由 `stock_log.read` 驱动，无权限显示锁定。流水字段为时间、零件编码/名称、变动类型、变动数量、操作人（按上述脱敏规则）。

### 3.7 报表

| 方法与路径 | 权限 | 关键入参 | 说明 |
| --- | --- | --- | --- |
| `GET /api/reports/stock-value` | 模块:report | — | `{rows,total,max,slow_amount,slow_count,slow_ratio,year_consumption,turnover}`；呆滞=90 天未动碰且有库存；周转率=近12月消耗金额÷当前库存金额 |
| `GET /api/reports/consumption` | 模块:report | `ym`（默认本月）、`category_id`（可选） | `{ym,rows,count,cats,total,max,category_id}`；按 `stock_log.log_time` 计净消耗（出库正、退回负），金额用领用明细单价快照；零件明细取前 8，`total` 为过滤后合计，`cats` 为当月各类别汇总 |

### 3.8 AI（占位，不在排期）

| 方法与路径 | 权限 | 说明 |
| --- | --- | --- |
| `GET /api/ai/overview` | 登录 | 只读：库存全景视图样例 + 调用日志 + 建议列表。**页面已不用它**：界面整页为「（正在开发中......）」大字占位（橙白交错），所有角色一致；接口与只读视图保留，方便将来接入 |

> 用户已明确：**所有涉及 AI 的模块与文档都不在本项目排期内**，属于全部开发与答辩结束后才考虑的扩展。页面现在只显示"开发中"占位，接口保留只为证明"表结构和只读边界已经留好"。

> **行级仓库范围**：MySQL 8.0 没有行级权限（RLS），范围由应用层统一拼 `WHERE warehouse_id IN (...)`（`keeper_wh_ids` 按 `warehouse.keeper_id` 查当前库管员负责的仓，支持一人多仓），覆盖库存、预警、盘点、入库、领用列表/详情/创建、仓库列表、下拉、总览与 AI 只读样例；四个库存过程（入库 / 发料 / 冲销 / 盘点）再按操作人角色和仓库做一次校验，绕过接口直接 `CALL` 也会被拒。**一个仓库只有一个负责库管员，一个库管员可以负责多个仓库**；**领料人可读所有启用仓的库存（只读）**；**停用仓全局只读**。

---

## 四、写侧硬约束（后端必须守住，前端不要绕）

1. **库存与流水没有直写接口**。所有 `part_stock`、`stock_log` 的变更只能经过四个存储过程：`sp_receive_purchase`（入库）、`sp_issue_requisition`（发料）、`sp_reverse_requisition`（冲销退回）、`sp_adjust_stock`（盘点）。应用账号对这两张表没有 `UPDATE`/`INSERT` 权限。
2. **主数据与单据**走表级 DML，范围限于 `06_grant.sql` 授权的表。
3. **删除一律"先查引用、再删"**；被引用的主数据只能停用，避免历史单据失去参照。
4. **金额与数量**：金额两位小数、数量最多三位小数；前端只负责展示格式，计算在后端。

---

## 五、明确不在本版契约内（避免按旧文档开发）

| 项 | 状态 | 说明 |
| --- | --- | --- |
| 列表分页 `page/size` | **不做** | 用固定上限 + `X-Total` + "已截断"提示代替 |
| 采购下单自动带出供应价 | **已实施** | ADR-026：默认取日期最新报价，可人工覆盖；无报价返回 `no_quote` 并提示，不硬禁止 |
| 按预警/工单需求自动汇总生成采购单 | **未实现** | 当前人工逐行建单；逐句矩阵 AC-2.4-2b |
| 退供应商（零散件） | **不做** | 已定案改为"整单拒收"（见下一条）；已收部分货后再退几件的场景明确不支持，列为报告局限 |
| 冲销（发料后退料） | **已实施** | ADR-023：`sp_reverse_requisition` + 「已驳回」「领用退回」枚举值 + `reverse_by/reverse_time` 两列；整单全额、只能一次 |
| 整单拒收（到货验收整批退回） | **已实施** | ADR-023：`purchase_order.status` 追加「已拒收」，前置条件"一行都没收过"，不写库存与流水，加 `reject_reason/rejected_by/rejected_at` 三列 |
| 多层 BOM 展开与缺件计算 | **已实施** | `/api/bom/expand` + BOM 面板「展开算缺件」；ADR-026 |
| 库存预警"长期未动" | **已实施** | `/api/stock/alerts?type=slow&days=N` + 「慢动预警」；ADR-026 |
| 消耗统计按类别 | **已实施** | `category_id` 过滤 + `cats` 类别汇总；ADR-026 |
| 呆滞金额占比/周转率 | **已实施** | 资金报表返回并在页面显示；ADR-026 |
| 一条命令建库 | **阶段 6** | `scripts/init_db.bat`、`start.bat` 属最终阶段任务 |

---

## 六、版本记录

| 版本 | 日期 | 改了什么 | 为什么 |
| --- | --- | --- | --- |
| v1.0 | 2026-12-05 | 阶段 3 初版：18 个页面路由、`page/size` 分页、供应价含 `is_latest` | 当时按"每个功能一个页面"设想 |
| v2.0 | 2026-12-10 | **按现有实现重写，v1 作废**：单页 + 面板；去掉分页；供应价改为"价格记录"；接口表按真实权限与返回形状重列 | 用户决定：以现有代码为准重写契约，作为后续开发依据 |
| v2.1 | 2026-12-14 | 补 BOM 展开、慢动预警、类别消耗、资金指标、领用缺件提示、采购默认带价与编码校验契约 | ADR-026 逐句验收补齐功能缺口 |
| v2.2 | 2026-12-14 | 独立供应价写权限、五角色流水矩阵、严格两级树、编码类别前缀、采购/领用终态加固 | 权限与 P0/P1 逻辑审计；见 ADR-027 |
| v2.3 | 2026-12-14 晚 | 净消耗按流水时间、最低报价措辞、缺件申请提示且禁止、BOM 直接/递归数量分列 | 用户最终定案，见 ADR-028 |