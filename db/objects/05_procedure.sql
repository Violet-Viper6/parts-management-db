-- =====================================================================
-- 零件管理系统数据库  存储过程与函数脚本  05_procedure.sql
-- 适用： MySQL 8.0+ / InnoDB / utf8mb4
-- 说明： 把「到货入库」「审核发料」「冲销领用」「盘点调整」封进事务存储过程，内部用
--        SELECT ... FOR UPDATE 锁库存行，并在同一事务写 stock_log。
--        对应报告 4.7 存储过程与函数、4.8 事务与并发控制、2.5 规则②③④。
-- 执行： 在 01_schema.sql、04_trigger.sql 之后执行。
-- =====================================================================

SET NAMES utf8mb4;
USE parts_db;

DELIMITER $$

-- ---------------------------------------------------------------
-- 函数：查询某仓某零件的当前库存
-- ---------------------------------------------------------------
DROP FUNCTION IF EXISTS fn_stock_qty$$
CREATE FUNCTION fn_stock_qty(p_warehouse INT UNSIGNED, p_part INT UNSIGNED)
RETURNS DECIMAL(14,2)
READS SQL DATA
BEGIN
  DECLARE v DECIMAL(14,2) DEFAULT 0;
  SELECT IFNULL(MAX(quantity),0) INTO v
  FROM part_stock WHERE warehouse_id = p_warehouse AND part_id = p_part;
  RETURN v;
END$$

-- ---------------------------------------------------------------
-- 存储过程：到货入库（按实收数量入库 + 写流水 + 推进采购单状态）
--   p_order_id     采购单
--   p_part_id      零件
--   p_warehouse_id 入库仓库（采购单本身不含仓库，入库时指定）
--   p_qty          本次实收数量
--   p_operator     操作人
-- ---------------------------------------------------------------
DROP PROCEDURE IF EXISTS sp_receive_purchase$$
CREATE PROCEDURE sp_receive_purchase(
  IN p_order_id BIGINT UNSIGNED,
  IN p_part_id INT UNSIGNED,
  IN p_warehouse_id INT UNSIGNED,
  IN p_qty DECIMAL(14,2),
  IN p_operator INT UNSIGNED
)
BEGIN
  DECLARE v_cnt INT DEFAULT 0;
  DECLARE v_before DECIMAL(14,2) DEFAULT 0;
  DECLARE v_after  DECIMAL(14,2) DEFAULT 0;
  DECLARE v_unfinished INT DEFAULT 0;
  DECLARE v_wh_ok INT DEFAULT 0;
  DECLARE v_op_role VARCHAR(32) DEFAULT NULL;
  DECLARE v_wh_status TINYINT DEFAULT NULL;
  DECLARE v_po_status VARCHAR(16) DEFAULT NULL;
  DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;

  IF p_qty <= 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '到货数量必须大于0';
  END IF;

  -- 行级校验（防绕过接口直接 CALL）：库管员只能往自己负责的仓入库
  SELECT rr.role_code INTO v_op_role
    FROM sys_user u JOIN sys_role rr ON rr.id = u.role_id WHERE u.id = p_operator;
  IF v_op_role = 'keeper' THEN
    SELECT COUNT(*) INTO v_wh_ok FROM warehouse
      WHERE id = p_warehouse_id AND keeper_id = p_operator;
    IF v_wh_ok = 0 THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '库管员只能操作自己负责的仓库';
    END IF;
  END IF;
  SELECT status INTO v_wh_status FROM warehouse WHERE id = p_warehouse_id;
  IF v_wh_status IS NULL OR v_wh_status <> 1 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '仓库已停用，只能查看，不能操作';
  END IF;

  START TRANSACTION;

  -- 单据状态机：只有已下单/部分到货能继续收货；草稿、已取消、已拒收、已到货均拒绝。
  SELECT COUNT(*) INTO v_cnt FROM purchase_order WHERE id = p_order_id;
  IF v_cnt = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '采购单不存在';
  END IF;
  SELECT status INTO v_po_status FROM purchase_order WHERE id = p_order_id FOR UPDATE;
  IF v_po_status NOT IN ('已下单','部分到货') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '只有已下单或部分到货的采购单才能入库';
  END IF;

  SELECT COUNT(*) INTO v_cnt FROM purchase_item WHERE order_id = p_order_id AND part_id = p_part_id;
  IF v_cnt = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '采购明细不存在';
  END IF;

  -- 保证库存行存在后加锁
  INSERT IGNORE INTO part_stock(warehouse_id, part_id, quantity) VALUES(p_warehouse_id, p_part_id, 0);
  SELECT quantity INTO v_before FROM part_stock
    WHERE warehouse_id = p_warehouse_id AND part_id = p_part_id FOR UPDATE;
  SET v_after = v_before + p_qty;

  UPDATE part_stock SET quantity = v_after
    WHERE warehouse_id = p_warehouse_id AND part_id = p_part_id;

  INSERT INTO stock_log(part_id, warehouse_id, change_type, change_qty, before_qty, after_qty, biz_type, biz_id, operator_id)
    VALUES(p_part_id, p_warehouse_id, '入库', p_qty, v_before, v_after, 'purchase', p_order_id, p_operator);

  UPDATE purchase_item SET received_qty = received_qty + p_qty
    WHERE order_id = p_order_id AND part_id = p_part_id;

  SELECT COUNT(*) INTO v_unfinished FROM purchase_item
    WHERE order_id = p_order_id AND received_qty < quantity;
  IF v_unfinished = 0 THEN
    UPDATE purchase_order SET status = '已到货' WHERE id = p_order_id AND status IN ('已下单','部分到货');
  ELSE
    UPDATE purchase_order SET status = '部分到货' WHERE id = p_order_id AND status IN ('已下单','部分到货');
  END IF;

  COMMIT;
END$$

-- ---------------------------------------------------------------
-- 存储过程：审核发料（校验状态 -> 逐行锁库存、扣减、写流水 -> 改单状态）
--   p_req_id   领用单
--   p_reviewer 审核人（发料人）
-- ---------------------------------------------------------------
DROP PROCEDURE IF EXISTS sp_issue_requisition$$
CREATE PROCEDURE sp_issue_requisition(
  IN p_req_id BIGINT UNSIGNED,
  IN p_reviewer INT UNSIGNED
)
BEGIN
  DECLARE v_cnt INT DEFAULT 0;
  DECLARE v_status VARCHAR(10) DEFAULT NULL;
  DECLARE v_wh INT UNSIGNED DEFAULT NULL;
  DECLARE v_part INT UNSIGNED DEFAULT NULL;
  DECLARE v_need DECIMAL(14,2) DEFAULT 0;
  DECLARE v_stock DECIMAL(14,2) DEFAULT 0;
  DECLARE v_wh_ok INT DEFAULT 0;
  DECLARE v_op_role VARCHAR(32) DEFAULT NULL;
  DECLARE v_wh_status TINYINT DEFAULT NULL;
  DECLARE done INT DEFAULT 0;
  DECLARE cur CURSOR FOR SELECT part_id, quantity FROM req_item WHERE requisition_id = p_req_id;
  DECLARE CONTINUE HANDLER FOR NOT FOUND SET done = 1;
  DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;

  START TRANSACTION;

  SELECT COUNT(*) INTO v_cnt FROM requisition WHERE id = p_req_id;
  IF v_cnt = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '领用单不存在';
  END IF;

  SELECT status, warehouse_id INTO v_status, v_wh FROM requisition WHERE id = p_req_id FOR UPDATE;
  IF v_status <> '待审核' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '只有待审核的单据才能发料';
  END IF;

  -- 行级校验：库管员只能发自己仓的单
  SELECT rr.role_code INTO v_op_role
    FROM sys_user u JOIN sys_role rr ON rr.id = u.role_id WHERE u.id = p_reviewer;
  IF v_op_role = 'keeper' THEN
    SELECT COUNT(*) INTO v_wh_ok FROM warehouse
      WHERE id = v_wh AND keeper_id = p_reviewer;
    IF v_wh_ok = 0 THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '库管员只能操作自己负责的仓库';
    END IF;
  END IF;
  SELECT status INTO v_wh_status FROM warehouse WHERE id = v_wh;
  IF v_wh_status IS NULL OR v_wh_status <> 1 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '仓库已停用，只能查看，不能操作';
  END IF;

  -- 确保每个明细零件在该仓都有库存行（避免锁不到行）
  INSERT IGNORE INTO part_stock(warehouse_id, part_id, quantity)
    SELECT v_wh, ri.part_id, 0 FROM req_item ri WHERE ri.requisition_id = p_req_id;

  OPEN cur;
  read_loop: LOOP
    FETCH cur INTO v_part, v_need;
    IF done = 1 THEN
      LEAVE read_loop;
    END IF;
    SELECT quantity INTO v_stock FROM part_stock
      WHERE warehouse_id = v_wh AND part_id = v_part FOR UPDATE;
    IF v_stock < v_need THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '库存不足，发料失败';
    END IF;
    UPDATE part_stock SET quantity = v_stock - v_need
      WHERE warehouse_id = v_wh AND part_id = v_part;
    INSERT INTO stock_log(part_id, warehouse_id, change_type, change_qty, before_qty, after_qty, biz_type, biz_id, operator_id)
      VALUES(v_part, v_wh, '领用出库', -v_need, v_stock, v_stock - v_need, 'requisition', p_req_id, p_reviewer);
  END LOOP;
  CLOSE cur;

  UPDATE requisition SET status = '已发料', reviewer_id = p_reviewer, review_time = NOW()
    WHERE id = p_req_id;

  COMMIT;
END$$

-- ---------------------------------------------------------------
-- 存储过程：冲销领用（已发料 -> 已冲销，整单全额退回）
--   p_req_id   领用单
--   p_operator 冲销操作人（与审核同权 requisition.approve）
--   规则：只能冲销一次；逐行锁库存加回数量；写「领用退回」反向流水
-- ---------------------------------------------------------------
DROP PROCEDURE IF EXISTS sp_reverse_requisition$$
CREATE PROCEDURE sp_reverse_requisition(
  IN p_req_id BIGINT UNSIGNED,
  IN p_operator INT UNSIGNED
)
BEGIN
  DECLARE v_cnt INT DEFAULT 0;
  DECLARE v_status VARCHAR(10) DEFAULT NULL;
  DECLARE v_wh INT UNSIGNED DEFAULT NULL;
  DECLARE v_part INT UNSIGNED DEFAULT NULL;
  DECLARE v_qty DECIMAL(14,2) DEFAULT 0;
  DECLARE v_stock DECIMAL(14,2) DEFAULT 0;
  DECLARE v_wh_ok INT DEFAULT 0;
  DECLARE v_op_role VARCHAR(32) DEFAULT NULL;
  DECLARE v_wh_status TINYINT DEFAULT NULL;
  DECLARE done INT DEFAULT 0;
  DECLARE cur CURSOR FOR SELECT part_id, quantity FROM req_item WHERE requisition_id = p_req_id;
  DECLARE CONTINUE HANDLER FOR NOT FOUND SET done = 1;
  DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;

  START TRANSACTION;

  SELECT COUNT(*) INTO v_cnt FROM requisition WHERE id = p_req_id;
  IF v_cnt = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '领用单不存在';
  END IF;

  SELECT status, warehouse_id INTO v_status, v_wh FROM requisition WHERE id = p_req_id FOR UPDATE;
  IF v_status = '已冲销' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '该单据已冲销，不能重复冲销';
  END IF;
  IF v_status <> '已发料' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '只有已发料的单据才能冲销';
  END IF;

  -- 行级校验：库管员只能冲销自己仓的单
  SELECT rr.role_code INTO v_op_role
    FROM sys_user u JOIN sys_role rr ON rr.id = u.role_id WHERE u.id = p_operator;
  IF v_op_role = 'keeper' THEN
    SELECT COUNT(*) INTO v_wh_ok FROM warehouse
      WHERE id = v_wh AND keeper_id = p_operator;
    IF v_wh_ok = 0 THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '库管员只能操作自己负责的仓库';
    END IF;
  END IF;
  SELECT status INTO v_wh_status FROM warehouse WHERE id = v_wh;
  IF v_wh_status IS NULL OR v_wh_status <> 1 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '仓库已停用，只能查看，不能操作';
  END IF;

  -- 确保每个明细零件在该仓都有库存行（避免锁不到行）
  INSERT IGNORE INTO part_stock(warehouse_id, part_id, quantity)
    SELECT v_wh, ri.part_id, 0 FROM req_item ri WHERE ri.requisition_id = p_req_id;

  OPEN cur;
  rev_loop: LOOP
    FETCH cur INTO v_part, v_qty;
    IF done = 1 THEN
      LEAVE rev_loop;
    END IF;
    SELECT quantity INTO v_stock FROM part_stock
      WHERE warehouse_id = v_wh AND part_id = v_part FOR UPDATE;
    UPDATE part_stock SET quantity = v_stock + v_qty
      WHERE warehouse_id = v_wh AND part_id = v_part;
    INSERT INTO stock_log(part_id, warehouse_id, change_type, change_qty, before_qty, after_qty, biz_type, biz_id, operator_id)
      VALUES(v_part, v_wh, '领用退回', v_qty, v_stock, v_stock + v_qty, 'requisition', p_req_id, p_operator);
  END LOOP;
  CLOSE cur;

  UPDATE requisition SET status = '已冲销', reverse_by = p_operator, reverse_time = NOW()
    WHERE id = p_req_id;

  COMMIT;
END$$

-- ---------------------------------------------------------------
-- 存储过程：盘点调整（把库存直接调到实盘数，差异写流水留痕）
-- ---------------------------------------------------------------
DROP PROCEDURE IF EXISTS sp_adjust_stock$$
CREATE PROCEDURE sp_adjust_stock(
  IN p_warehouse INT UNSIGNED,
  IN p_part INT UNSIGNED,
  IN p_new_qty DECIMAL(14,2),
  IN p_operator INT UNSIGNED
)
BEGIN
  DECLARE v_before DECIMAL(14,2) DEFAULT 0;
  DECLARE v_diff DECIMAL(14,2) DEFAULT 0;
  DECLARE v_wh_ok INT DEFAULT 0;
  DECLARE v_op_role VARCHAR(32) DEFAULT NULL;
  DECLARE v_wh_status TINYINT DEFAULT NULL;
  DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;

  IF p_new_qty < 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '库存不能为负';
  END IF;

  -- 行级校验：库管员只能盘点自己负责的仓
  SELECT rr.role_code INTO v_op_role
    FROM sys_user u JOIN sys_role rr ON rr.id = u.role_id WHERE u.id = p_operator;
  IF v_op_role = 'keeper' THEN
    SELECT COUNT(*) INTO v_wh_ok FROM warehouse
      WHERE id = p_warehouse AND keeper_id = p_operator;
    IF v_wh_ok = 0 THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '库管员只能操作自己负责的仓库';
    END IF;
  END IF;
  SELECT status INTO v_wh_status FROM warehouse WHERE id = p_warehouse;
  IF v_wh_status IS NULL OR v_wh_status <> 1 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '仓库已停用，只能查看，不能操作';
  END IF;

  START TRANSACTION;
  INSERT IGNORE INTO part_stock(warehouse_id, part_id, quantity) VALUES(p_warehouse, p_part, 0);
  SELECT quantity INTO v_before FROM part_stock
    WHERE warehouse_id = p_warehouse AND part_id = p_part FOR UPDATE;
  SET v_diff = p_new_qty - v_before;
  IF v_diff <> 0 THEN
    UPDATE part_stock SET quantity = p_new_qty
      WHERE warehouse_id = p_warehouse AND part_id = p_part;
    INSERT INTO stock_log(part_id, warehouse_id, change_type, change_qty, before_qty, after_qty, biz_type, biz_id, operator_id)
      VALUES(p_part, p_warehouse, '盘点调整', v_diff, v_before, p_new_qty, 'check', NULL, p_operator);
  END IF;
  COMMIT;
END$$

DELIMITER ;
