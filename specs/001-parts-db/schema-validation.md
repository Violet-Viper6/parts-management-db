# 建库脚本验证记录（schema-validation.md）

> 阶段 2 产物 ｜ 证明 `01_schema.sql` **能真实建库、约束真的生效**。
> 这份记录可直接用于报告 **7.3 功能测试（数据库运行截图）** 和 **7.5 调试中遇到的问题及解决**。

## 1. 验证环境与方法

- **MySQL 版本**：本机 MySQL Server 8.0（`F:\MySQL\MySQL Server 8.0`）。
- **验证方式**：用 **MySQL Shell 8.0 的沙盒功能**（`dba deploy-sandbox-instance`）在 **3311** 端口起了一个**隔离实例**（独立数据目录），把脚本导进去跑。
  - 为什么这样做：**完全不碰本机正在运行的 MySQL80（3306）和它的数据**，验证完 `kill + delete` 销毁，无残留。
- **导入命令**（等价）：`mysql -h 127.0.0.1 -P 3311 -u root -p --default-character-set=utf8mb4 < db/schema/01_schema.sql`

## 2. 建库导入结果

| 检查项 | 期望 | 实际 | 结论 |
| --- | --- | --- | --- |
| 脚本执行退出码 | 0（无错误） | **0** | ✅ |
| 表数量 | 16 | **16** | ✅ |
| 外键数量（referential_constraints） | 27 | **27** | ✅ |
| CHECK 约束数量 | 30 | **30** | ✅（审计补强后） |
| 文件编码 | UTF-8 无 BOM | 无 BOM | ✅ |
| 括号平衡 / 语句完整 | 平衡 | `(`−`)` = 0 | ✅ |

## 3. 约束冒烟测试（证明规矩拦得住）

| 用例 | 操作 | 预期 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 前置数据 | 插角色/仓库/类别/零件 | 成功 | 退出码 0 | ✅ |
| **库存为负** | `part_stock.quantity = -5` | 被拒 | `ERROR 3819: Check constraint 'chk_stock_qty' is violated` | ✅ |
| **零件编码重复** | 再插同 `part_code` | 被拒 | `ERROR 1062: Duplicate entry for key 'part.uk_part_code'` | ✅ |
| **BOM 自引用** | 父件=子件 | 被拒 | `ERROR 3819: Check constraint 'chk_bom_not_self' is violated` | ✅ |
| 正常入库 | `quantity = 100` | 成功 | 退出码 0 | ✅ |
| **结存为负** | `stock_log.before_qty = -5` | 被拒 | `ERROR 3819: Check constraint 'chk_log_before' is violated` | ✅ |
| **单据状态乱填** | `status = '乱写状态'` | 被拒 | `ERROR 1265: Data truncated for column 'status'`（ENUM 拒绝） | ✅ |

> 说明：以上测试数据只在**沙盒实例**里，验证后随实例一起销毁；不影响你的正式库。

## 4. 调试中遇到的问题及解决（→ 报告 7.5）

**问题**：建 `bom` 表时报错
`ERROR 3823 (HY000): Column 'parent_part_id' cannot be used in a check constraint 'chk_bom_not_self': needed in a foreign key constraint 'fk_bom_parent' referential action.`

**原因**：MySQL 规定——**如果一个列参与了带「级联动作」的外键（`ON UPDATE CASCADE` / `ON DELETE CASCADE` 等），这个列就不能再出现在 CHECK 约束里**。`bom` 的父/子件外键原来写了 `ON UPDATE CASCADE`，而 `chk_bom_not_self` 又要用这两列，冲突。

**解决**：把 `bom` 的两个外键改成 `ON UPDATE RESTRICT`（不级联改）。因为主键是自增代理键，本来就**不会被修改**，用 RESTRICT 没有任何副作用，CHECK 也能正常工作。

**验证**：改后重新导入，`bom` 建表成功；`chk_bom_not_self` 确实拦住了自引用。

## 4.1 第二轮：约束审计补强后的复验（2026-12-03）

审计后新增/修改了 3 条 CHECK（见 `constraint-audit.md` 第 4 节）：`chk_cat_level`（类别层级一致）、`chk_log_balance`（账实相符）、`chk_req_reviewer` / `chk_req_review_time`（审核人必填、审核时序）。在独立沙盒重新导入并测试：

| 检查项 | 期望 | 实际 |
| --- | --- | --- |
| 导入退出码 | 0 | 0 ✅ |
| 表 / 外键 / CHECK | 16 / 27 / 30 | 16 / 27 / 30 ✅ |
| 二级类无父 | 拒绝 | `chk_cat_level` 被拒 ✅ |
| 二级类挂父 | 成功 | 成功 ✅ |
| 流水后结存 ≠ 前+变动 | 拒绝 | `chk_log_balance` 被拒 ✅ |
| 流水账实相符 | 成功 | 成功 ✅ |
| 已发料无审核人 | 拒绝 | `chk_req_reviewer` 被拒 ✅ |
| 待审核无审核人 | 成功 | 成功 ✅ |

结论：补强后约束仍只拦非法数据、正常数据照常写入，未出现限制过严。

## 5. 结论

- `01_schema.sql` 在 MySQL 8.0 上**可重复执行、一次建出 16 张表**，27 个外键、**30 个 CHECK** 全部建立。
- 关键业务规则（库存非负、编码唯一、BOM 不自引用、状态取值、结存非负）在**数据库层就能拦住**，不依赖界面。
- 结论：阶段 2 的物理建表部分**通过验证**。
