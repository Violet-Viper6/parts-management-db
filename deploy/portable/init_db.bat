@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
set "ROOT=%CD%"
set "MYSQL=%ROOT%\runtime\mysql"
set "BIN=%MYSQL%\bin"
set "DATADIR=%ROOT%\data\mysql"
set "ROOTPW=parts_root_2026"
set "APPPW=app_local_demo"
set "PORT=5050"
set "WESTARTED=0"

echo ============================================================
echo   零件管理系统 · 首次初始化（只需运行一次）
echo   安装目录：%ROOT%
echo ============================================================
echo.

if not exist "%BIN%\mysqld.exe" (
  echo [错误] 找不到 runtime\mysql\bin\mysqld.exe，压缩包可能没解压完整。
  goto :FAIL
)
if not exist "%MYSQL%\my.ini" (
  echo [错误] 找不到 runtime\mysql\my.ini，请确认包解压完整，且路径里不要有中文/特殊字符。
  goto :FAIL
)
if not exist "%ROOT%\logs" mkdir "%ROOT%\logs"
if not exist "%ROOT%\data" mkdir "%ROOT%\data"

if exist "%DATADIR%\mysql" (
  echo [跳过] 检测到已有数据库文件，不再重复初始化。
  goto :WRITE_ENV
)

echo [1/6] 初始化数据目录（约 20-60 秒，请勿关闭窗口）...
pushd "%MYSQL%"
"%BIN%\mysqld.exe" --defaults-file=my.ini --initialize-insecure --datadir="..\..\data\mysql" --log-error="..\..\logs\mysql-init.log"
set "INITRC=%errorlevel%"
popd
if not "%INITRC%"=="0" (
  echo [错误] 初始化失败，请查看 logs\mysql-init.log
  goto :FAIL
)

echo [2/6] 启动临时数据库...
call :START_TEMP
call :WAIT_DB
if errorlevel 1 goto :FAIL

echo [3/6] 设置数据库管理密码...
"%BIN%\mysql.exe" -uroot --protocol=tcp -P %PORT% -e "ALTER USER 'root'@'localhost' IDENTIFIED BY '%ROOTPW%';"
if errorlevel 1 (
  echo [错误] 设置密码失败
  goto :FAIL
)

echo [4/6] 建库建表、视图、触发器、存储过程、授权、演示数据...
for %%F in (01_schema 02_index 03_view 04_trigger 05_procedure 06_grant 07_seed) do (
  echo    执行 sql\%%F.sql
  "%BIN%\mysql.exe" -uroot -p%ROOTPW% --protocol=tcp -P %PORT% --default-character-set=utf8mb4 < "%ROOT%\sql\%%F.sql"
  if errorlevel 1 (
    echo [错误] %%F.sql 执行失败
    goto :FAIL
  )
)

:WRITE_ENV
echo [5/6] 生成应用配置 app\.env ...
> "%ROOT%\app\.env" (
  echo DB_HOST=127.0.0.1
  echo DB_PORT=%PORT%
  echo DB_USER=app_user
  echo DB_PASSWORD=%APPPW%
  echo DB_NAME=parts_db
  echo APP_HOST=127.0.0.1
  echo APP_PORT=5000
)

"%BIN%\mysqladmin.exe" -uroot -p%ROOTPW% --protocol=tcp -P %PORT% ping >nul 2>&1
if errorlevel 1 (
  echo 数据库未运行，启动后再校验...
  call :START_TEMP
  call :WAIT_DB
  if errorlevel 1 goto :FAIL
  set "WESTARTED=1"
)

echo [6/6] 校验数据库对象...
set "DB_ADMIN_USER=root"
set "DB_ADMIN_PASSWORD=%ROOTPW%"
"%ROOT%\app\app.exe" --verify-db
if errorlevel 1 (
  echo.
  echo [警告] 校验未全部通过，请把上面的 FAIL 项截图反馈。
  goto :FAIL
)

if "%WESTARTED%"=="1" (
  echo 关闭临时数据库...
  "%BIN%\mysqladmin.exe" -uroot -p%ROOTPW% --protocol=tcp -P %PORT% shutdown
  ping -n 4 127.0.0.1 >nul
)

echo.
echo ============================================================
echo   初始化完成！下一步：双击 start.bat 启动系统。
echo ============================================================
pause
exit /b 0

:START_TEMP
pushd "%MYSQL%"
start "mysql-init" /min bin\mysqld.exe --defaults-file=my.ini --datadir="..\..\data\mysql" --log-error="..\..\logs\mysql-init.log"
popd
exit /b 0

:WAIT_DB
set /a __n=0
:WAIT_DB_LOOP
"%BIN%\mysqladmin.exe" -uroot -p%ROOTPW% --protocol=tcp -P %PORT% ping >nul 2>&1
if not errorlevel 1 exit /b 0
"%BIN%\mysqladmin.exe" -uroot --protocol=tcp -P %PORT% ping >nul 2>&1
if not errorlevel 1 exit /b 0
set /a __n+=1
if %__n% geq 60 (
  echo [错误] 数据库 60 秒内没有启动，请查看 logs\mysql-init.log
  exit /b 1
)
ping -n 2 127.0.0.1 >nul
goto :WAIT_DB_LOOP

:FAIL
echo.
echo 初始化未完成。请把本窗口内容和 logs 目录一起发给维护者。
pause
exit /b 1