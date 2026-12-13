# -*- coding: utf-8 -*-
"""密码哈希与角色权限。

- 密码：PBKDF2-HMAC-SHA256 + 每用户随机盐（标准库实现，不增加部署依赖）
  存储格式：pbkdf2_sha256$<迭代次数>$<salt hex>$<hash hex>
- 权限：与数据库 sys_role.role_code 一一对应，服务端和前端共用一张表
"""
import hashlib
import hmac
import os

ITERATIONS = 120_000

# 6 个业务模块（对应前端 6 个导航球）
MODULES = ["dashboard", "master", "purchase", "requisition", "stock", "report"]

# 角色 -> 可见模块（对应报告 2.1 表 2-1）
ROLE_MODULES = {
    "admin":      MODULES,                                            # 系统管理员
    "supervisor": ["dashboard", "master", "requisition", "stock", "report"],   # 仓库主管
    "keeper":     ["dashboard", "master", "purchase", "requisition", "stock"], # 库管员
    "buyer":      ["dashboard", "master", "purchase", "report"],       # 采购员
    "requester":  ["dashboard", "requisition", "stock"],               # 生产领料人
}

# 写权限（比"能看"更细一层）
WRITE_PERMS = {
    "master.write":       {"admin"},
    "supply.write":       {"admin", "buyer"},  # 只开放供应价，不放开其他主数据
    "purchase.receive":   {"admin", "keeper", "buyer"},
    "purchase.create":    {"admin", "buyer"},
    "requisition.approve": {"admin", "supervisor"},
    "requisition.create":  {"admin", "keeper", "requester"},
    "stock.check":        {"admin", "keeper"},
}

# 数据可见权限（不是写权限）；由后端返回给页面驱动显隐。
DATA_PERMS = {
    "stock_log.read": {"admin", "supervisor", "keeper"},
}

# 数据范围（写进欢迎页，也是应用层 WHERE 的依据）
ROLE_SCOPE = {
    "admin":      "全部仓库",
    "supervisor": "全部仓库",
    "keeper":     "本人负责的仓库（可多个）",
    "buyer":      "全部供应商",
    "requester":  "本人单据",
}

ROLE_LABEL = {
    "admin":      ("系统管理员", "ADMINISTRATOR"),
    "supervisor": ("仓库主管",   "SUPERVISOR"),
    "keeper":     ("库管员",     "WAREHOUSE KEEPER"),
    "buyer":      ("采购员",     "PURCHASER"),
    "requester":  ("生产领料人", "REQUISITIONER"),
}


def hash_password(password, salt=None, iterations=ITERATIONS):
    salt = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256$%d$%s$%s" % (iterations, salt.hex(), dk.hex())


def verify_password(password, stored):
    if not stored or not isinstance(stored, str):
        return False
    try:
        algo, it, salt_hex, digest = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                 bytes.fromhex(salt_hex), int(it))
        return hmac.compare_digest(dk.hex(), digest)
    except Exception:
        return False


def modules_of(role_code):
    return ROLE_MODULES.get(role_code, [])


def has_perm(perm, role_code):
    """统一功能/数据权限入口；模块可见性仍由 modules_of 单独判断。"""
    roles = WRITE_PERMS.get(perm)
    if roles is None:
        roles = DATA_PERMS.get(perm, set())
    return role_code in roles


def can_write(perm, role_code):
    """兼容旧调用名；新代码优先用 has_perm。"""
    return has_perm(perm, role_code)


def capabilities_of(role_code):
    """返回给前端的全部动作权限，包括 supply.write / stock_log.read。"""
    all_perms = set(WRITE_PERMS) | set(DATA_PERMS)
    return sorted(p for p in all_perms if has_perm(p, role_code))


def labels(role_code):
    return ROLE_LABEL.get(role_code, (role_code, role_code.upper()))
