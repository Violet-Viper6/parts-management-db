@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "BIN=%CD%\runtime\mysql\bin"
set "ROOTPW=parts_root_2026"

echo 正在停止应用...
taskkill /f /im app.exe >nul 2>&1
echo 正在停止数据库...
"%BIN%\mysqladmin.exe" -uroot -p%ROOTPW% --protocol=tcp -P 5050 shutdown >nul 2>&1
echo 已停止。
ping -n 3 127.0.0.1 >nul
