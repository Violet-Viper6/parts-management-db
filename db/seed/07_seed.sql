-- =====================================================================
-- 零件管理系统数据库  测试数据脚本  07_seed.sql
-- 适用： MySQL 8.0+ / InnoDB / utf8mb4
-- 说明： 造一套「能演示完整流程」的数据。库存与流水用存储过程生成，
--        保证「账实一致」；单据状态由过程推进。
--        对应报告 4.10 测试数据初始化、2.6 数据规模（演示用缩小样本）。
-- 执行： 在 01~06 之后、用 root（或有建数据权限的账号）执行。
-- 注意： 会先清空 16 张表，只用于初始化/重置演示库。
-- =====================================================================

SET NAMES utf8mb4;
USE parts_db;

-- 清空（按 FK 关闭顺序，TRUNCATE 不触发触发器）
SET FOREIGN_KEY_CHECKS = 0;
TRUNCATE TABLE ai_suggestion;  TRUNCATE TABLE ai_request_log;
TRUNCATE TABLE stock_log;      TRUNCATE TABLE req_item;
TRUNCATE TABLE requisition;    TRUNCATE TABLE bom;
TRUNCATE TABLE purchase_item;  TRUNCATE TABLE purchase_order;
TRUNCATE TABLE supply;         TRUNCATE TABLE supplier;
TRUNCATE TABLE part_stock;     TRUNCATE TABLE part;
TRUNCATE TABLE parts_category; TRUNCATE TABLE sys_user;
TRUNCATE TABLE warehouse;      TRUNCATE TABLE sys_role;
SET FOREIGN_KEY_CHECKS = 1;

-- ---------------- 角色 / 仓库 / 类别 ----------------
INSERT INTO sys_role(role_code, role_name, description) VALUES
('admin','系统管理员','账号权限、编码规则、备份'),
('keeper','库管员','收货入库、发料出库、盘点'),
('buyer','采购员','采购计划、比价、跟单'),
('requester','生产领料人','按工单/设备申请领用'),
('supervisor','仓库主管','审核领用、处理呆滞');

INSERT INTO warehouse(wh_code, wh_name, address, status) VALUES
('WH01','一号库','厂区 A 栋',1),
('WH02','二号库','厂区 B 栋',1),
('WH03','三号库(备用)','厂区 C 栋',0);

INSERT INTO parts_category(cat_code, cat_name, level, parent_id, sort_no) VALUES
('C-FAST','紧固件',1,NULL,1),
('C-ELEC','电气件',1,NULL,2),
('C-FAST-BOLT','螺栓',2,1,1),
('C-FAST-NUT','螺母',2,1,2),
('C-ELEC-RELAY','继电器',2,2,1),
('C-ELEC-WIRE','导线',2,2,2);

-- ---------------- 零件 / 供应商 / 供应价 ----------------
INSERT INTO part(part_code, part_name, category_id, spec, unit, safety_stock, unit_price, status) VALUES
('C-FAST-BOLT-0001','M8×20螺栓',3,'M8×20','个',100,0.50,1),
('C-FAST-BOLT-0002','M10×30螺栓',3,'M10×30','个',100,0.80,1),
('C-FAST-NUT-0001','M8螺母',4,'M8','个',200,0.30,1),
('C-FAST-NUT-0002','M10螺母',4,'M10','个',200,0.45,1),
('C-ELEC-RELAY-0001','继电器12V',5,'12V 10A','个',20,5.00,1),
('C-ELEC-RELAY-0002','继电器24V',5,'24V 10A','个',20,6.50,1),
('C-ELEC-WIRE-0001','1.5mm²导线',6,'1.5mm²','米',500,1.20,1),
('C-FAST-BOLT-0003','M6×15螺栓',3,'M6×15','个',120,0.40,1),
('C-FAST-NUT-0003','M6螺母',4,'M6','个',150,0.25,1),
('C-ELEC-WIRE-0002','2.5mm²导线',6,'2.5mm²','米',400,1.80,1),
('C-ELEC-RELAY-0003','固态继电器',5,'SSR-25A','个',25,18.00,1),
('C-FAST-BOLT-0004','M12×50螺栓',3,'M12×50','个',100,1.50,1);

INSERT INTO supplier(supplier_code, supplier_name, contact_person, phone, credit_level, status) VALUES
('S001','华强五金','王经理','13800000001',4,1),
('S002','恒信机电','李经理','13800000002',3,1),
('S003','联合电气','赵经理','13800000003',5,1),
('S004','众达紧固件','孙经理','13800000004',4,1);

-- 供应价（含同一供应商同一零件的两个版本，演示比价/版本化）
INSERT INTO supply(supplier_id, part_id, effective_date, supply_price, lead_time_days, min_order_qty) VALUES
(1,1,'2025-06-01',0.55,3,100),
(1,1,'2026-01-01',0.50,3,100),
(2,1,'2026-01-01',0.45,5,200),
(1,2,'2026-01-01',0.80,3,100),
(4,3,'2026-01-01',0.28,2,500),
(4,4,'2026-01-01',0.44,2,500),
(3,5,'2026-01-01',5.00,7,50),
(3,6,'2026-01-01',6.40,7,50),
(3,7,'2026-01-01',1.15,10,1000),
(2,8,'2026-01-01',0.40,4,200),
(4,9,'2026-01-01',0.25,2,500),
(3,10,'2026-01-01',1.75,10,500),
(3,11,'2026-01-01',17.50,15,20),
(1,12,'2026-01-01',1.45,5,100);

-- ---------------- 用户 ----------------
-- 演示口令统一为 123456；哈希用 PBKDF2-HMAC-SHA256（加盐，每用户独立盐），
-- 与 server/security.py 的 verify_password 对应（应用侧实现，不依赖 MySQL 函数）。
INSERT INTO sys_user(username, password_hash, real_name, role_id, warehouse_id, status) VALUES
('admin','pbkdf2_sha256$120000$590889b7890b5fb7ccc984c5256a53e3$15ea1f7782486815f9e1fd2f58eef98d8e07de069d6afcc45a3f0757e7a9d3fa','管理员',1,NULL,1),
('keeper1','pbkdf2_sha256$120000$1443fed16d62c51e25440ede768b4fe3$91a1f00c18a2a144cb0ad86604b5834d667177976ca3e8da9ed1a29973b58c3b','库管A',2,NULL,1),
('keeper2','pbkdf2_sha256$120000$dd6870a1d16e01db96184620deb882ba$f1b230ec49a1568b8a8d96023cc6f4b893bbb05088ab01a8dd178e8170422dea','库管B',2,NULL,1),
('buyer1','pbkdf2_sha256$120000$818a77f1064e29f5ff51c27a5cee941d$08c48b493598e33351807c6ddc9e29fe9177357820cca72409041638c4d228be','采购A',3,NULL,1),
('req1','pbkdf2_sha256$120000$3667d22476578bceee872ffaf2d55952$39c195f57c92e9d68dc2b4cf01212d87908d1492e5fb047c730fb411eff7f346','领料A',4,1,1),
('sup1','pbkdf2_sha256$120000$89fffad93052f25f54bb5052f3a221a6$7a6659283206023b828df83d73b03e156b01959df04cf592fac5307dd06f8381','主管',5,NULL,1);

-- 仓库负责库管员：keeper1 负责一号库 + 三号库（演示"一人多仓"），keeper2 负责二号库
UPDATE warehouse SET keeper_id = 2 WHERE id = 1;
UPDATE warehouse SET keeper_id = 2 WHERE id = 3;
UPDATE warehouse SET keeper_id = 3 WHERE id = 2;

-- ---------------- BOM / AI 样例 ----------------
-- 11=固态继电器(成品) 5=继电器12V 6=继电器24V 7=1.5mm²导线 10=2.5mm²导线
-- 11 挂 2 个子件，用来演示"一个成品由多个零件组成"（父件单元格 rowspan 合并）
INSERT INTO bom(parent_part_id, component_part_id, qty) VALUES
(11,5,1.000),(11,10,1.500),(5,7,2.000),(6,7,1.000);

INSERT INTO ai_request_log(scene_code, user_id, question, prompt_version, model_name, response, elapsed_ms, token_in, token_out, status) VALUES
('slow_moving',4,'哪些零件可能呆滞？','v1','demo-model','[{"part":"C-FAST-BOLT-0004","no_move_days":210}]',1200,320,180,1);
INSERT INTO ai_suggestion(scene_code, target_type, target_id, suggest_type, content, confidence, review_status, request_id) VALUES
('slow_moving','part',12,'折价','{"reason":"无动碰>180天且占用金额较高","suggest":"折价处理"}',0.8200,'待审核',1);

-- ---------------- 采购单 + 明细 ----------------
INSERT INTO purchase_order(order_no, supplier_id, status, order_date, expected_date, created_by) VALUES
('PO202601001',1,'已下单','2026-01-05','2026-01-10',4),
('PO202601002',3,'已下单','2026-01-08','2026-01-15',4);

INSERT INTO purchase_item(order_id, part_id, quantity, unit_price) VALUES
(1,1,500,0.50),
(1,2,300,0.80),
(2,5,100,5.00),
(2,7,2000,1.15);

-- ---------------- 领用单 + 明细（先都"待审核"）----------------
INSERT INTO requisition(req_no, warehouse_id, requester_id, work_order_no, equipment_no, status) VALUES
('RQ202601001',1,5,'WO-2026-001','EQ-01','待审核'),
('RQ202601002',1,5,'WO-2026-002','EQ-02','待审核');

INSERT INTO req_item(requisition_id, part_id, quantity, unit_price) VALUES
(1,1,120,0.50),
(1,3,200,0.30),
(2,5,10,5.00),
(2,7,300,1.15);

-- ---------------- 期初库存（直接建 + 写"入库/期初"流水，账实一致）----------------
-- 仓1 期初
INSERT INTO part_stock(warehouse_id, part_id, quantity) VALUES
(1,3,800.00),(1,4,300.00),(1,8,500.00),(1,9,600.00),(1,12,80.00);
INSERT INTO stock_log(part_id, warehouse_id, change_type, change_qty, before_qty, after_qty, biz_type, biz_id, operator_id) VALUES
(3,1,'入库',800.00,0.00,800.00,'opening',NULL,2),
(4,1,'入库',300.00,0.00,300.00,'opening',NULL,2),
(8,1,'入库',500.00,0.00,500.00,'opening',NULL,2),
(9,1,'入库',600.00,0.00,600.00,'opening',NULL,2),
(12,1,'入库',80.00,0.00,80.00,'opening',NULL,2);
-- 仓2 期初
INSERT INTO part_stock(warehouse_id, part_id, quantity) VALUES
(2,6,40.00),(2,10,900.00),(2,11,15.00);
INSERT INTO stock_log(part_id, warehouse_id, change_type, change_qty, before_qty, after_qty, biz_type, biz_id, operator_id) VALUES
(6,2,'入库',40.00,0.00,40.00,'opening',NULL,3),
(10,2,'入库',900.00,0.00,900.00,'opening',NULL,3),
(11,2,'入库',15.00,0.00,15.00,'opening',NULL,3);

-- ---------------- 用存储过程演示业务流转 ----------------
-- 到货入库（PO1 入仓1；PO2 入仓1），过程内部：锁库存 + 加库存 + 写流水 + 推进单据状态
CALL sp_receive_purchase(1,1,1,500.00,2);
CALL sp_receive_purchase(1,2,1,300.00,2);
CALL sp_receive_purchase(2,5,1,100.00,2);
CALL sp_receive_purchase(2,7,1,2000.00,2);

-- 审核发料（RQ2 由主管 6 审核发料；RQ1 保留待审核，演示两种状态）
CALL sp_issue_requisition(2,6);

-- ---------------- 联调自检输出 ----------------
SELECT '====== 单据状态 ======' AS info;
SELECT order_no, status FROM purchase_order ORDER BY id;
SELECT req_no, status FROM requisition ORDER BY id;
SELECT '====== 库存(非零) ======' AS info;
SELECT warehouse_id, part_id, quantity FROM part_stock WHERE quantity > 0 ORDER BY warehouse_id, part_id;
SELECT '====== 流水条数 ======' AS info;
SELECT COUNT(*) AS log_rows FROM stock_log;
