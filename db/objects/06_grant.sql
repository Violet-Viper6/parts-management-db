-- =====================================================================
-- 零件管理系统数据库  权限脚本  06_grant.sql
-- 适用： MySQL 8.0+ / InnoDB / utf8mb4
-- 说明： 应用不直连 root；建「应用账号」和「AI 只读账号」，按最小权限授权。
--        应用对 part_stock / stock_log 只读，改动必须走存储过程（SQL SECURITY DEFINER）。
--        对应报告 4.1 数据库与用户创建、4.9 权限与安全设计、2.3 安全性。
-- 执行： 在 01~05 之后执行（需要 root 或有 CREATE USER/GRANT 权限的账号）。
-- 提醒： 以下为本机演示口令，正式部署请改成自己的强口令，并把应用侧口令放 .env（不入 Git）。
-- =====================================================================

SET NAMES utf8mb4;
USE parts_db;

-- 1) 应用账号（非 root）
CREATE USER IF NOT EXISTS 'app_user'@'localhost' IDENTIFIED BY 'app_local_demo';
ALTER USER 'app_user'@'localhost' IDENTIFIED BY 'app_local_demo';

-- 2) AI 只读账号
CREATE USER IF NOT EXISTS 'ai_readonly'@'localhost' IDENTIFIED BY 'ai_local_demo';
ALTER USER 'ai_readonly'@'localhost' IDENTIFIED BY 'ai_local_demo';

-- 3) 应用账号：可读整个库
GRANT SELECT ON parts_db.* TO 'app_user'@'localhost';

-- 4) 应用账号：主数据与单据可增删改
GRANT INSERT, UPDATE, DELETE ON parts_db.warehouse      TO 'app_user'@'localhost';
GRANT INSERT, UPDATE, DELETE ON parts_db.parts_category TO 'app_user'@'localhost';
GRANT INSERT, UPDATE, DELETE ON parts_db.part           TO 'app_user'@'localhost';
GRANT INSERT, UPDATE, DELETE ON parts_db.supplier       TO 'app_user'@'localhost';
GRANT INSERT, UPDATE, DELETE ON parts_db.supply         TO 'app_user'@'localhost';
GRANT INSERT, UPDATE, DELETE ON parts_db.purchase_order TO 'app_user'@'localhost';
GRANT INSERT, UPDATE, DELETE ON parts_db.purchase_item  TO 'app_user'@'localhost';
GRANT INSERT, UPDATE, DELETE ON parts_db.requisition    TO 'app_user'@'localhost';
GRANT INSERT, UPDATE, DELETE ON parts_db.req_item       TO 'app_user'@'localhost';
GRANT INSERT, UPDATE, DELETE ON parts_db.bom            TO 'app_user'@'localhost';
GRANT INSERT, UPDATE, DELETE ON parts_db.sys_role       TO 'app_user'@'localhost';
GRANT INSERT, UPDATE, DELETE ON parts_db.sys_user       TO 'app_user'@'localhost';
GRANT INSERT, UPDATE, DELETE ON parts_db.ai_request_log TO 'app_user'@'localhost';
GRANT INSERT, UPDATE, DELETE ON parts_db.ai_suggestion  TO 'app_user'@'localhost';

-- 5) 应用账号：可执行存储过程/函数（库存与流水的改动只能通过它们）
GRANT EXECUTE ON parts_db.* TO 'app_user'@'localhost';

-- 注意：part_stock、stock_log 未授予应用 INSERT/UPDATE/DELETE。
--       这样「库存变动必写流水、流水只增不改」由存储过程 + 触发器共同保证。

-- 6) AI 只读账号：只能查只读视图，物理上无法改任何业务数据
GRANT SELECT ON parts_db.v_ai_stock_overview TO 'ai_readonly'@'localhost';

FLUSH PRIVILEGES;
