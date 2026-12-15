@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
set "ROOT=%CD%"
set "BIN=%ROOT%\runtime\mysql\bin"
set "ROOTPW=parts_root_2026"

"%BIN%\mysqladmin.exe" -uroot -p%ROOTPW% --protocol=tcp -P 5050 ping >nul 2>&1
if errorlevel 1 (
  echo [错误] 数据库没有在运行，请先运行 start.bat
  pause
  exit /b 1
)

for /f %%I in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "STAMP=%%I"
set "OUT=%ROOT%\backup\parts_db-%STAMP%.sql"

echo 正在备份数据库到：
echo   %OUT%
"%BIN%\mysqldump.exe" -uroot -p%ROOTPW% --protocol=tcp -P 5050 --set-gtid-purged=OFF --routines --events --triggers --databases parts_db --default-character-set=utf8mb4 --result-file="%OUT%"
if errorlevel 1 (
  echo [错误] 备份失败
  pause
  exit /b 1
)
echo.
for %%A in ("%OUT%") do echo 备份完成：%%~nxA（%%~zA 字节）
pause
