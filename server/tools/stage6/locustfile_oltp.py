# -*- coding: utf-8 -*-
"""阶段 6A：普通读请求压测（不含重型报表页）。

默认每个虚拟用户先登录；如果设置 LOCUST_PREAUTH_COOKIE，
则复用外部取得的 admin session cookie，仅压读接口（隔离登录风暴）。
"""
import os

from locust import HttpUser, between, task

BASE_LOGIN = {"username": "admin", "password": "123456"}


class OltpReadUser(HttpUser):
    wait_time = between(0.2, 0.8)

    def on_start(self):
        preauth = os.getenv("LOCUST_PREAUTH_COOKIE", "").strip()
        if preauth:
            self.client.headers.update({"Cookie": f"session={preauth}"})
            r = self.client.get("/api/me", name="/api/me", timeout=30)
            if r.status_code != 200:
                raise RuntimeError(f"preauth cookie rejected: {r.status_code} {r.text[:200]}")
            return
        r = self.client.post("/api/login", json=BASE_LOGIN, timeout=30)
        if r.status_code != 200:
            raise RuntimeError(f"login failed: {r.status_code} {r.text[:200]}")

    @task(2)
    def parts(self):
        self.client.get("/api/parts?keyword=P00012", name="/api/parts", timeout=60)

    @task(3)
    def stock(self):
        self.client.get("/api/stock?warehouse_id=2", name="/api/stock", timeout=60)

    @task(2)
    def purchases(self):
        self.client.get("/api/purchases", name="/api/purchases", timeout=60)

    @task(1)
    def requisitions(self):
        self.client.get("/api/requisitions", name="/api/requisitions", timeout=60)

    @task(2)
    def supplies(self):
        self.client.get("/api/supplies?keyword=P00012", name="/api/supplies", timeout=60)

    @task(1)
    def suppliers(self):
        self.client.get("/api/suppliers", name="/api/suppliers", timeout=60)

    @task(2)
    def low_stock(self):
        self.client.get("/api/stock/alerts?type=low", name="/api/stock/alerts?type=low", timeout=60)

    @task(1)
    def latest_quotes(self):
        self.client.get("/api/supplies/quotes?supplier_id=5", name="/api/supplies/quotes", timeout=60)

    @task(1)
    def categories(self):
        self.client.get("/api/categories", name="/api/categories", timeout=60)
