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
