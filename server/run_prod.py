# -*- coding: utf-8 -*-
"""便携版启动器（阶段 6B）。

两种用法：
    app.exe                 启动 Web 服务（默认 127.0.0.1:5000，waitress 承载）
    app.exe --verify-db     只做数据库对象与数据一致性校验，全部通过退出码 0

为什么不用 app.py 里的 app.run()：
    Flask 自带的是开发服务器，单线程、无超时保护，不适合交付给人用；
    waitress 是纯 Python 的 WSGI 生产服务器，免编译、免额外运行库，最省事。

设计约束：
    1. 打包后（frozen）配置和会话密钥都落在 exe 同级目录，不写临时解包目录，
       否则重启后 session 全失效、.env 改不了。
    2. --verify-db 不依赖 HTTP，直接连库；安装脚本和恢复脚本都复用它。
"""
import os
import sys

# 控制台统一 UTF-8，避免中文在默认 GBK 代码页下变乱码
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

FROZEN = getattr(sys, "frozen", False)
EXE_DIR = os.path.dirname(os.path.abspath(sys.executable)) if FROZEN else os.path.dirname(os.path.abspath(__file__))

# 期望的库对象数量（与 db/schema、db/objects 对齐；改库结构时同步改这里）
EXPECT = {
    "tables": 16,
    "views": 6,
    "triggers": 6,
    "procedures": 4,
    "functions": 1,
    "foreign_keys": 28,
    "checks": 30,
}

# 演示数据（db/seed/07_seed.sql）的最小行数，用于确认种子确实导入
SEED_MIN = {
    "part": 12,
    "requisition": 2,
    "purchase_order": 2,
    "stock_log": 14,
}


def _q(sql, args=None):
    import db
    return db.query(sql, args)


def _one(sql, args=None, default=None):
    import db
    row = db.query_one(sql, args)
    if not row:
        return default
    return list(row.values())[0]


_ADMIN = None


def _count(sql):
    """统计库对象。

    MySQL 的 information_schema.triggers 只对拥有 TRIGGER 权限的账号可见，
    应用账号故意没有该权限（安全设计），所以校验时若给了 DB_ADMIN_USER
    就用 root 再连一条连接；没给则退回应用账号（触发器会显示 0）。
    """
    global _ADMIN
    if os.getenv("DB_ADMIN_USER"):
        import pymysql
        import db
        if _ADMIN is None:
            c = db.conf()
            _ADMIN = pymysql.connect(
                host=c["host"], port=c["port"],
                user=os.getenv("DB_ADMIN_USER"),
                password=os.getenv("DB_ADMIN_PASSWORD", ""),
                database=c["database"],
                charset="utf8mb4",
                cursorclass=pymysql.cursors.DictCursor, autocommit=True,
            )
        with _ADMIN.cursor() as cur:
            cur.execute(sql)
            row = cur.fetchone()
            return list(row.values())[0] if row else 0
    return _one(sql, default=0)


def verify_db(verbose=False):
    """校验库对象齐全 + 数据自洽。返回 (ok, 失败项列表)。"""
    print("=" * 62)
    print(" 零件管理系统 · 数据库校验")
    import db
    c = db.conf()
    print(" 连接：%s:%s/%s  用户=%s" % (c["host"], c["port"], c["database"], c["user"]))
    print(" 服务端版本：%s" % _one("SELECT VERSION()"))
    print("=" * 62)

    fails = []
    got = {
        "tables": _count("""SELECT COUNT(*) FROM information_schema.tables
                          WHERE table_schema=DATABASE() AND table_type='BASE TABLE'"""),
        "views": _count("""SELECT COUNT(*) FROM information_schema.views
                         WHERE table_schema=DATABASE()"""),
        "triggers": _count("""SELECT COUNT(*) FROM information_schema.triggers
                            WHERE trigger_schema=DATABASE()"""),
        "procedures": _count("""SELECT COUNT(*) FROM information_schema.routines
                              WHERE routine_schema=DATABASE() AND routine_type='PROCEDURE'"""),
        "functions": _count("""SELECT COUNT(*) FROM information_schema.routines
                             WHERE routine_schema=DATABASE() AND routine_type='FUNCTION'"""),
        "foreign_keys": _count("""SELECT COUNT(*) FROM information_schema.table_constraints
                                WHERE constraint_schema=DATABASE() AND constraint_type='FOREIGN KEY'"""),
        "checks": _count("""SELECT COUNT(*) FROM information_schema.table_constraints
                          WHERE constraint_schema=DATABASE() AND constraint_type='CHECK'"""),
    }
    print("[1] 库对象（权限来源：%s）" % ("root" if os.getenv("DB_ADMIN_USER") else "app_user"))
    for k, exp in EXPECT.items():
        act = got.get(k, 0)
        ok = act == exp
        print("    %-14s %3d / 期望 %3d  %s" % (k, act, exp, "OK" if ok else "FAIL"))
        if not ok:
            fails.append("%s=%d(期望%d)" % (k, act, exp))

    print("[2] 数据自洽")
    # 库存数量必须等于流水净额（触发器 + 存储过程共同保证，这里做兜底检查）
    try:
        stock_sum = _one("SELECT IFNULL(SUM(quantity),0) FROM part_stock", default=0)
        log_sum = _one("SELECT IFNULL(SUM(change_qty),0) FROM stock_log", default=0)
        ok = abs(float(stock_sum) - float(log_sum)) < 0.005
        print("    库存合计=%s  流水净额=%s  %s" % (stock_sum, log_sum, "OK" if ok else "FAIL"))
        if not ok:
            fails.append("库存与流水不平(%.2f vs %.2f)" % (float(stock_sum), float(log_sum)))
    except Exception as e:
        print("    库存校验异常：%s" % e)
        fails.append("库存校验异常")

    for tbl, minimum in SEED_MIN.items():
        try:
            n = _one("SELECT COUNT(*) FROM `%s`" % tbl, default=0)
            ok = n >= minimum
            print("    %-16s 行数=%s  最低要求=%s  %s" % (tbl, n, minimum, "OK" if ok else "FAIL"))
            if not ok:
                fails.append("%s 行数 %s < %s" % (tbl, n, minimum))
        except Exception as e:
            print("    %-16s 读取失败：%s" % (tbl, e))
            fails.append("%s 读取失败" % tbl)

    print("[3] 只读视图")
    try:
        n = _one("SELECT COUNT(*) FROM v_part_stock", default=0)
        print("    v_part_stock 可查询，行数=%s  OK" % n)
    except Exception as e:
        print("    v_part_stock 查询失败：%s" % e)
        fails.append("视图不可用")

    print("=" * 62)
    if fails:
        print(" 结果：FAIL（%d 项）" % len(fails))
        for f in fails:
            print("   - " + f)
        print("=" * 62)
        return False, fails
    print(" 结果：PASS（16 表 / 6 视图 / 6 触发器 / 4 过程 / 1 函数 / 28 外键 / 30 检查）")
    print("=" * 62)
    return True, []


def main():
    args = sys.argv[1:]
    if "--verify-db" in args:
        try:
            ok, _ = verify_db(verbose="-v" in args or "--verbose" in args)
        except Exception as e:
            print("校验无法执行：%s" % e)
            return 2
        return 0 if ok else 1

    host = os.getenv("APP_HOST", "127.0.0.1")
    port = int(os.getenv("APP_PORT", "5000"))
    for a in args:
        if a.startswith("--host="):
            host = a.split("=", 1)[1]
        elif a.startswith("--port="):
            port = int(a.split("=", 1)[1])

    # 让相对路径（模板、静态、.env）以 exe 所在目录为准
    os.chdir(EXE_DIR)
    import app as webapp
    from waitress import serve

    print("=" * 62)
    print(" 零件管理系统 v1.0")
    print(" 访问地址： http://%s:%d" % (host, port))
    print(" 停止服务： 关闭本窗口，或运行 stop.bat")
    print("=" * 62)
    serve(webapp.app, host=host, port=port, threads=8, ident="parts-system")


if __name__ == "__main__":
    sys.exit(main())
