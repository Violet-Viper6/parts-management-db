# -*- coding: utf-8 -*-
"""从 information_schema 生成数据字典（报告附录 A）。

用法：.venv\\Scripts\\python.exe server\\tools\\gen_data_dict.py
输出：docs/数据字典.md
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import db  # noqa: E402

TABLES = [
    "warehouse", "parts_category", "part", "part_stock", "supplier", "supply",
    "purchase_order", "purchase_item", "bom", "requisition", "req_item",
    "stock_log", "sys_role", "sys_user", "ai_request_log", "ai_suggestion",
]


def main():
    out = ["# 附录 A  数据字典汇总", "",
           "> 本文件由 `server/tools/gen_data_dict.py` 读 `information_schema` 自动生成，请勿手工编辑。",
           "> 每张表、每个字段的说明都取自数据库里的 COMMENT。", ""]
    for t in TABLES:
        meta = db.query_one(
            """SELECT TABLE_COMMENT AS c FROM information_schema.TABLES
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s""", (t,))
        cols = db.query(
            """SELECT COLUMN_NAME AS name, COLUMN_TYPE AS ctype, IS_NULLABLE AS nullable,
                      COLUMN_DEFAULT AS dflt, COLUMN_KEY AS ckey, EXTRA AS extra,
                      COLUMN_COMMENT AS c
               FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s
               ORDER BY ORDINAL_POSITION""", (t,))
        out.append("## %s %s" % (t, ("（%s）" % meta["c"]) if meta and meta["c"] else ""))
        out.append("")
        out.append("| 字段 | 类型 | 允许空 | 默认值 | 键 | 说明 |")
        out.append("| --- | --- | --- | --- | --- | --- |")
        for c in cols:
            key = "PK" if c["ckey"] == "PRI" else ("UK" if c["ckey"] == "UNI" else
                                                   ("IDX" if c["ckey"] == "MUL" else ""))
            dflt = "" if c["dflt"] is None else str(c["dflt"])
            extra = "（生成列）" if "GENERATED" in (c["extra"] or "").upper() else ""
            out.append("| %s | %s | %s | %s | %s | %s%s |" % (
                c["name"], c["ctype"], "是" if c["nullable"] == "YES" else "否",
                dflt, key, (c["c"] or ""), extra))
        out.append("")
    path = os.path.join(os.path.dirname(HERE), "..", "docs", "数据字典.md")
    path = os.path.abspath(path)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print("已生成 %s（%d 张表）" % (path, len(TABLES)))


if __name__ == "__main__":
    main()
