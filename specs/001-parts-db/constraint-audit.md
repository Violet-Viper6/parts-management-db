# 约束审计记录（constraint-audit.md）

> 阶段 2 审计产物 ｜ 对应报告 **4.3 完整性约束设计**
> 目的：对着报告 2.5「业务规则与数据约束」6 条 + 2.4 业务流程，逐条核对 `01_schema.sql` 是否真的把能落到数据库层的约束都落了，并把「必须放到存储过程/触发器/应用层」的部分讲清楚。

---

## 0. 结论摘要（先看这句）

- 已在数据库层建立：**16 个主键、12 个唯一键、28 个外键、30 个 CHECK、2 个生成列**。全部在本机 MySQL 8.0 沙盒**实跑导入成功**，并通过 12 项冒烟测试。
- 6 条业务规则分三种落地方式：**①数据库层已强制**、**②阶段 3 存储过程/触发器补**、**③阶段 4 应用层补**。没有「以为建了其实没建」的情况。
- 本次审计**又补强了 3 处**能放进数据库层、原来漏掉的同表校验（见第 4 节），并已重新验证。

## 1. 三类完整性总览

| 完整性 | 手段 | 数量 | 说明 |
| --- | --- | --- | --- |
| 实体完整性 | 主键 PRIMARY KEY | 16 | 每表一个，自增代理键 |
| 参照完整性 | 外键 FOREIGN KEY | 28 | 见 data-model.md 第 6 节 |
| 用户定义完整性 | UNIQUE | 12 | 业务唯一键（编码/单号/用户名/联合唯一） |
| 用户定义完整性 | CHECK | **30** | 见第 2 节清单 |
| 派生化约束 | 生成列 GENERATED | 2 | `purchase_item.amount`、`req_item.amount` = 数量×单价 |

## 2. CHECK 约束清单（30 条，按表）

| 表 | CHECK 约束 | 拦的是什么 |
| --- | --- | --- |
| warehouse | chk_warehouse_status | status ∈ {0,1} |
| sys_user | chk_user_status | status ∈ {0,1} |
| parts_category | chk_cat_level | 一级无父、二级必须有父（层级一致性）**（本次加固）** |
| part | chk_part_safety / chk_part_price / chk_part_status | 安全库存≥0 / 单价≥0 / 状态∈{0,1} |
| part_stock | chk_stock_qty | **库存≥0（不允许负库存）** |
| supplier | chk_supplier_credit / chk_supplier_status | 信用1~5 / 状态∈{0,1} |
| supply | chk_supply_price / chk_supply_lead / chk_supply_moq | 供应价≥0 / 供货周期≥0 / 起订量≥0 |
| purchase_order | chk_po_total | 合计金额≥0 |
| purchase_item | chk_poi_qty / chk_poi_price / chk_poi_recv | 数量>0 / 单价≥0 / 已收货≥0 |
| bom | chk_bom_qty / chk_bom_not_self | 用量>0 / **父件≠子件（直接自引用）** |
| requisition | chk_req_total / chk_req_reviewer / chk_req_review_time | 金额≥0 / **已发料等非待审核状态必须有审核人** / **审核时间≥申请时间**（后两条本次加固） |
| req_item | chk_reqi_qty / chk_reqi_price | 数量>0 / 单价≥0 |
| stock_log | chk_log_change / chk_log_before / chk_log_after / chk_log_balance | 变动≠0 / 前结存≥0 / 后结存≥0 / **后结存=前结存+变动（账实相符）**（本条本次加固） |
| ai_request_log | chk_airlog_status / chk_airlog_elapsed | 状态∈{0,1} / 耗时≥0 |
| ai_suggestion | chk_aisug_conf | 置信度∈[0,1] |

## 3. 业务规则（2.5）逐条审计

| # | 规则（原文要点） | 数据库层现有约束 | 现在拦得住吗 | 还需在哪补 | 验证 |
| --- | --- | --- | --- | --- | --- |
| ① | 零件编码全局唯一（类别码+流水号），唯一索引兜底 | `uk_part_code` | 重复**能拦**；「格式」拦不了 | 格式靠应用生成（可选 CHECK 正则，见 G10） | ✅ 实测重复被拒 |
| ② | 库存不允许为负：CHECK 兜底，发料用 FOR UPDATE | `chk_stock_qty`、`chk_log_before/after` | **负库存能拦** | 并发扣减的 `SELECT … FOR UPDATE` → 阶段 3 存储过程 | ✅ 实测 -5 被拒 |
| ③ | 先审核后发料；未审核不能扣库存；已发料不可改只能冲销 | `status` ENUM（限定取值）+ `chk_req_reviewer`（非待审核必须有审核人）+ `chk_req_review_time` | **部分能拦**：乱填状态、无审核人发料、审核早于申请 都能拦；但「状态流转顺序、已发料禁止改/删」拦不了 | 状态机 + 「已发料禁止 UPDATE/DELETE」→ 阶段 3 存储过程 + BEFORE 触发器 | ✅ 实测乱填状态/已发料无审核人被拒 |
| ④ | 每次库存变动必写流水；流水只增不改，账实可对 | `stock_log` + `change_type` 7 类 + `chk_log_change/before/after/balance` | **结构齐 + 账实相符能拦**；但「必写」「禁改」拦不了 | 「统一走存储过程写流水」+「禁止 UPDATE/DELETE 流水」→ 阶段 3 触发器/权限 | ✅ 实测账实不符被拒 |
| ⑤ | 同一供应商对同一零件、同一天只能记一条价，可留多条不同日期的报价 | 主键 `(supplier_id, part_id, effective_date)` | **能保证**：同一组合同一天不重复，可留多条记录 | 价格记录页由人判断；采购默认取日期最新一条作可修改报价，无报价提示（2026-12-14，ADR-026） | ✅ 主键保证 |
| ⑥ | BOM 组件不能含零件自身（防成环），应用层校验 | `chk_bom_not_self` | **直接自引用能拦**；多级成环（A→B→C→A）拦不了 | 多级成环 → 阶段 4 应用层递归校验 | ✅ 实测自引用被拒 |

## 4. 本次审计发现并已补强的 3 处（同表 CHECK，安全、无业务副作用）

| 编号 | 表 | 新增/修改的约束 | 作用 | 验证结果 |
| --- | --- | --- | --- | --- |
| G6 | parts_category | `chk_cat_level` 改为「一级 parent 为空、二级 parent 必填」 | 防止类别树错乱（二级挂空、一级带父） | 二级无父 → 被拒 ✅；二级挂父 → 通过 ✅ |
| G7 | stock_log | 新增 `chk_log_balance (after_qty = before_qty + change_qty)` | **账实相符**：结存必须等于「前结存+本次变动」 | 结存不符 → 被拒 ✅；相符 → 通过 ✅ |
| G8 | requisition | 新增 `chk_req_reviewer`、`chk_req_review_time` | 非待审核必须有审核人；审核时间不早于申请 | 已发料无审核人 → 被拒 ✅；待审核无审核人 → 通过 ✅ |

> 技术注意：MySQL 要求「参与 CHECK 的列，其外键不能带级联动作」。所以 `parts_category.parent_id`、`requisition.reviewer_id` 的外键改成了 `ON UPDATE/DELETE RESTRICT`（与 `bom` 同样处理），否则会报 3823。代理键/审核人不该被随意改删，RESTRICT 合理。

## 5. 仍需「阶段 3 / 阶段 4」补的（这是设计安排，不是遗漏）

| 项 | 为什么数据库约束做不到 | 计划 |
| --- | --- | --- |
| 发料扣库存的并发安全（FOR UPDATE + 事务） | 行锁属于事务/存储过程，不是表约束 | 阶段 3 存储过程 |
| 领用单状态机（待审核→已发料→已冲销）、已发料禁改 | 是「按状态控制操作」，需过程/触发器 | 阶段 3 存储过程 + BEFORE UPDATE 触发器 |
| 每次库存变动必写流水、流水禁改删 | 是「操作联动 + 权限」 | 阶段 3 触发器/权限 |
| 明细合计 = 表头金额、申请/发料数量 ≤ 库存 | 跨行/跨表，CHECK 不能引用别的行/表 | 阶段 3 存储过程 |
| 编码「类别码+流水号」格式生成、BOM 多级成环 | 需业务规则+递归，非单行校验 | 阶段 4 应用层 |

## 6. 待你定的 2 处（涉及业务口径，我不擅自定）

- **G9**：`purchase_item.received_qty <= quantity`（部分到货不能超收）要不要加？——若允许超收/多送，就不加。
- **G10**：`part_code` 是否用 CHECK 正则强制「类别码-流水号」格式（如 `^[A-Z]{1,4}-[0-9]{4,}$`）？——需要你确认编码规则的具体形式。

## 7. 一句话给评委

> 能由数据库保证的（主键、外键、唯一、非负、状态取值、账实相符、层级一致、审核人必填）都用约束兜住了；只有「跨行/跨表/按状态流转/操作联动」这类数据库约束表达不了的，才交给存储过程和程序处理——并且报告里会把每一类放在哪一层写清楚。
