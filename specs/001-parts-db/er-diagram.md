# 概念 E-R 图（Mermaid 代码）— 零件管理系统数据库

> 阶段 2 产物 ｜ 对应报告 **3.3 数据库概念结构设计（3.3.1 实体及属性 / 3.3.2 实体间联系 / 3.3.3 全局 E-R 图）**
> 用法：把下面任意一段 ```mermaid 代码复制到 [mermaid.live](https://mermaid.live) 即可出图并导出 PNG/SVG；draw.io（diagrams.net）也支持「排列 → 插入 → 高级 → Mermaid」直接导入。

## 图 1　全局 E-R 图（关系版 —— 建议这张进报告 3.3.3）

> 看「有哪些实体、谁跟谁是什么关系、一对几」。实体用表名（英文），关系标签用中文。

```mermaid
erDiagram
    SYS_ROLE        ||--o{ SYS_USER         : "拥有"
    WAREHOUSE       ||--o{ SYS_USER         : "归属"
    PARTS_CATEGORY  ||--o{ PARTS_CATEGORY   : "上级"
    PARTS_CATEGORY  ||--o{ PART             : "包含"
    WAREHOUSE       ||--o{ PART_STOCK       : "存放"
    PART            ||--o{ PART_STOCK       : "库存"
    SUPPLIER        ||--o{ SUPPLY           : "供应"
    PART            ||--o{ SUPPLY           : "被供应"
    SUPPLIER        ||--o{ PURCHASE_ORDER   : "接单"
    PURCHASE_ORDER  ||--|{ PURCHASE_ITEM    : "包含"
    PART            ||--o{ PURCHASE_ITEM    : "被采购"
    PART            ||--o{ BOM              : "父件"
    PART            ||--o{ BOM              : "子件"
    WAREHOUSE       ||--o{ REQUISITION      : "发料"
    SYS_USER        ||--o{ REQUISITION      : "申请"
    REQUISITION     ||--|{ REQ_ITEM         : "包含"
    PART            ||--o{ REQ_ITEM         : "被领用"
    PART            ||--o{ STOCK_LOG        : "变动"
    WAREHOUSE       ||--o{ STOCK_LOG        : "发生"
    SYS_USER        ||--o{ STOCK_LOG        : "操作"
    SYS_USER        ||--o{ AI_REQUEST_LOG   : "调用"
    AI_REQUEST_LOG  ||--o{ AI_SUGGESTION    : "产生"
    SYS_USER        ||--o{ AI_SUGGESTION    : "审核"
```

**符号含义**：`||--o{` = 左边 1 个对应右边 0~多个（一对多）；`||--|{` = 一对多且至少 1 个（表头必含明细）。

**实体英文名 ↔ 中文名对照**：

| 英文 | 中文 | 英文 | 中文 |
| --- | --- | --- | --- |
| SYS_ROLE | 角色 | PURCHASE_ORDER | 采购单 |
| WAREHOUSE | 仓库 | PURCHASE_ITEM | 采购明细 |
| SYS_USER | 用户 | BOM | 物料清单 |
| PARTS_CATEGORY | 零件类别 | REQUISITION | 领用单 |
| PART | 零件 | REQ_ITEM | 领用明细 |
| PART_STOCK | 零件库存 | STOCK_LOG | 库存流水 |
| SUPPLIER | 供应商 | AI_REQUEST_LOG | AI 调用日志 |
| SUPPLY | 供应关系 | AI_SUGGESTION | AI 建议 |

## 图 2　核心业务实体属性图（带主要字段 —— 画报告 3.3.1 用）

> 只列主要字段（主键 PK / 外键 FK / 唯一 UK），完整字段看 `data-model.md` 第 4 节或 `01_schema.sql`。

```mermaid
erDiagram
    PART {
        int id PK
        varchar part_code UK
        varchar part_name
        int category_id FK
        varchar spec
        varchar unit
        decimal safety_stock
        decimal unit_price
    }
    PARTS_CATEGORY {
        int id PK
        int parent_id FK
        varchar cat_code UK
        varchar cat_name
        tinyint level
    }
    WAREHOUSE {
        int id PK
        varchar wh_code UK
        varchar wh_name
        varchar address
    }
    PART_STOCK {
        bigint id PK
        int warehouse_id FK
        int part_id FK
        decimal quantity
    }
    SUPPLIER {
        int id PK
        varchar supplier_code UK
        varchar supplier_name
        tinyint credit_level
        varchar phone
    }
    SUPPLY {
        int supplier_id PK
        int part_id PK
        date effective_date PK
        decimal supply_price
        int lead_time_days
    }
    PURCHASE_ORDER {
        bigint id PK
        varchar order_no UK
        int supplier_id FK
        enum status
        decimal total_amount
        int created_by FK
    }
    PURCHASE_ITEM {
        bigint id PK
        bigint order_id FK
        int part_id FK
        decimal quantity
        decimal unit_price
        decimal amount
        decimal received_qty
    }
    BOM {
        bigint id PK
        int parent_part_id FK
        int component_part_id FK
        decimal qty
    }
    REQUISITION {
        bigint id PK
        varchar req_no UK
        int warehouse_id FK
        int requester_id FK
        enum status
        int reviewer_id FK
        decimal total_amount
    }
    REQ_ITEM {
        bigint id PK
        bigint requisition_id FK
        int part_id FK
        decimal quantity
        decimal unit_price
        decimal amount
    }
    STOCK_LOG {
        bigint id PK
        int part_id FK
        int warehouse_id FK
        enum change_type
        decimal change_qty
        decimal before_qty
        decimal after_qty
        datetime log_time
    }

    PARTS_CATEGORY ||--o{ PARTS_CATEGORY : "上级"
    PARTS_CATEGORY ||--o{ PART : "包含"
    WAREHOUSE      ||--o{ PART_STOCK : "存放"
    PART           ||--o{ PART_STOCK : "库存"
    SUPPLIER       ||--o{ SUPPLY : "供应"
    PART           ||--o{ SUPPLY : "被供应"
    SUPPLIER       ||--o{ PURCHASE_ORDER : "接单"
    PURCHASE_ORDER ||--|{ PURCHASE_ITEM : "包含"
    PART           ||--o{ PURCHASE_ITEM : "被采购"
    PART           ||--o{ BOM : "父件"
    PART           ||--o{ BOM : "子件"
    WAREHOUSE      ||--o{ REQUISITION : "发料"
    REQUISITION    ||--|{ REQ_ITEM : "包含"
    PART           ||--o{ REQ_ITEM : "被领用"
    PART           ||--o{ STOCK_LOG : "变动"
    WAREHOUSE      ||--o{ STOCK_LOG : "发生"
```

## 小提示

- 图 1 用来讲「整体结构」，图 2 用来讲「每个实体有什么字段」，两张都画，报告 3.3 就齐了。
- 若 mermaid.live 上中文关系标签显示不全，把末尾 `: "中文"` 去掉也行，图照样成立（标签只是辅助说明）。
- 导出 PNG 时选「背景透明 / 白色」，插进 Word 更干净。
