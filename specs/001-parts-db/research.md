# 调研与依据（research.md）— 环境 / 迁移 / 低成本托管

> 阶段 1 产物 ｜ 记录「为什么这么选」的证据和链接，方便你自己回看，也方便答辩被问到时有据可答。
> 调查时间：2026-12。**外部服务和免费额度会变，正式用前请按官方页面再确认一次。**

---

## 1. 免费 / 低成本 MySQL 托管调研（2026-12 现状）

主要依据：Fastero 在 2026-12-01 逐家核对各家定价页的对比文章
（[fastero.com/blog/free-mysql-database](https://fastero.com/blog/free-mysql-database)），
以及各家官方页面。

| 服务 | 免费额度 | 是否需要信用卡 | 关键限制 | 对本项目 |
| --- | --- | --- | --- | --- |
| **TiDB Cloud Starter**（MySQL 兼容） | 5 GiB 行存 + 5 GiB 列存 / 实例，最多 5 个实例 | 否 | 空闲会缩到 0；**不是真 MySQL，不支持存储过程/触发器** | ❌ 报告重点用不了 |
| **Oracle MySQL HeatWave（Always Free）** | 50 GB | 是（身份验证） | **只能从 Oracle 云内网访问**；闲置 30 天可能被回收 | ❌ 公网连不上 |
| **Railway** 免费 | 0.5 GB 卷 + 每月 $1 额度 | 否 | 会休眠；$1 大概只够跑一周 | ⚠️ 勉强 |
| **Clever Cloud DEV** | 10 MB | 否 | 只有 5 个连接、无备份 | ❌ 太小 |
| **freesqldatabase.com** | 从 5 MB 起 | 未注明 | 站点很老，不可靠 | ❌ |
| **Aiven for MySQL** | —— | —— | **2026-11-06 起不再新建，12-21 全部删除** | ❌ 已下线 |
| **PlanetScale** | 无免费 | —— | 最低 $39/月 | ❌ |

**结论：**
- 想要「真 MySQL + 支持存储过程和触发器 + 免费」，在线基本没有省心的。
- TiDB 虽然是「MySQL 兼容」，但**存储过程和触发器支持不全**，正好卡在报告的核心需求上，不能用。
- 所以本项目**以本地便携 MySQL 为主**（0 成本、真 MySQL、功能全）。
- 想在线上留演示入口，现实做法是：本地跑 + 内网穿透（cpolar / ngrok / 花生壳），或租一台学生机（约 10 元/月）。

## 2. 免费云服务器（真 MySQL，自己装）

- **Oracle Cloud Always Free**：长期提供免费 ARM 虚拟机（Ampere A1）和 AMD 小机，可在 Ubuntu 上自己装 MySQL 8.0。
  - 依据：[Oracle Always Free 资源说明](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)。
  - 注意：注册要信用卡做身份验证；有空闲回收风险；要自己会运维 + 配安全组。
- **国内学生机**：阿里云 / 腾讯云「学生优惠」约 ¥9–12/月，带宽小但够答辩演示。
- **判断**：能用，但不是「零成本零运维」。**答辩主场仍建议用本地便携包，云服务器只作备用入口。**

## 3. 本地让 MySQL「零安装」跑起来：便携 ZIP 版

MySQL 官方提供 **ZIP Archive**（免安装压缩版），解压即用，不需要管理员权限。
- 下载页：[dev.mysql.com/downloads/mysql](https://dev.mysql.com/downloads/mysql)（选 Windows x64 的 ZIP Archive）。
  - 官方也提示：从 8.1 起，安装用 MSI 或 ZIP 包（见 [下载说明](https://dev.mysql.com/downloads/installer/)）。
- 首次初始化数据目录：
  ```bat
  mysqld --initialize-insecure --datadir=.\data
  ```
- 启动：
  ```bat
  mysqld --datadir=.\data --port=3306 --console
  ```
- 这样 MySQL 的全部文件都在项目文件夹里，**拷走就能在另一台电脑用**（数据用脚本重建，不直接拷 data 目录）。

## 4. Docker 方案依据

- 官方镜像 `mysql:8.0`，[hub.docker.com/_/mysql](https://hub.docker.com/_/mysql)。一条 `docker run`/`compose up` 即起，环境一致。
- 缺点：Windows 上 Docker Desktop 依赖 WSL2，较重；答辩电脑通常没装。
- 参考实测（同上前文）：`mysql:8.4` 容器启动约 20 秒，空闲占用约 437 MiB 内存——答辩电脑内存要够。

## 5. 后端打包成 exe（答辩机不装 Python）

- **PyInstaller**：[pyinstaller.org](https://pyinstaller.org/)。
- 命令示意：`pyinstaller --onefile --add-data "templates;templates" --add-data "static;static" run.py`
- 产出 `run.exe`，和静态资源一起放进包里，双击即起 Flask 服务。
- 注意：`--add-data` 在 Windows 用分号 `;` 分隔源和目标。

## 6. 规格驱动开发（spec-coding）参考

- 本项目按 GitHub **Spec Kit** 的流程组织（业界叫 Spec-Driven Development，规格驱动开发）：
  先写 `constitution`（章程）→ `specify`（规格）→ `clarify`（澄清）→ `plan`（计划）→ `tasks`（任务）→ `implement`（实现）。
- 依据：[github.com/github/spec-kit](https://github.com/github/spec-kit)。
- 本项目对应关系：`.specify/memory/constitution.md` = 章程；`specs/001-parts-db/spec.md` = 规格；`plan.md` = 计划；后续会有 `tasks.md`。
- 好处：每一步都有文档可查，不会「写着写着跑偏」，也方便你隔几天回来接着做。

## 7. 检索过程备注

- 本次调查时 DeepSeek 搜索接口返回「余额不足（HTTP 402）」，已改用其他搜索引擎完成。这不影响结论；你自己再查时若遇到同样报错，换个搜索源或给接口充值即可。

---
_所有外部链接均为公开来源；免费额度与政策以官方页面为准。_
