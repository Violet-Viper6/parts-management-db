# 前端接口契约（ui-plan.md）

> 阶段 3 产物 ｜ 前端只做「薄壳」，本文件把 **页面清单 + 接口契约** 定死，阶段 4 照此实现，避免返工。
> 前端形态：Jinja2 薄壳（少量 `{{}}`/`{% %}`）+ 原生 H5/CSS/JS，通过 `fetch()` 调下列接口。
> 通用约定：返回 `{ "code": 0, "msg": "ok", "data": ... }`；列表接口支持 `page`、`size`；登录后带会话。

## 一、页面清单与接口

| # | 页面 | 页面路由 | 接口 | 方法 | 入参（关键） | 出参（关键） | 依赖表/视图 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 登录 | `/login` | `/api/login` | POST | username, password | user{id,name,role} | sys_user, sys_role |
| 2 | 首页/仪表盘 | `/` | `/api/dashboard/summary` | GET | — | 库存总值、低于安全库存数、待审核领用数 | v_stock_value, v_part_stock, requisition |
| 3 | 仓库管理 | `/warehouses` | `/api/warehouses` | GET/POST/PUT/DELETE | wh_code, wh_name, address | 列表 | warehouse |
| 4 | 类别管理 | `/categories` | `/api/categories` | GET/POST/PUT/DELETE | cat_code, cat_name, level, parent_id | 列表 | parts_category |
| 5 | 零件管理 | `/parts` | `/api/parts` | GET/POST/PUT/DELETE | part_code, part_name, category_id, unit, safety_stock, unit_price | 列表(可按类别筛选) | part |
| 6 | 供应商管理 | `/suppliers` | `/api/suppliers` | GET/POST/PUT/DELETE | supplier_code, supplier_name, credit_level | 列表 | supplier |
| 7 | 供应关系/比价 | `/supplies` | `/api/supplies`；`/api/supplies/compare?part_id=` | GET/POST | supplier_id, part_id, effective_date, supply_price, lead_time_days | 列表/比价结果 | supply, v_supply_latest |
| 8 | 采购下单 | `/purchases` | `/api/purchases` | GET/POST | supplier_id, items[{part_id,quantity,unit_price}] | 采购单+明细 | purchase_order, purchase_item |
| 9 | 到货入库 | `/purchases/{id}/receive` | `/api/purchases/{id}/receive` | POST | part_id, warehouse_id, qty | ok | 调用 `sp_receive_purchase` |
| 10 | 领用申请 | `/requisitions` | `/api/requisitions` | GET/POST | warehouse_id, work_order_no, equipment_no, items[{part_id,quantity}] | 领用单+明细 | requisition, req_item |
| 11 | 审核发料 | `/requisitions/{id}/approve` | `/api/requisitions/{id}/approve` | POST | reviewer_id | ok | 调用 `sp_issue_requisition` |
| 12 | 库存查询 | `/stock` | `/api/stock` | GET | warehouse_id, part_id, keyword | 库存列表(多仓分布) | v_part_stock |
| 13 | 库存盘点 | `/stock/check` | `/api/stock/check` | POST | warehouse_id, part_id, new_qty, operator_id | ok | 调用 `sp_adjust_stock` |
| 14 | 库存预警 | `/stock/alerts` | `/api/stock/alerts` | GET | — | 低于安全库存列表 | v_part_stock(below_safety=1) |
| 15 | 消耗报表 | `/reports/consumption` | `/api/reports/consumption` | GET | ym, category_id | 月×零件消耗量/金额 | v_consumption_monthly |
| 16 | 资金报表 | `/reports/stock-value` | `/api/reports/stock-value` | GET | — | 按类别库存金额 | v_stock_value |
| 17 | （选做）AI 查询 | `/ai` | `/api/ai/query` | POST | question | sql, rows, explain | ai_request_log, v_ai_stock_overview |
| 18 | （选做）AI 建议 | `/ai/suggestions` | `/api/ai/suggestions`；`/{id}/review` | GET/POST | suggest_type, content, review_status | 建议列表/审核 | ai_suggestion |

## 二、页面与报告 5.6 的对应

- 报告 **5.6 系统界面设计** 只放**截图**（登录、库存查询、领用发料、报表各一张即可），不展开前端技术说明。
- 每个页面只做「能演示流程」所需的最少元素：列表 + 表单 + 操作按钮。

## 三、与数据库对象的对应（前端不直接写 SQL）

- 读：一律查**视图**（v_part_stock / v_stock_value / v_consumption_monthly / v_supply_latest / v_ai_stock_overview）。
- 写库存/流水：一律调**存储过程**（sp_receive_purchase / sp_issue_requisition / sp_adjust_stock），前端不直接改 `part_stock`、`stock_log`。
- 主数据/单据：走各自的增删改接口（应用账号有权限）。

## 四、权限对应

- 普通页面用 `app_user`（无 part_stock/stock_log 直改权，只能 EXECUTE 存储过程）。
- AI 查询页用 `ai_readonly`（只能查 `v_ai_stock_overview`）。

## 五、v1.1 补充：阶段 4 落地时新增的接口

> 一~四节未写、但页面实际需要的功能，按「不超出模板范围」补齐。新增接口一律沿用
> `{code,msg,data}` 返回体与 401/403 语义。

| 接口 | 方法 | 作用 | 写权限 |
| --- | --- | --- | --- |
| `/api/options` | GET | 表单下拉：启用零件 / 仓库 / 供应商 / 类别（登录即可，供领料人建单） | 登录 |
| `/api/warehouses/<id>` | PUT / DELETE | 仓库改、删（被引用时拒绝删除，建议改「停用」） | master.write |
| `/api/categories/<id>` | PUT / DELETE | 类别改、删（有子类或零件时拒绝） | master.write |
| `/api/parts/<id>` | PUT / DELETE | 零件改、删（有库存/单据引用时拒绝删除） | master.write |
| `/api/suppliers/<id>` | PUT / DELETE | 供应商改、删（有供应价/采购单时拒绝） | master.write |
| `/api/supplies` | GET / POST | 供应价列表（含 `is_latest`）/ 新增一个价格版本 | master.write |
| `/api/supplies/<sid>/<pid>/<eff>` | DELETE | 删除某个价格版本 | master.write |
| `/api/bom` | GET / POST | BOM 列表 / 新增（**应用层做循环检测**，成环即拒） | master.write |
| `/api/bom/<id>` | DELETE | 删除 BOM 行 | master.write |
| `/api/purchases` | POST | 创建采购单（主表+明细一个事务，单号 `PO+YYYYMMDD+3位`） | purchase.create |
| `/api/purchases/<id>/cancel` | POST | 取消采购单（仅「草稿/已下单」且未到货） | purchase.create |
| `/api/requisitions` | POST | 创建领用单（单价取零件参考价快照，状态「待审核」） | requisition.create |
| `/api/requisitions/<id>/reject` | POST | 驳回（状态置「已冲销」，不动库存） | requisition.approve |
| `/api/ai/overview` | GET | **AI 助手（选做）预留**：只读视图样例 + 调用日志 + 建议列表；`AI_ENABLED=1` 才算"已启用" | 登录 |

**约束说明**

- 导航入口由 6 个业务模块 + 「AI 助手」（选做预留）+ 「退出登录」（动作，无面板）组成；后两者**不参与**角色模块权限判定。
- 库存与流水的写入仍只经 `sp_receive_purchase` / `sp_issue_requisition` / `sp_adjust_stock`，本批没有新增任何直写 `part_stock`、`stock_log` 的接口。
- 主数据与单据的写入走表级 DML（`app_user` 已被 GRANT 的 14 张表），不越过 `06_grant.sql` 的授权范围。
- 删除一律「先查引用、再删」；被引用的主数据只能停用，避免破坏历史单据。

