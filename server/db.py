# -*- coding: utf-8 -*-
"""数据库访问层：PyMySQL + 手写 SQL，不引入 ORM。

连接参数全部来自环境变量 / server/.env（见 .env.example），
换电脑只改配置，不动代码（对应 plan.md 2.7）。
"""
import os
import sys
from contextlib import contextmanager

import pymysql
from pymysql.cursors import DictCursor

# ---------------------------------------------------------------- 配置
DEFAULTS = {
    "DB_HOST": "127.0.0.1",
    "DB_PORT": "5050",          # 便携版固定 5050，避开本机 3306
    "DB_USER": "parts_app",
    "DB_PASSWORD": "",
    "DB_NAME": "parts_db",
}


def _config_dirs():
    """.env 可能出现的目录，按优先级：源码目录 -> exe 同级（便携版）-> 当前目录。"""
    here = os.path.dirname(os.path.abspath(__file__))
    dirs = [here]
    if getattr(sys, "frozen", False):
        dirs.append(os.path.dirname(os.path.abspath(sys.executable)))
    dirs.append(os.getcwd())
    seen = []
    for d in dirs:
        if d and d not in seen:
            seen.append(d)
    return seen


def _load_dotenv():
    """极简 .env 读取，避免额外依赖 python-dotenv。先读到的优先（setdefault）。"""
    for here in _config_dirs():
        for name in (".env", "env"):
            path = os.path.join(here, name)
            if not os.path.isfile(path):
                continue
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


def conf():
    return {
        "host": os.getenv("DB_HOST", DEFAULTS["DB_HOST"]),
        "port": int(os.getenv("DB_PORT", DEFAULTS["DB_PORT"])),
        "user": os.getenv("DB_USER", DEFAULTS["DB_USER"]),
        "password": os.getenv("DB_PASSWORD", DEFAULTS["DB_PASSWORD"]),
        "database": os.getenv("DB_NAME", DEFAULTS["DB_NAME"]),
        "charset": "utf8mb4",
    }


@contextmanager
def connection(dict_rows=True):
    cur_class = DictCursor if dict_rows else pymysql.cursors.Cursor
    c = pymysql.connect(**conf(), cursorclass=cur_class, autocommit=True)
    try:
        yield c
    finally:
        c.close()


# ---------------------------------------------------------------- 读
def query(sql, args=None):
    with connection() as c, c.cursor() as cur:
        cur.execute(sql, args or ())
        return cur.fetchall()


def query_one(sql, args=None):
    rows = query(sql, args)
    return rows[0] if rows else None


def scalar(sql, args=None, default=0):
    row = query_one(sql, args)
    if not row:
        return default
    return list(row.values())[0] if row else default


# ---------------------------------------------------------------- 写
def execute(sql, args=None):
    with connection() as c, c.cursor() as cur:
        return cur.execute(sql, args or ())


@contextmanager
def transaction():
    """多语句事务（建单 = 主表 + 明细），失败整体回滚。

    注意：query/execute 走的是 autocommit 连接，只适合单条语句；
    需要「要么全成、要么全不成」时用这个。
    """
    c = pymysql.connect(**conf(), cursorclass=DictCursor, autocommit=False)
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def call_proc(name, args):
    """调用存储过程，返回第一个结果集（没有则 None）。事务由过程内部管理。"""
    with connection() as c, c.cursor() as cur:
        cur.callproc(name, args)
        try:
            return cur.fetchall()
        except Exception:
            return None
