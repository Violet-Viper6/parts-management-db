# -*- coding: utf-8 -*-
"""阶段 6A：重型报表/仪表盘请求压测（低并发观察瓶颈）。"""
from locust import HttpUser, between, task

BASE_LOGIN = {"username": "admin", "password": "123456"}


class HeavyReportUser(HttpUser):
    wait_time = between(0.5, 1.5)

    def on_start(self):
        r = self.client.post("/api/login", json=BASE_LOGIN, timeout=30)
        if r.status_code != 200:
            raise RuntimeError(f"login failed: {r.status_code} {r.text[:200]}")

    @task(2)
    def dashboard(self):
        self.client.get("/api/dashboard/summary", name="/api/dashboard/summary", timeout=180)

    @task(2)
    def slow_alerts(self):
        self.client.get("/api/stock/alerts?type=slow&days=90",
                        name="/api/stock/alerts?type=slow", timeout=180)

    @task(1)
    def stock_value(self):
        self.client.get("/api/reports/stock-value", name="/api/reports/stock-value", timeout=180)

    @task(1)
    def consumption(self):
        self.client.get("/api/reports/consumption?ym=2026-11",
                        name="/api/reports/consumption", timeout=180)
