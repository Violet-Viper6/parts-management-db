# 零件管理系统数据库（课程实践项目）

> 课程：数据库原理与应用 ｜ 题目：零件管理系统数据库
> 目标：3 周内做出「可演示的数据库系统 + 实践报告」，并参加答辩。

本项目按 **规格驱动开发（spec-coding / Spec-Driven Development）** 组织：先把「要做什么」写成规格（spec），再把「怎么做」写成计划（plan），确认后再拆任务、写代码。**任何代码都必须在对应文档确认之后才动手。**

## 当前进度

| 阶段 | 内容 | 状态 |
| --- | --- | --- |
| 阶段 1 · 规划 | 了解需求、定架构方向、定环境/迁移方案 | ✅ 完成（2026-12-03 定稿） |
| 阶段 2 · 设计 | 概念 E-R、逻辑模型与规范化、物理设计、建库脚本 | ✅ 完成（实跑验证通过） |
| 阶段 3 · 数据库对象 | 约束/索引/视图/触发器/存储过程/事务/权限 | ✅ 完成（4.4–4.10，联调通过） |
| 阶段 4 · 应用最小闭环 | 登录、基础数据、领用发料、采购入库、报表 + 导航内 AI 预留口 / 退出登录 | ✅ 完成（逐句验收 88 项通过 / 14 项待执行或预留；接口 91 项 + 界面 89 项 + 链路 16 项 + 五角色权限 24 项自检全通过） |
| 阶段 5 · AI | 自然语言查询、呆滞库存建议 | ❌ **移出排期**（2026-12-10）：属于开发与答辩结束后才考虑的扩展，只保留表结构与只读视图 |
| 阶段 6 · 测试与交付 | 测试、报告、答辩彩排、迁移演练 | 🟨 **6A 已完成**（全量回归/备份恢复/百万行性能/截图，见 `docs/阶段6A-测试记录.md`）；**6B 便携包已产出并通过本机实测**（`docs/阶段6B-部署包说明.md`，VM 演练待执行）；6C 报告、6D 彩排未开始 |

## 目录结构

```
零件管理系统数据库/
├─ README.md                     ← 本文件
├─ .specify/
│  └─ memory/constitution.md     ← 项目章程（开发规则 / 记忆驱动，每次开工先读）
├─ specs/001-parts-db/
│  ├─ spec.md                    ← 需求规格（要做什么，忠实于报告第 1–2 章）
│  ├─ plan.md                    ← 技术方案与环境迁移方案（怎么做）
│  ├─ data-model.md              ← 逻辑模型 / 规范化 / 报告 4.2 表号对应
│  ├─ er-diagram.md              ← E-R 图（Mermaid）
│  ├─ ui-plan.md                 ← 页面清单 + 接口契约（前后端共同遵守）
│  ├─ stage3-validation.md       ← 阶段 3 验证记录
│  └─ stage4-validation.md       ← 阶段 4 验证记录（接口 / 界面 / 链路）
├─ docs/                         ← 报告模板、决策记录、逐句验收矩阵、提示词分歧复盘、数据字典
├─ db/                           ← 数据库脚本
│  ├─ schema/01_schema.sql       ← 建表（16 表 + 约束）
│  ├─ objects/02~06_*.sql        ← 索引 / 视图 / 触发器 / 存储过程 / 权限
│  └─ seed/07_seed.sql           ← 演示数据（可反复重置，账实一致）
├─ server/                       ← 后端（Flask + PyMySQL + Jinja2 薄壳）
│  ├─ app.py / db.py / security.py
│  ├─ templates/                 ← login.html / app.html
│  ├─ static/                    ← css / js（panels.js 负责面板取数）
│  └─ tools/                     ← 自检脚本（acceptance / smoke_test / ui_check / ui_flow / shots / gen_data_dict）
└─ prototype/                    ← 界面原型与截图（shots-stage4/ 为阶段 4 截图；switch-demo.html 为分段切换组件独立演示页）
```

## 怎么跑起来（本机开发）

1. 建虚拟环境并装两个依赖：
   ```
   python -m venv .venv
   .venv\Scripts\python.exe -m pip install flask pymysql
   ```
2. 准备数据库（任选其一）：
   - 已装 MySQL：按 `01→07` 顺序执行 `db/` 下脚本（`06_grant.sql` 用 root 跑）。
   - 便携版：见 `specs/001-parts-db/plan.md` §2.3 / §2.7。
3. 配 `server/.env`（不进 Git）：
   ```
   DB_HOST=127.0.0.1
   DB_PORT=3311
   DB_USER=app_user
   DB_PASSWORD=app_local_demo
   DB_NAME=parts_db
   ```
4. 启动：`cd server` → `..\.venv\Scripts\python.exe app.py` → 打开 <http://127.0.0.1:5000>。
5. 演示账号（口令均为 `123456`）：`admin`（管理员）、`keeper1`（库管）、`buyer1`（采购）、`req1`（领料）、`sup1`（主管）。
6. 想复位演示数据：重跑 `db/seed/07_seed.sql`（会清空 16 张表再灌数据）。

## 自检脚本（阶段 4 起）

```
.venv\Scripts\python.exe server\tools\acceptance.py   # 模板逐句验收：88 项通过，14 项待执行/预留
.venv\Scripts\python.exe server\tools\permission_check.py # 五角色权限与流水：24 项
.venv\Scripts\python.exe server\tools\smoke_test.py   # 接口链路：91 项（先备份，跑后复位种子数据）
.venv\Scripts\python.exe server\tools\ui_check.py     # 界面渲染：89 项（需 Playwright + 本机 Edge；先复位种子）
.venv\Scripts\python.exe server\tools\ui_flow.py      # 界面操作链路：16 项（跑后复位种子）
.venv\Scripts\python.exe server\tools\gen_data_dict.py # 从 COMMENT 生成 docs/数据字典.md
.venv\Scripts\python.exe server\tools\shots.py        # 逐面板截图到 prototype/shots-stage4/
```

## 阶段 6A 测试脚本

`server/tools/stage6/` 里的脚本只允许操作 `parts_*` 隔离库，不碰 `parts_db`：

```
server\tools\stage6\rebuild_db.py        # 按 01→07 重建隔离库
server\tools\stage6\run_regression.py   # 五套全量回归（每套前重置 seed）
server\tools\stage6\backup_restore.py   # 备份 parts_db 到新库并逐表核对
server\tools\stage6\gen_perf_data.py    # 生成百万级性能数据（TSV + LOAD DATA）
server\tools\stage6\perf_bench.py       # EXPLAIN ANALYZE / P95 / 索引对比
server\tools\stage6\slow_lock.py        # 慢查询日志 + 行锁等待
server\tools\stage6\shots_stage6.py     # 阶段 6 网页截图
```

测试命令、隔离库和已知未达标项见 `docs/阶段6A-测试记录.md`。

## 阶段 6B 便携部署包

```
deploy\build_package.ps1     # 一键构建：下载官方 MySQL ZIP → 裁剪 → PyInstaller → 组装 → 压 zip
deploy\portable\             # 包内脚本源文件（init_db/start/stop/backup/restore/my.ini/部署说明）
release\零件管理系统-便携版-v1.0.zip   # 交付物（不进 Git，见 .gitignore）
```

构建、实测数据、已知限制见 `docs/阶段6B-部署包说明.md`；VM 验收清单见 `docs/stage6b/vm-checklist.md`。

## 怎么读这套文档

1. 先读 `specs/001-parts-db/spec.md`，确认需求范围。
2. 再读 `docs/需求逐句验收矩阵.md`：每条需求的操作步骤、预期结果、证据和当前状态；这是“是否完成”的最终核对入口。
3. 再读 `specs/001-parts-db/plan.md`，确认技术方向和「换电脑/答辩现场怎么跑起来」的方案。
4. 改功能先改 `ui-plan.md` 的接口契约与矩阵验收条件，再动代码；提示词分歧教训见 `docs/开发过程提示词分歧复盘.md`。
5. P0/P1 的审计结果与 Q1～Q8 最终决定见 `docs/P0P1逻辑审计与待决策.md`；不要把模板里明确不做的扩展写成已完成。
6. 阶段 6A 的回归、备份恢复、性能原始数据与截图见 `docs/阶段6A-测试记录.md`；报告 7.4 只能按实测结果写，不能写成“全部达标”。
7. 阶段 6B 的便携包构建、本机实测数据与已知限制见 `docs/阶段6B-部署包说明.md`；报告第 8 章按它写，VM 演练结果待回填。

## 报告写作约束（重要）

报告只写模板**已有**的章节（1–11 章），只补 **数据库系统部分**和模板里已经列出的空小节（唯一已批准例外：5.3.3「到货入库」）。**不新增前端章节，不写与数据库无关的设计解释。** 界面只在 5.6 放截图。详见项目章程第 4 条。
