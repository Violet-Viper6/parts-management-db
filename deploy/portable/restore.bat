@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
set "ROOT=%CD%"
set "BIN=%ROOT%\runtime\mysql\bin"
set "ROOTPW=parts_root_2026"

echo 可用备份（按时间从新到旧）：
set /a i=0
for /f "delims=" %%F in ('dir /b /o-d "%ROOT%\backup\parts_db-*.sql" 2^>nul') do (
  set /a i+=1
  echo   !i!. %%F
  set "FILE_!i!=%%F"
)
if %i%==0 (
  echo   没有找到备份文件，请先运行 backup.bat
  pause
  exit /b 1
)

set "SEL=%~1"
if "%SEL%"=="" set "SEL=1"
set "CHOSEN=!FILE_%SEL%!"
if "%CHOSEN%"=="" (
  echo 编号无效：%SEL%
  pause
  exit /b 1
)

echo.
echo 即将用 backup\%CHOSEN% 覆盖当前 parts_db，现有数据会丢失。
if /i "%~2"=="/y" goto :DOIT
choice /c YN /n /m "确认恢复？Y=继续，N=取消："
if errorlevel 2 (
  echo 已取消
  pause
  exit /b 0
)

:DOIT
echo 停止应用...
taskkill /f /im app.exe >nul 2>&1

"%BIN%\mysqladmin.exe" -uroot -p%ROOTPW% --protocol=tcp -P 5050 ping >nul 2>&1
if errorlevel 1 (
  echo [错误] 数据库没有在运行，请先运行 start.bat，再回来执行恢复
  pause
  exit /b 1
)

echo 删除旧库...
"%BIN%\mysql.exe" -uroot -p%ROOTPW% --protocol=tcp -P 5050 -e "DROP DATABASE IF EXISTS parts_db;"
if errorlevel 1 (
  echo [错误] 删除旧库失败
  pause
  exit /b 1
)

echo 导入 backup\%CHOSEN% ...
"%BIN%\mysql.exe" -uroot -p%ROOTPW% --protocol=tcp -P 5050 --default-character-set=utf8mb4 < "%ROOT%\backup\%CHOSEN%"
if errorlevel 1 (
  echo [错误] 导入失败
  pause
  exit /b 1
)

echo 恢复后校验...
set "DB_ADMIN_USER=root"
set "DB_ADMIN_PASSWORD=%ROOTPW%"
"%ROOT%\app\app.exe" --verify-db
if errorlevel 1 (
  echo [警告] 恢复完成但校验未全部通过
  pause
  exit /b 1
)
echo.
echo 恢复完成，可以运行 start.bat 继续使用。
pause