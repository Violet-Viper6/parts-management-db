-- =====================================================================
-- 零件管理系统数据库  索引脚本  02_index.sql
-- 适用： MySQL 8.0+ / InnoDB / utf8mb4
-- 说明： 主键、唯一键、外键自动索引已在 01_schema.sql 中建立。
--        本文件只补「业务查询需要的二级/复合索引」，用于报告 4.4 索引设计。
-- 执行： 在 01_schema.sql 之后执行一次（重复执行会因索引已存在报错，属正常）。
-- =====================================================================

SET NAMES utf8mb4;
USE parts_db;

-- 按零件名称模糊搜索
CREATE INDEX idx_part_name        ON part (part_name);
-- 采购单按下单日期查
CREATE INDEX idx_po_order_date    ON purchase_order (order_date);
-- 领用单按申请时间查（报表/待办）
CREATE INDEX idx_req_apply_time   ON requisition (apply_time);
-- 比价：某零件按供应价排序
CREATE INDEX idx_supply_price     ON supply (part_id, supply_price);
-- 呆滞分析：某零件在某仓的流水按时间（复合，覆盖按仓查流水）
CREATE INDEX idx_log_part_wh_time ON stock_log (part_id, warehouse_id, log_time);
-- 审计台账按时间倒序取最新：log_time + id 保证同秒记录也有稳定顺序
CREATE INDEX idx_log_time          ON stock_log (log_time, id);
