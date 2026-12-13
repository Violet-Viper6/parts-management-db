# 数据模型设计（data-model.md）— 零件管理系统数据库

> 阶段 2 产物 ｜ 对应报告 **3.3 概念结构、3.4 逻辑结构与规范化、3.5 物理设计、4.1–4.2 建表**
> 本文严格按数据库设计的三个步骤展开：**概念设计（E-R）→ 逻辑设计（关系模式 + 规范化）→ 物理设计（类型/索引）**。
> 全程守住三类完整性：**实体完整性（主键）、参照完整性（外键）、用户定义完整性（UNIQUE / CHECK / NOT NULL / 默认值）**。

---

## 1. 设计原则（先说清楚按什么规矩设计）

1. **先概念后表**：先画实体和联系（E-R），再转成表，不跳过这一步直接建表。
2. **规范化到 3NF**：业务表不允许出现「同一个事实存两遍」。必要的冗余只用于**快照/审计**（如单价、结存数），并在第 5 节说明理由。
3. **代理键 + 业务唯一键**：每张表用自增 `id` 作主键（简单、稳定）；业务上的唯一编号（零件编码、单号、用户名）另设 `UNIQUE`。
4. **参照完整性用外键强制**：该连的表用外键连上，并规定「删/改父表时子表怎么办」（`ON DELETE / ON UPDATE`）。
5. **命名统一**：表名小写下划线；主键统一 `id`；外键统一 `xxx_id`；金额 `DECIMAL`；时间 `DATETIME`；状态用 `ENUM`（直观、写报告好讲）。
6. **字符集/引擎**：`utf8mb4`（中文/符号都不乱码）、`InnoDB`（支持事务和外键）。

## 2. 实体清单（共 16 个实体 → 16 张表）

| # | 实体（中文） | 表名 | 类型 | 说明 |
| --- | --- | --- | --- | --- |
| 1 | 角色 | `sys_role` | 系统 | 五类角色的定义 |
| 2 | 仓库 | `warehouse` | 主数据 | 多仓档案 |
| 3 | 用户 | `sys_user` | 系统 | 账号、密码哈希、所属角色/仓库 |
| 4 | 零件类别 | `parts_category` | 主数据 | 两级类别树（自关联） |
| 5 | 零件 | `part` | 主数据 | 零件主数据，编码唯一 |
| 6 | 零件库存 | `part_stock` | 业务 | 「仓库×零件」的当前数量（联系实体） |
| 7 | 供应商 | `supplier` | 主数据 | 供应商档案、信用评级 |
| 8 | 供应关系 | `supply` | 业务 | 「供应商×零件」的报价记录，按「价格记录日期」保存多条（联系实体） |
| 9 | 采购单 | `purchase_order` | 单据 | 表头 |
| 10 | 采购明细 | `purchase_item` | 明细 | 单据行 |
| 11 | 物料清单 | `bom` | 业务 | 零件之间的装配用量（自关联，联系实体） |
| 12 | 领用单 | `requisition` | 单据 | 表头，带状态机 |
| 13 | 领用明细 | `req_item` | 明细 | 单据行 |
| 14 | 库存流水 | `stock_log` | 流水 | 每次库存变动的记录，只增不改 |
| 15 | AI 调用日志 | `ai_request_log` | AI | 每次问模型的记录（成本/追溯） |
| 16 | AI 建议 | `ai_suggestion` | AI | 模型给出的建议，等人审核 |

## 3. 实体间的联系（关系与基数）

> 基数是「一个对几个」：1:1 一对一，1:n 一对多，m:n 多对多。

| 联系 | 参与实体 | 基数 | 落地方式 |
| --- | --- | --- | --- |
| 拥有 | 角色 — 用户 | 1:n | `sys_user.role_id` |
| 归属 | 仓库 — 用户（库管员） | 1:n | `warehouse.keeper_id`（一个仓一个负责人；一个库管员可负责多个仓） |
| 默认仓 | 仓库 — 用户 | 1:n | `sys_user.warehouse_id`（可空；给领料人做默认发料仓，不用于库管员范围） |
| 分类 | 零件类别 — 零件类别（上级） | 1:n 自关联 | `parts_category.parent_id` |
| 包含 | 零件类别 — 零件 | 1:n | `part.category_id` |
| 存放 | 仓库 — 零件（库存） | **m:n** | 用 `part_stock`（仓库×零件，带数量） |
| 供应 | 供应商 — 零件（供应价） | **m:n** | 用 `supply`（供应商×零件×生效日期，带价格/周期） |
| 接单 | 供应商 — 采购单 | 1:n | `purchase_order.supplier_id` |
| 包含 | 采购单 — 采购明细 | 1:n | `purchase_item.order_id` |
| 被采购 | 零件 — 采购明细 | 1:n | `purchase_item.part_id` |
| 装配 | 零件 — 零件（BOM：父件/子件） | **m:n** 自关联 | 用 `bom`（父件×子件，带用量） |
| 发料 | 仓库 — 领用单 | 1:n | `requisition.warehouse_id` |
| 申请 | 用户 — 领用单 | 1:n | `requisition.requester_id` |
| 审核 | 用户 — 领用单 | 1:n | `requisition.reviewer_id` |
| 包含 | 领用单 — 领用明细 | 1:n | `req_item.requisition_id` |
| 被领用 | 零件 — 领用明细 | 1:n | `req_item.part_id` |
| 变动 | 零件 — 库存流水 | 1:n | `stock_log.part_id` |
| 发生 | 仓库 — 库存流水 | 1:n | `stock_log.warehouse_id` |
| 操作 | 用户 — 库存流水 | 1:n | `stock_log.operator_id` |
| 调用 | 用户 — AI 调用日志 | 1:n | `ai_request_log.user_id` |
| 产生 | AI 调用日志 — AI 建议 | 1:n | `ai_suggestion.request_id` |
| 审核 | 用户 — AI 建议 | 1:n | `ai_suggestion.reviewer_id` |

> **两个 m:n 联系**（仓库×零件、供应商×零件、零件×零件）在关系模型里都单独成表，这就是 `part_stock`、`supply`、`bom` 的由来，不是「多余的表」。

## 4. 逻辑结构：关系模式（转成表）

> 记号：`PK` 主键、`FK` 外键、`UK` 唯一键。字段类型见第 8 节或 `01_schema.sql`。

**sys_role** 角色
`PK id` ｜ `UK role_code` ｜ role_name ｜ description ｜ created_at

**warehouse** 仓库
`PK id` ｜ `UK wh_code` ｜ wh_name ｜ address ｜ status ｜ `FK keeper_id→sys_user(可空)` ｜ remark ｜ created_at

**sys_user** 用户
`PK id` ｜ `UK username` ｜ password_hash ｜ real_name ｜ `FK role_id→sys_role` ｜ `FK warehouse_id→warehouse(可空)` ｜ phone ｜ status ｜ created_at ｜ updated_at

**parts_category** 零件类别
`PK id` ｜ `FK parent_id→parts_category(可空,自关联)` ｜ `UK cat_code` ｜ cat_name ｜ level ｜ sort_no ｜ remark

**part** 零件
`PK id` ｜ `UK part_code` ｜ part_name ｜ `FK category_id→parts_category` ｜ spec ｜ unit ｜ safety_stock ｜ unit_price ｜ status ｜ remark ｜ created_at ｜ updated_at

**part_stock** 零件库存
`PK id` ｜ `FK warehouse_id→warehouse` ｜ `FK part_id→part` ｜ quantity ｜ `UK(warehouse_id, part_id)` ｜ updated_at

**supplier** 供应商
`PK id` ｜ `UK supplier_code` ｜ supplier_name ｜ contact_person ｜ phone ｜ email ｜ credit_level ｜ address ｜ status ｜ remark ｜ created_at

**supply** 供应关系（价格记录）
`PK(supplier_id, part_id, effective_date)` ｜ `FK supplier_id→supplier` ｜ `FK part_id→part` ｜ supply_price ｜ lead_time_days ｜ min_order_qty ｜ remark ｜ created_at

> `effective_date` 语义：**这条价格是哪天记录的**（页面列名「价格记录日期」）。同一供应商×零件可以有多个不同日期的记录；价格记录页不标“最新/当前生效”，由人判断。**采购下单时例外**：把日期最新的一条作为可修改的默认报价，无报价则提示，人工可补价（ADR-026）。

**purchase_order** 采购单
`PK id` ｜ `UK order_no` ｜ `FK supplier_id→supplier` ｜ status ｜ order_date ｜ expected_date ｜ total_amount ｜ `FK created_by→sys_user` ｜ reject_reason ｜ `FK rejected_by→sys_user(可空)` ｜ rejected_at ｜ remark ｜ created_at ｜ updated_at

**purchase_item** 采购明细
`PK id` ｜ `FK order_id→purchase_order` ｜ `FK part_id→part` ｜ quantity ｜ unit_price ｜ amount(生成列=数量×单价) ｜ received_qty ｜ `UK(order_id, part_id)` ｜ remark

**bom** 物料清单
`PK id` ｜ `FK parent_part_id→part` ｜ `FK component_part_id→part` ｜ qty ｜ `UK(parent_part_id, component_part_id)` ｜ `CHECK parent<>component` ｜ remark

**requisition** 领用单
`PK id` ｜ `UK req_no` ｜ `FK warehouse_id→warehouse` ｜ `FK requester_id→sys_user` ｜ work_order_no ｜ equipment_no ｜ status ｜ apply_time ｜ `FK reviewer_id→sys_user(可空)` ｜ review_time ｜ `FK reverse_by→sys_user(可空)` ｜ reverse_time ｜ total_amount ｜ remark

**req_item** 领用明细
`PK id` ｜ `FK requisition_id→requisition` ｜ `FK part_id→part` ｜ quantity ｜ unit_price ｜ amount(生成列) ｜ `UK(requisition_id, part_id)` ｜ remark

**stock_log** 库存流水
`PK id` ｜ `FK part_id→part` ｜ `FK warehouse_id→warehouse` ｜ change_type ｜ change_qty ｜ before_qty ｜ after_qty ｜ biz_type ｜ biz_id ｜ `FK operator_id→sys_user(可空)` ｜ log_time ｜ remark

**ai_request_log** AI 调用日志
`PK id` ｜ scene_code ｜ `FK user_id→sys_user(可空)` ｜ question ｜ prompt_version ｜ model_name ｜ response ｜ elapsed_ms ｜ token_in ｜ token_out ｜ status ｜ created_at

**ai_suggestion** AI 建议
`PK id` ｜ scene_code ｜ target_type ｜ target_id ｜ suggest_type ｜ content(JSON) ｜ confidence ｜ review_status ｜ `FK reviewer_id→sys_user(可空)` ｜ review_time ｜ `FK request_id→ai_request_log(可空)` ｜ created_at

## 5. 规范化分析（为什么这样拆不会重复存数据）

- **1NF（字段不可再分）**：所有字段都是最小单位。比如「一张领用单领了哪些零件」，不能塞进一个字段，而是拆成多行 `req_item`——避免「一行里塞一个列表」。
- **2NF（非主属性完全依赖主键）**：每张表都用单列自增 `id` 做主键，其他字段都依赖这一个主键，不存在「只依赖主键一部分」的情况。明细类的唯一键 `(order_id, part_id)` 是业务约束，不是主键。
- **3NF（消除传递依赖）**：典型手法——
  - 零件的**类别名**不存进 `part` 表，只存 `category_id`，类别名去 `parts_category` 查（否则改类别名要改所有零件）。
  - 明细的**金额**不手填，用生成列 `amount = quantity × unit_price`，避免「数量和单价对不上金额」。
  - 供应商信息不重复写进每张采购单，只存 `supplier_id`。
- **有意保留的冗余（不是设计错误，是业务需要）**：
  1. `purchase_item.unit_price` / `req_item.unit_price`：**下单/领用当时的单价快照**。以后供应价变了，旧单据的金额不能跟着变，所以必须留快照。
  2. `stock_log.before_qty / after_qty`：**变动前后的结存快照**，方便对账、审计，不必反推。
  3. `purchase_order.total_amount` / `requisition.total_amount`：表头汇总，属于**可重算的派生值**，保留是为了查询快；一致性靠应用层/触发器维护（阶段 3 说明）。
- **结论**：16 张业务表均达到 **3NF**；上述冗余是有意为之的快照/汇总，且在文档里写明了理由。

## 6. 主键与外键策略

- **主键**：全部用 `AUTO_INCREMENT` 整数代理键（`INT/BIGINT UNSIGNED`），与业务无关，改业务编码不影响关联。
- **业务唯一键**：`part.part_code`、`purchase_order.order_no`、`requisition.req_no`、`sys_user.username`、`sys_role.role_code`、`warehouse.wh_code`、`parts_category.cat_code`、`supplier.supplier_code` 各加 `UNIQUE`。
- **外键动作**（删父表时子表怎么办）：

| 外键位置 | 指向 | ON DELETE | 理由 |
| --- | --- | --- | --- |
| `sys_user.role_id` | sys_role | RESTRICT | 有用户的角色不许删 |
| `sys_user.warehouse_id` | warehouse | SET NULL | 默认仓没了，建单时自己选仓 |
| `warehouse.keeper_id` | sys_user | SET NULL | 库管员账号删了，仓库变「暂未指定负责人」 |
| `part.category_id` | parts_category | RESTRICT | 有零件的类别不许删 |
| `parts_category.parent_id` | 自表 | RESTRICT | 有子类的父类不许删 |
| `part_stock.*` | warehouse/part | RESTRICT | 有库存不许删主数据 |
| `supply.*` | supplier/part | RESTRICT | 有供应关系不许删 |
| `purchase_item.order_id` | purchase_order | **CASCADE** | 删表头连带删明细 |
| `req_item.requisition_id` | requisition | **CASCADE** | 删表头连带删明细 |
| `stock_log.*` | part/warehouse | RESTRICT | 有流水不许删，保审计 |
| `purchase_order.rejected_by` | sys_user | SET NULL | 拒收人账号删了，拒收记录仍保留 |
| `requisition.reverse_by` | sys_user | RESTRICT | 有冲销记录的操作人不得删 |
| `ai_suggestion.request_id` | ai_request_log | SET NULL | 日志删了建议还在 |

> 注：`bom` 的父/子件外键、`parts_category.parent_id`、`requisition.reviewer_id` 都用 `ON UPDATE/DELETE RESTRICT`（不是 CASCADE）。因为 MySQL 不允许「带级联动作的外键列同时出现在 CHECK 里」（会报错 3823）。代理主键/审核人本就不该被随意改删，RESTRICT 无副作用。这是实跑验证后修正的，见 `schema-validation.md` 第 4、4.1 节。

## 7. 业务规则 → 约束映射（spec 第 6 节 6 条落成什么）

| 业务规则 | 数据库层怎么保证 | 阶段 |
| --- | --- | --- |
| ① 零件编码全局唯一 | `part.part_code UNIQUE` | 阶段 2（本脚本） |
| ② 库存不能为负 | `part_stock.quantity CHECK(quantity>=0)` + 发料事务 `SELECT ... FOR UPDATE` | CHECK 本阶段；事务阶段 3 |
| ③ 先审核后发料、已发料不可改 | `requisition.status ENUM` + 存储过程校验状态 | 阶段 3 |
| ④ 每次库存变动必写流水、流水只增不改 | 存储过程统一写 `stock_log`；触发器/权限禁止改流水 | 阶段 3 |
| ⑤ 同供应商同零件同一天只记一条价（可留多条不同日期的报价） | 主键 `(supplier_id, part_id, effective_date)` | 阶段 2（本脚本） |
| ⑥ BOM 组件不能是零件自身 | `CHECK(parent_part_id <> component_part_id)` + 应用层防多级成环 | CHECK 本阶段；防环阶段 4 |

> 审计后补强的同表校验（见 `constraint-audit.md`）：`parts_category.chk_cat_level`（层级与父级一致）、`stock_log.chk_log_balance`（后结存=前结存+变动，账实相符）、`requisition.chk_req_reviewer`（非待审核必须有审核人）、`requisition.chk_req_review_time`（审核时间≥申请时间）。

## 8. 物理设计（字段类型怎么选）

| 类别 | 选型 | 理由 |
| --- | --- | --- |
| 主键 | `INT UNSIGNED` / `BIGINT UNSIGNED` 自增 | 小表 INT、流水/明细这种会长大的用 BIGINT |
| 编码/编号 | `VARCHAR(20~32)` | 定长含义但长度可变，够用 |
| 名称 | `VARCHAR(50~100)` | 中文名一般不超过 100 |
| 数量 | `DECIMAL(14,2)` | 有的按「个」，有的按「千克」，留 2 位小数 |
| 金额/单价 | `DECIMAL(14,2)` / `DECIMAL(12,2)` | **不用 float**，避免小数误差 |
| 时间 | `DATETIME`（默认 `CURRENT_TIMESTAMP`） | 精确到秒，够业务用 |
| 状态 | `ENUM(...)` | 取值固定、可读性好，还能防乱填 |
| 文本/JSON | `TEXT` / `JSON` | AI 的提问/返回、建议内容用 |

- 引擎：全部 `InnoDB`；字符集：`utf8mb4` / `utf8mb4_general_ci`。
- 每张表、每个字段都写 `COMMENT`，方便后面自动生成数据字典（报告附录 A）。

## 9. 索引规划（设计层，脚本在阶段 3 的 `02_index.sql` 建）

> 原则：给「经常用来查/连/排序」的字段建索引；给统计查询考虑联合索引/覆盖索引，避免全表扫。

| 表 | 索引字段 | 服务的查询 |
| --- | --- | --- |
| `part` | `part_code`(UK)、`category_id` | 按编码查、按类别统计 |
| `part_stock` | `(warehouse_id, part_id)`(UK)、`part_id` | 查某仓某零件、查某零件各仓分布 |
| `supply` | `(supplier_id, part_id, effective_date)`(PK)、`part_id` | 比价、查某零件各家的报价记录 |
| `purchase_order` | `order_no`(UK)、`(supplier_id, order_date)` | 按供应商/时间查单 |
| `purchase_item` | `(order_id, part_id)`(UK)、`part_id` | 单据展开、按零件统计采购 |
| `requisition` | `req_no`(UK)、`(status, warehouse_id)`、`requester_id` | 待审核列表、按仓/人查 |
| `req_item` | `(requisition_id, part_id)`(UK)、`part_id` | 单据展开、消耗统计 |
| `stock_log` | `(part_id, log_time)`、`(warehouse_id, log_time)`、`(change_type, log_time)` | 流水按零件/仓/类型+时间查（呆滞分析核心） |
| `bom` | `(parent_part_id, component_part_id)`(UK)、`component_part_id` | 展开 BOM、查某零件被哪些成品使用 |

> 说明：外键列 MySQL 会自动建索引；上表列的是**业务查询需要、需要显式 CREATE INDEX** 的部分。具体的 `EXPLAIN` 前后对比放报告 7.4。

## 10. 表清单核对表（16 张，做完脚本逐条对）

| # | 表名 | 主键 | 外键数 | 关键约束 |
| --- | --- | --- | --- | --- |
| 1 | sys_role | id | 0 | role_code UK |
| 2 | warehouse | id | 0 | wh_code UK |
| 3 | sys_user | id | 2 | username UK；role_id、warehouse_id |
| 4 | parts_category | id | 1 | cat_code UK；parent_id 自关联 |
| 5 | part | id | 1 | part_code UK；safety_stock≥0 |
| 6 | part_stock | id | 2 | (warehouse_id,part_id) UK；quantity≥0 |
| 7 | supplier | id | 0 | supplier_code UK；credit_level 1~5 |
| 8 | supply | (supplier_id,part_id,effective_date) | 2 | supply_price≥0 |
| 9 | purchase_order | id | 2 | order_no UK；supplier_id、created_by |
| 10 | purchase_item | id | 2 | (order_id,part_id) UK；quantity>0 |
| 11 | bom | id | 2 | (parent,component) UK；parent<>component |
| 12 | requisition | id | 4 | req_no UK；warehouse/requester/reviewer |
| 13 | req_item | id | 2 | (requisition_id,part_id) UK；quantity>0 |
| 14 | stock_log | id | 3 | change_qty<>0；after_qty≥0 |
| 15 | ai_request_log | id | 1 | scene_code |
| 16 | ai_suggestion | id | 2 | confidence 0~1；review_status |

## 11. 设计取舍说明（含 2026-12-13 的多仓修正）

1. **类别树用自关联 `parent_id`**：比「写死两级字段」更标准，将来扩到三级也不用改表。
2. **库存 `part_stock` 按「仓库×零件」一条**，主键外另加 `UNIQUE(warehouse_id, part_id)`，保证不重复。
3. **供应价用"价格记录"而不是"价格版本"**：`supply` 用 `(supplier_id, part_id, effective_date)` 做主键，保证"同一供应商×零件×日期"不重复；同一组合可以有多个不同日期的记录，用来留报价历史。**系统不做"哪条是当前价"的判断**——那需要截止日期和区间校验，这一版没做，取哪条由人决定。早期文档写的"版本化、取最新生效那行"已按 2026-12-10 的决定作废（见 ADR-021）。
4. **单据状态用 `ENUM`**：`requisition.status ∈ {待审核, 已驳回, 已发料, 已冲销}`（四种：驳回归"不记账的作废"，冲销归"发料后整单退回"，见 ADR-023）；`purchase_order.status ∈ {草稿, 已下单, 部分到货, 已到货, 已取消, 已拒收}`（模板未规定，按"支持部分到货 + 整单拒收"细化）。直观、能防乱填。
5. **"仓库档案与库管员绑定，支持多仓"落在 `warehouse.keeper_id`**：一个仓库指定一个负责库管员，一个库管员可以负责多个仓库（`warehouse` 里多行指向同一 `sys_user`）。不新增关联表，保持 16 张表与报告 4.2 的编号不变；`sys_user.warehouse_id` 退化为"默认发料仓"，只给领料人用，不再承担库管员范围判断。见 ADR-025。

> **实施状态（2026-12-13 已实施）**：枚举与 `领用退回`、`sp_reverse_requisition`、触发器补 `已驳回`、`purchase_order.reject_reason/rejected_by/rejected_at`、`requisition.reverse_by/reverse_time` 均已在 `01_schema.sql`；`warehouse.keeper_id` 及外键也已加入。全量脚本重灌 `exit=0`，冒烟 89 项全过。

> 若你对以上任一点有不同意见，告诉我，改完再定稿。默认按本方案进入阶段 3。

## 12. 与报告 4.2 节的编号对应（写报告时按这个顺序）

> 建表脚本为了满足外键依赖，把系统表（`sys_role`/`sys_user`）先建；但**报告 4.2 节按模板固定顺序编号**，写报告时按下表来，别按脚本顺序。

| 报告小节 | 表名 | 中文 | 脚本建表次序 |
| --- | --- | --- | --- |
| 4.2.1 | warehouse | 仓库表 | 第 2 个 |
| 4.2.2 | parts_category | 零件类别表 | 第 4 个 |
| 4.2.3 | part | 零件表 | 第 5 个 |
| 4.2.4 | part_stock | 零件库存表 | 第 6 个 |
| 4.2.5 | supplier | 供应商表 | 第 7 个 |
| 4.2.6 | supply | 供应关系表 | 第 8 个 |
| 4.2.7 | purchase_order | 采购单表 | 第 9 个 |
| 4.2.8 | purchase_item | 采购明细表 | 第 10 个 |
| 4.2.9 | bom | 物料清单表 | 第 11 个 |
| 4.2.10 | requisition | 领用单表 | 第 12 个 |
| 4.2.11 | req_item | 领用明细表 | 第 13 个 |
| 4.2.12 | stock_log | 库存流水表 | 第 14 个 |
| 4.2.13 | sys_role | 角色表 | 第 1 个 |
| 4.2.14 | sys_user | 用户表 | 第 3 个 |
| 4.2.15 | ai_request_log | AI调用日志表 | 第 15 个 |
| 4.2.16 | ai_suggestion | AI建议表 | 第 16 个 |
