-- =====================================================================
-- 零件管理系统数据库  视图脚本  03_view.sql
-- 适用： MySQL 8.0+ / InnoDB / utf8mb4
-- 说明： 统计类查询用视图封装，避免应用重复写复杂 SQL；并为 AI 提供只读视图。
--        对应报告 4.5 视图设计 与 5.4 统计分析与报表。
-- 执行： 在 01_schema.sql 之后执行。
-- =====================================================================

SET NAMES utf8mb4;
USE parts_db;

-- 1) 库存全景（仓×零件，含是否低于安全库存）——库存查询/预警用
CREATE OR REPLACE VIEW v_part_stock AS
SELECT
    ps.id,
    ps.warehouse_id,
    w.wh_code,
    w.wh_name,
    ps.part_id,
    p.part_code,
    p.part_name,
    c.cat_name,
    p.unit,
    ps.quantity,
    p.safety_stock,
    CASE WHEN ps.quantity < p.safety_stock THEN 1 ELSE 0 END AS below_safety,
    ps.updated_at
FROM part_stock ps
JOIN warehouse      w ON w.id = ps.warehouse_id
JOIN part           p ON p.id = ps.part_id
JOIN parts_category c ON c.id = p.category_id;

-- 2) 每个「供应商-零件」的最新供应价（版本表取最新生效日期）——比价/采购带价用
CREATE OR REPLACE VIEW v_supply_latest AS
SELECT supplier_id, part_id, effective_date, supply_price, lead_time_days, min_order_qty
FROM (
    SELECT s.*,
           ROW_NUMBER() OVER (PARTITION BY supplier_id, part_id ORDER BY effective_date DESC) AS rn
    FROM supply s
) t
WHERE t.rn = 1;

-- 3) 呆滞候选（某仓某零件最后动碰时间、无动碰天数、占用金额）——呆滞分析用
CREATE OR REPLACE VIEW v_stock_slow AS
SELECT
    ps.warehouse_id,
    w.wh_name,
    ps.part_id,
    p.part_code,
    p.part_name,
    ps.quantity,
    (SELECT MAX(l.log_time) FROM stock_log l
      WHERE l.part_id = ps.part_id AND l.warehouse_id = ps.warehouse_id) AS last_move_time,
    DATEDIFF(CURDATE(),
      (SELECT MAX(l.log_time) FROM stock_log l
        WHERE l.part_id = ps.part_id AND l.warehouse_id = ps.warehouse_id)) AS no_move_days,
    ps.quantity * p.unit_price AS stock_amount
FROM part_stock ps
JOIN part      p ON p.id = ps.part_id
JOIN warehouse w ON w.id = ps.warehouse_id;

-- 4) 按月×零件的净消耗（领用出库 - 领用退回，按实际流水发生时间）——消耗统计报表
--    出库 change_qty<0，退回 change_qty>0，统一取 -change_qty 为净消耗；
--    冲销不会删除原出库历史，跨月退回会落在退回发生的月份。
CREATE OR REPLACE VIEW v_consumption_monthly AS
SELECT
    DATE_FORMAT(l.log_time, '%Y-%m') AS ym,
    l.warehouse_id,
    ri.part_id,
    p.part_code,
    p.part_name,
    p.unit,
    SUM(-l.change_qty) AS qty,
    SUM(-l.change_qty * ri.unit_price) AS amount
FROM stock_log l
JOIN req_item ri ON ri.requisition_id = l.biz_id AND ri.part_id = l.part_id
JOIN part p ON p.id = ri.part_id
WHERE l.biz_type = 'requisition' AND l.change_type IN ('领用出库','领用退回')
GROUP BY DATE_FORMAT(l.log_time, '%Y-%m'), l.warehouse_id, ri.part_id,
         p.part_code, p.part_name, p.unit;

-- 5) 库存资金分析（按类别汇总数量与金额）——资金占用报表
CREATE OR REPLACE VIEW v_stock_value AS
SELECT
    c.id       AS cat_id,
    c.cat_name,
    SUM(ps.quantity)                  AS qty,
    SUM(ps.quantity * p.unit_price)   AS amount
FROM part_stock ps
JOIN part           p ON p.id = ps.part_id
JOIN parts_category c ON c.id = p.category_id
GROUP BY c.id, c.cat_name;

-- 6) 给 AI 的只读库存全景视图（字段可读、无敏感信息）——AI 只读账号只能查这类 v_ai_ 视图
CREATE OR REPLACE VIEW v_ai_stock_overview AS
SELECT
    p.part_code,
    p.part_name,
    c.cat_name,
    w.wh_name,
    ps.warehouse_id,
    ps.quantity,
    p.safety_stock,
    CASE WHEN ps.quantity < p.safety_stock THEN '是' ELSE '否' END AS below_safety,
    (SELECT DATEDIFF(CURDATE(), MAX(l.log_time)) FROM stock_log l
      WHERE l.part_id = ps.part_id AND l.warehouse_id = ps.warehouse_id) AS no_move_days,
    ps.quantity * p.unit_price AS stock_amount
FROM part_stock ps
JOIN part           p ON p.id = ps.part_id
JOIN parts_category c ON c.id = p.category_id
JOIN warehouse      w ON w.id = ps.warehouse_id;
