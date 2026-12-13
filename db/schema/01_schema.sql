-- =====================================================================
-- 零件管理系统数据库  建表脚本  01_schema.sql
-- 适用： MySQL 8.0+  /  InnoDB  /  utf8mb4
-- 内容： 建库 + 16 张表 + 主键(实体完整性)/外键(参照完整性)/UNIQUE/CHECK/默认值(用户定义完整性) + 字段注释
-- 范围： 本脚本只做“表与约束”（阶段 2）。索引补充、视图、触发器、存储过程、权限脚本见阶段 3（02~06）。
-- 执行： mysql -u root -p --default-character-set=utf8mb4 < 01_schema.sql
-- 重跑： 脚本可重复执行（会先删同名表再建）。
-- =====================================================================

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

CREATE DATABASE IF NOT EXISTS parts_db
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_general_ci;
USE parts_db;

-- 先删旧表（顺序按依赖倒序，配合 FOREIGN_KEY_CHECKS=0 更稳）
DROP TABLE IF EXISTS ai_suggestion;
DROP TABLE IF EXISTS ai_request_log;
DROP TABLE IF EXISTS stock_log;
DROP TABLE IF EXISTS req_item;
DROP TABLE IF EXISTS requisition;
DROP TABLE IF EXISTS bom;
DROP TABLE IF EXISTS purchase_item;
DROP TABLE IF EXISTS purchase_order;
DROP TABLE IF EXISTS supply;
DROP TABLE IF EXISTS supplier;
DROP TABLE IF EXISTS part_stock;
DROP TABLE IF EXISTS part;
DROP TABLE IF EXISTS parts_category;
DROP TABLE IF EXISTS sys_user;
DROP TABLE IF EXISTS warehouse;
DROP TABLE IF EXISTS sys_role;

-- =====================================================================
-- 一、系统与权限
-- =====================================================================

-- 1. 角色表
CREATE TABLE sys_role (
  id          INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '角色ID',
  role_code   VARCHAR(32)  NOT NULL COMMENT '角色编码(admin/keeper/buyer/requester/supervisor)',
  role_name   VARCHAR(50)  NOT NULL COMMENT '角色名称',
  description VARCHAR(255) NULL COMMENT '角色说明',
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (id),
  UNIQUE KEY uk_role_code (role_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='角色表';

-- 2. 仓库表
CREATE TABLE warehouse (
  id         INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '仓库ID',
  wh_code    VARCHAR(20)  NOT NULL COMMENT '仓库编码',
  wh_name    VARCHAR(100) NOT NULL COMMENT '仓库名称',
  address    VARCHAR(255) NULL COMMENT '仓库地址',
  status     TINYINT      NOT NULL DEFAULT 1 COMMENT '状态:1启用 0停用(停用仓只读)',
  keeper_id  INT UNSIGNED NULL COMMENT '负责库管员ID(一个仓一个负责人;一个库管员可负责多仓)',
  remark     VARCHAR(255) NULL COMMENT '备注',
  created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (id),
  UNIQUE KEY uk_wh_code (wh_code),
  CONSTRAINT chk_warehouse_status CHECK (status IN (0,1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='仓库表';

-- 3. 用户表
CREATE TABLE sys_user (
  id            INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '用户ID',
  username      VARCHAR(50)  NOT NULL COMMENT '登录名',
  password_hash VARCHAR(255) NOT NULL COMMENT '密码哈希(加盐)',
  real_name     VARCHAR(50)  NULL COMMENT '真实姓名',
  role_id       INT UNSIGNED NOT NULL COMMENT '角色ID',
  warehouse_id  INT UNSIGNED NULL COMMENT '默认仓(领料人发料用);库管员的范围由 warehouse.keeper_id 决定',
  phone         VARCHAR(30)  NULL COMMENT '电话',
  email         VARCHAR(100) NULL COMMENT '邮箱',
  status        TINYINT      NOT NULL DEFAULT 1 COMMENT '状态:1启用 0停用',
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (id),
  UNIQUE KEY uk_username (username),
  KEY idx_user_role (role_id),
  KEY idx_user_wh (warehouse_id),
  CONSTRAINT fk_user_role FOREIGN KEY (role_id) REFERENCES sys_role (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_user_wh   FOREIGN KEY (warehouse_id) REFERENCES warehouse (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_user_status CHECK (status IN (0,1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='用户表';

-- 仓库的“负责库管员”外键：warehouse 比 sys_user 先建，所以放在这里补 FK
ALTER TABLE warehouse
  ADD CONSTRAINT fk_wh_keeper FOREIGN KEY (keeper_id) REFERENCES sys_user (id)
  ON DELETE SET NULL ON UPDATE CASCADE;

-- =====================================================================
-- 二、主数据
-- =====================================================================

-- 4. 零件类别表（两级树，自关联）
CREATE TABLE parts_category (
  id         INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '类别ID',
  parent_id  INT UNSIGNED NULL COMMENT '上级类别ID;NULL为顶级',
  cat_code   VARCHAR(20)  NOT NULL COMMENT '类别编码',
  cat_name   VARCHAR(50)  NOT NULL COMMENT '类别名称',
  level      TINYINT      NOT NULL DEFAULT 1 COMMENT '层级:1一级 2二级',
  sort_no    INT          NOT NULL DEFAULT 0 COMMENT '排序号',
  remark     VARCHAR(255) NULL COMMENT '备注',
  created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (id),
  UNIQUE KEY uk_cat_code (cat_code),
  KEY idx_cat_parent (parent_id),
  CONSTRAINT fk_cat_parent FOREIGN KEY (parent_id) REFERENCES parts_category (id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_cat_level CHECK ( (level = 1 AND parent_id IS NULL) OR (level = 2 AND parent_id IS NOT NULL) )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='零件类别表';

-- 5. 零件表
CREATE TABLE part (
  id           INT UNSIGNED  NOT NULL AUTO_INCREMENT COMMENT '零件ID',
  part_code    VARCHAR(32)   NOT NULL COMMENT '零件编码(类别码+流水号,全局唯一)',
  part_name    VARCHAR(100)  NOT NULL COMMENT '零件名称',
  category_id  INT UNSIGNED  NOT NULL COMMENT '类别ID',
  spec         VARCHAR(100)  NULL COMMENT '规格型号',
  unit         VARCHAR(10)   NOT NULL COMMENT '计量单位',
  safety_stock DECIMAL(14,2) NOT NULL DEFAULT 0.00 COMMENT '安全库存(低于则预警)',
  unit_price   DECIMAL(12,2) NOT NULL DEFAULT 0.00 COMMENT '参考单价',
  status       TINYINT       NOT NULL DEFAULT 1 COMMENT '状态:1启用 0停用',
  remark       VARCHAR(255)  NULL COMMENT '备注',
  created_at   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (id),
  UNIQUE KEY uk_part_code (part_code),
  KEY idx_part_category (category_id),
  CONSTRAINT fk_part_category FOREIGN KEY (category_id) REFERENCES parts_category (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT chk_part_safety CHECK (safety_stock >= 0),
  CONSTRAINT chk_part_price  CHECK (unit_price >= 0),
  CONSTRAINT chk_part_status CHECK (status IN (0,1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='零件表';

-- 6. 零件库存表（仓库×零件，当前数量）
CREATE TABLE part_stock (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '库存记录ID',
  warehouse_id INT UNSIGNED    NOT NULL COMMENT '仓库ID',
  part_id      INT UNSIGNED    NOT NULL COMMENT '零件ID',
  quantity     DECIMAL(14,2)   NOT NULL DEFAULT 0.00 COMMENT '当前库存数量(不可为负)',
  updated_at   DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (id),
  UNIQUE KEY uk_stock_wh_part (warehouse_id, part_id),
  KEY idx_stock_part (part_id),
  CONSTRAINT fk_stock_wh   FOREIGN KEY (warehouse_id) REFERENCES warehouse (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_stock_part FOREIGN KEY (part_id) REFERENCES part (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT chk_stock_qty CHECK (quantity >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='零件库存表';

-- 7. 供应商表
CREATE TABLE supplier (
  id             INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '供应商ID',
  supplier_code  VARCHAR(32)  NOT NULL COMMENT '供应商编码',
  supplier_name  VARCHAR(100) NOT NULL COMMENT '供应商名称',
  contact_person VARCHAR(50)  NULL COMMENT '联系人',
  phone          VARCHAR(30)  NULL COMMENT '联系电话',
  email          VARCHAR(100) NULL COMMENT '邮箱',
  credit_level   TINYINT      NOT NULL DEFAULT 3 COMMENT '信用评级(1~5)',
  address        VARCHAR(255) NULL COMMENT '地址',
  status         TINYINT      NOT NULL DEFAULT 1 COMMENT '状态:1启用 0停用',
  remark         VARCHAR(255) NULL COMMENT '备注',
  created_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (id),
  UNIQUE KEY uk_supplier_code (supplier_code),
  CONSTRAINT chk_supplier_credit CHECK (credit_level BETWEEN 1 AND 5),
  CONSTRAINT chk_supplier_status CHECK (status IN (0,1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='供应商表';

-- 8. 供应关系表（供应商×零件，按价格记录日期保存历史报价）
CREATE TABLE supply (
  supplier_id    INT UNSIGNED  NOT NULL COMMENT '供应商ID',
  part_id        INT UNSIGNED  NOT NULL COMMENT '零件ID',
  effective_date DATE          NOT NULL COMMENT '价格记录日期',
  supply_price   DECIMAL(12,2) NOT NULL COMMENT '供应价',
  lead_time_days INT           NOT NULL DEFAULT 0 COMMENT '供货周期(天)',
  min_order_qty  DECIMAL(12,2) NOT NULL DEFAULT 0.00 COMMENT '最小起订量',
  remark         VARCHAR(255)  NULL COMMENT '备注',
  created_at     DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (supplier_id, part_id, effective_date),
  KEY idx_supply_part (part_id),
  CONSTRAINT fk_supply_supplier FOREIGN KEY (supplier_id) REFERENCES supplier (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_supply_part     FOREIGN KEY (part_id) REFERENCES part (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT chk_supply_price CHECK (supply_price >= 0),
  CONSTRAINT chk_supply_lead  CHECK (lead_time_days >= 0),
  CONSTRAINT chk_supply_moq   CHECK (min_order_qty >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='供应关系表';

-- =====================================================================
-- 三、业务单据
-- =====================================================================

-- 9. 采购单表
CREATE TABLE purchase_order (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '采购单ID',
  order_no      VARCHAR(32)     NOT NULL COMMENT '采购单号',
  supplier_id   INT UNSIGNED    NOT NULL COMMENT '供应商ID',
  status        ENUM('草稿','已下单','部分到货','已到货','已取消','已拒收') NOT NULL DEFAULT '草稿' COMMENT '单据状态(已拒收=整单拒收,一行未收)',
  order_date    DATE            NOT NULL COMMENT '下单日期',
  expected_date DATE            NULL COMMENT '预计到货日期',
  total_amount  DECIMAL(16,2)   NOT NULL DEFAULT 0.00 COMMENT '合计金额',
  created_by    INT UNSIGNED    NULL COMMENT '制单人',
  reject_reason VARCHAR(255)    NULL COMMENT '拒收原因(整单拒收时填写)',
  rejected_by   INT UNSIGNED    NULL COMMENT '拒收人ID',
  rejected_at   DATETIME        NULL COMMENT '拒收时间',
  remark        VARCHAR(255)    NULL COMMENT '备注',
  created_at    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (id),
  UNIQUE KEY uk_po_no (order_no),
  KEY idx_po_supplier (supplier_id, order_date),
  KEY idx_po_status (status),
  CONSTRAINT fk_po_supplier FOREIGN KEY (supplier_id) REFERENCES supplier (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_po_creator  FOREIGN KEY (created_by) REFERENCES sys_user (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_po_rejector FOREIGN KEY (rejected_by) REFERENCES sys_user (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_po_total CHECK (total_amount >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='采购单表';

-- 10. 采购明细表
CREATE TABLE purchase_item (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '明细ID',
  order_id     BIGINT UNSIGNED NOT NULL COMMENT '采购单ID',
  part_id      INT UNSIGNED    NOT NULL COMMENT '零件ID',
  quantity     DECIMAL(14,2)   NOT NULL COMMENT '采购数量',
  unit_price   DECIMAL(12,2)   NOT NULL COMMENT '采购单价(下单时快照)',
  amount       DECIMAL(18,2)   GENERATED ALWAYS AS (quantity * unit_price) STORED COMMENT '金额=数量*单价(生成列)',
  received_qty DECIMAL(14,2)   NOT NULL DEFAULT 0.00 COMMENT '已到货数量',
  remark       VARCHAR(255)    NULL COMMENT '备注',
  PRIMARY KEY (id),
  UNIQUE KEY uk_poi_order_part (order_id, part_id),
  KEY idx_poi_part (part_id),
  CONSTRAINT fk_poi_order FOREIGN KEY (order_id) REFERENCES purchase_order (id) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_poi_part  FOREIGN KEY (part_id) REFERENCES part (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT chk_poi_qty   CHECK (quantity > 0),
  CONSTRAINT chk_poi_price CHECK (unit_price >= 0),
  CONSTRAINT chk_poi_recv  CHECK (received_qty >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='采购明细表';

-- 11. 物料清单表（BOM，自关联：父件/子件）
CREATE TABLE bom (
  id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT 'BOM记录ID',
  parent_part_id    INT UNSIGNED    NOT NULL COMMENT '父件(成品)零件ID',
  component_part_id INT UNSIGNED    NOT NULL COMMENT '子件(组件)零件ID',
  qty               DECIMAL(14,3)   NOT NULL COMMENT '单位用量',
  remark            VARCHAR(255)    NULL COMMENT '备注',
  created_at        DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (id),
  UNIQUE KEY uk_bom_parent_comp (parent_part_id, component_part_id),
  KEY idx_bom_component (component_part_id),
  CONSTRAINT fk_bom_parent    FOREIGN KEY (parent_part_id) REFERENCES part (id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_bom_component FOREIGN KEY (component_part_id) REFERENCES part (id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_bom_qty      CHECK (qty > 0),
  CONSTRAINT chk_bom_not_self CHECK (parent_part_id <> component_part_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='物料清单表(BOM)';

-- 12. 领用单表
CREATE TABLE requisition (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '领用单ID',
  req_no        VARCHAR(32)     NOT NULL COMMENT '领用单号',
  warehouse_id  INT UNSIGNED    NOT NULL COMMENT '发料仓库ID',
  requester_id  INT UNSIGNED    NOT NULL COMMENT '领料人ID',
  work_order_no VARCHAR(50)     NULL COMMENT '工单号',
  equipment_no  VARCHAR(50)     NULL COMMENT '设备编号(按设备领用时填)',
  status        ENUM('待审核','已驳回','已发料','已冲销') NOT NULL DEFAULT '待审核' COMMENT '单据状态(状态机:待审核/已驳回/已发料/已冲销)',
  apply_time    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '申请时间',
  reviewer_id   INT UNSIGNED    NULL COMMENT '审核人ID',
  review_time   DATETIME        NULL COMMENT '审核时间',
  reverse_by    INT UNSIGNED    NULL COMMENT '冲销操作人ID',
  reverse_time  DATETIME        NULL COMMENT '冲销时间',
  total_amount  DECIMAL(16,2)   NOT NULL DEFAULT 0.00 COMMENT '合计金额',
  remark        VARCHAR(255)    NULL COMMENT '备注',
  created_at    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (id),
  UNIQUE KEY uk_req_no (req_no),
  KEY idx_req_status_wh (status, warehouse_id),
  KEY idx_req_requester (requester_id),
  KEY idx_req_reviewer (reviewer_id),
  CONSTRAINT fk_req_wh        FOREIGN KEY (warehouse_id) REFERENCES warehouse (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_req_requester FOREIGN KEY (requester_id) REFERENCES sys_user (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_req_reviewer  FOREIGN KEY (reviewer_id) REFERENCES sys_user (id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_req_reverse   FOREIGN KEY (reverse_by) REFERENCES sys_user (id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_req_total CHECK (total_amount >= 0),
  CONSTRAINT chk_req_reviewer CHECK (status = '待审核' OR reviewer_id IS NOT NULL),
  CONSTRAINT chk_req_review_time CHECK (review_time IS NULL OR review_time >= apply_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='领用单表';

-- 13. 领用明细表
CREATE TABLE req_item (
  id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '明细ID',
  requisition_id BIGINT UNSIGNED NOT NULL COMMENT '领用单ID',
  part_id        INT UNSIGNED    NOT NULL COMMENT '零件ID',
  quantity       DECIMAL(14,2)   NOT NULL COMMENT '领用数量',
  unit_price     DECIMAL(12,2)   NOT NULL DEFAULT 0.00 COMMENT '单价(发料时快照)',
  amount         DECIMAL(18,2)   GENERATED ALWAYS AS (quantity * unit_price) STORED COMMENT '金额=数量*单价(生成列)',
  remark         VARCHAR(255)    NULL COMMENT '备注',
  PRIMARY KEY (id),
  UNIQUE KEY uk_reqi_req_part (requisition_id, part_id),
  KEY idx_reqi_part (part_id),
  CONSTRAINT fk_reqi_req  FOREIGN KEY (requisition_id) REFERENCES requisition (id) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_reqi_part FOREIGN KEY (part_id) REFERENCES part (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT chk_reqi_qty   CHECK (quantity > 0),
  CONSTRAINT chk_reqi_price CHECK (unit_price >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='领用明细表';

-- 14. 库存流水表（只增不改；具体“禁止改”用阶段3的权限/触发器保障）
CREATE TABLE stock_log (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '流水ID',
  part_id      INT UNSIGNED    NOT NULL COMMENT '零件ID',
  warehouse_id INT UNSIGNED    NOT NULL COMMENT '仓库ID',
  change_type  ENUM('入库','领用出库','盘点调整','调拨入','调拨出','报废','退供应商','领用退回') NOT NULL COMMENT '变动类型',
  change_qty   DECIMAL(14,2)   NOT NULL COMMENT '变动数量(正=增加,负=减少)',
  before_qty   DECIMAL(14,2)   NOT NULL COMMENT '变动前结存',
  after_qty    DECIMAL(14,2)   NOT NULL COMMENT '变动后结存',
  biz_type     VARCHAR(20)     NULL COMMENT '业务类型(purchase/requisition/check...)',
  biz_id       BIGINT UNSIGNED NULL COMMENT '关联单据ID',
  operator_id  INT UNSIGNED    NULL COMMENT '操作人ID',
  log_time     DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '发生时间',
  remark       VARCHAR(255)    NULL COMMENT '备注',
  PRIMARY KEY (id),
  KEY idx_log_part_time (part_id, log_time),
  KEY idx_log_wh_time (warehouse_id, log_time),
  KEY idx_log_type_time (change_type, log_time),
  KEY idx_log_biz (biz_type, biz_id),
  CONSTRAINT fk_log_part     FOREIGN KEY (part_id) REFERENCES part (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_log_wh       FOREIGN KEY (warehouse_id) REFERENCES warehouse (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_log_operator FOREIGN KEY (operator_id) REFERENCES sys_user (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_log_change CHECK (change_qty <> 0),
  CONSTRAINT chk_log_before CHECK (before_qty >= 0),
  CONSTRAINT chk_log_after  CHECK (after_qty >= 0),
  CONSTRAINT chk_log_balance CHECK (after_qty = before_qty + change_qty)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='库存流水表';

-- =====================================================================
-- 四、AI 支撑表（选做，结构先建好）
-- =====================================================================

-- 15. AI 调用日志表
CREATE TABLE ai_request_log (
  id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '日志ID',
  scene_code     VARCHAR(32)     NOT NULL COMMENT '场景编码(NL2SQL/slow_moving/ddl_helper)',
  user_id        INT UNSIGNED    NULL COMMENT '调用人ID',
  question       TEXT            NULL COMMENT '用户提问',
  prompt_version VARCHAR(20)     NULL COMMENT '提示词版本',
  model_name     VARCHAR(50)     NULL COMMENT '模型名称',
  response       MEDIUMTEXT      NULL COMMENT '模型返回内容',
  elapsed_ms     INT             NULL COMMENT '耗时(毫秒)',
  token_in       INT             NULL COMMENT '输入Token数',
  token_out      INT             NULL COMMENT '输出Token数',
  status         TINYINT         NOT NULL DEFAULT 1 COMMENT '状态:1成功 0失败',
  created_at     DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '调用时间',
  PRIMARY KEY (id),
  KEY idx_airlog_scene (scene_code, created_at),
  KEY idx_airlog_user (user_id),
  CONSTRAINT fk_airlog_user FOREIGN KEY (user_id) REFERENCES sys_user (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_airlog_status  CHECK (status IN (0,1)),
  CONSTRAINT chk_airlog_elapsed CHECK (elapsed_ms IS NULL OR elapsed_ms >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='AI调用日志表';

-- 16. AI 建议表
CREATE TABLE ai_suggestion (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '建议ID',
  scene_code    VARCHAR(32)     NOT NULL COMMENT '场景编码',
  target_type   VARCHAR(32)     NULL COMMENT '建议对象类型(part/stock...)',
  target_id     BIGINT UNSIGNED NULL COMMENT '建议对象ID',
  suggest_type  VARCHAR(32)     NULL COMMENT '建议类型(调拨/折价/报废)',
  content       JSON            NULL COMMENT '建议内容(JSON)',
  confidence    DECIMAL(5,4)    NULL COMMENT '置信度(0~1)',
  review_status ENUM('待审核','已采纳','已驳回') NOT NULL DEFAULT '待审核' COMMENT '审核状态',
  reviewer_id   INT UNSIGNED    NULL COMMENT '审核人ID',
  review_time   DATETIME        NULL COMMENT '审核时间',
  request_id    BIGINT UNSIGNED NULL COMMENT '关联AI调用日志ID',
  created_at    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (id),
  KEY idx_aisug_status (review_status),
  KEY idx_aisug_target (target_type, target_id),
  KEY idx_aisug_reviewer (reviewer_id),
  KEY idx_aisug_request (request_id),
  CONSTRAINT fk_aisug_reviewer FOREIGN KEY (reviewer_id) REFERENCES sys_user (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_aisug_request  FOREIGN KEY (request_id) REFERENCES ai_request_log (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_aisug_conf CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='AI建议表';

SET FOREIGN_KEY_CHECKS = 1;

-- =====================================================================
-- 建库结果自检：应输出 16
-- =====================================================================
SELECT COUNT(*) AS table_count
FROM information_schema.tables
WHERE table_schema = 'parts_db' AND table_type = 'BASE TABLE';
