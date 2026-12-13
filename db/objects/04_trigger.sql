-- =====================================================================
-- 零件管理系统数据库  触发器脚本  04_trigger.sql
-- 适用： MySQL 8.0+ / InnoDB / utf8mb4
-- 说明： 用触发器把「流水只增不改」「已发料单据不可改」等规则强制在数据库层。
--        对应报告 4.6 触发器设计、2.5 规则③④。
-- 执行： 在 01_schema.sql 之后执行。
-- =====================================================================

SET NAMES utf8mb4;
USE parts_db;

DELIMITER $$

-- ① 库存流水只增不改：禁止 UPDATE
DROP TRIGGER IF EXISTS trg_stock_log_no_update$$
CREATE TRIGGER trg_stock_log_no_update BEFORE UPDATE ON stock_log
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '库存流水只增不改，禁止修改';
END$$

-- ② 库存流水只增不改：禁止 DELETE
DROP TRIGGER IF EXISTS trg_stock_log_no_delete$$
CREATE TRIGGER trg_stock_log_no_delete BEFORE DELETE ON stock_log
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '库存流水只增不改，禁止删除';
END$$

-- ③ 领用单状态机：待审核→已发料/已驳回，已发料→已冲销；已驳回/已冲销均为终态
DROP TRIGGER IF EXISTS trg_requisition_no_edit_when_issued$$
CREATE TRIGGER trg_requisition_no_edit_when_issued BEFORE UPDATE ON requisition
FOR EACH ROW
BEGIN
  -- 只允许这两条状态迁移；已驳回、已冲销不能改回待审核重开。
  IF OLD.status <> NEW.status THEN
    IF NOT (
      (OLD.status = '待审核' AND NEW.status IN ('已发料','已驳回'))
      OR (OLD.status = '已发料' AND NEW.status = '已冲销')
    ) THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '领用单状态只能按 待审核→已发料/已驳回、已发料→已冲销 流转';
    END IF;
  END IF;
  -- 已发料及终态单据的业务字段不许改；允许写状态推进与审核/冲销留痕列。
  IF OLD.status IN ('已发料','已驳回','已冲销') THEN
    IF NEW.warehouse_id <> OLD.warehouse_id
       OR NEW.requester_id <> OLD.requester_id
       OR NEW.total_amount  <> OLD.total_amount
       OR NOT (NEW.work_order_no <=> OLD.work_order_no)
       OR NOT (NEW.equipment_no  <=> OLD.equipment_no) THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '已发料/已驳回/已冲销单据不可修改业务字段';
    END IF;
  END IF;
END$$

-- ④ 已发料/已冲销单据的明细不得新增
DROP TRIGGER IF EXISTS trg_req_item_guard_ins$$
CREATE TRIGGER trg_req_item_guard_ins BEFORE INSERT ON req_item
FOR EACH ROW
BEGIN
  DECLARE v_st VARCHAR(10) DEFAULT NULL;
  SELECT status INTO v_st FROM requisition WHERE id = NEW.requisition_id;
  IF v_st IN ('已发料','已冲销','已驳回') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '该领用单已发料/冲销/驳回，不能新增明细';
  END IF;
END$$

-- ⑤ 已发料/已冲销单据的明细不得修改
DROP TRIGGER IF EXISTS trg_req_item_guard_upd$$
CREATE TRIGGER trg_req_item_guard_upd BEFORE UPDATE ON req_item
FOR EACH ROW
BEGIN
  DECLARE v_st VARCHAR(10) DEFAULT NULL;
  SELECT status INTO v_st FROM requisition WHERE id = OLD.requisition_id;
  IF v_st IN ('已发料','已冲销','已驳回') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '该领用单已发料/冲销/驳回，不能修改明细';
  END IF;
END$$

-- ⑥ 已发料/已冲销单据的明细不得删除
DROP TRIGGER IF EXISTS trg_req_item_guard_del$$
CREATE TRIGGER trg_req_item_guard_del BEFORE DELETE ON req_item
FOR EACH ROW
BEGIN
  DECLARE v_st VARCHAR(10) DEFAULT NULL;
  SELECT status INTO v_st FROM requisition WHERE id = OLD.requisition_id;
  IF v_st IN ('已发料','已冲销','已驳回') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '该领用单已发料/冲销/驳回，不能删除明细';
  END IF;
END$$

DELIMITER ;
