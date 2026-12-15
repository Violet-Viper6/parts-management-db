@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
set "ROOT=%CD%"
set "MYSQL=%ROOT%\runtime\mysql"
set "BIN=%MYSQL%\bin"
set "ROOTPW=parts_root_2026"
set "PORT=5050"
set "APPPORT=5000"

if not exist "%ROOT%\app\.env" (
  echo [错误] 还没有初始化，请先双击 init_db.bat
  pause
  exit /b 1
)

"%BIN%\mysqladmin.exe" -uroot -p%ROOTPW% --protocol=tcp -P %PORT% ping >nul 2>&1
if errorlevel 1 (
  echo 正在启动数据库...
  pushd "%MYSQL%"
  start "mysql" /min bin\mysqld.exe --defaults-file=my.ini --datadir="..\..\data\mysql" --log-error="..\..\logs\mysql-error.log"
  popd
  call :WAIT_DB
  if errorlevel 1 (
    echo [错误] 数据库启动失败，请查看 logs\mysql-error.log
    pause
    exit /b 1
  )
) else (
  echo 数据库已在运行。
)

tasklist /fi "imagename eq app.exe" 2>nul | find /i "app.exe" >nul
if not errorlevel 1 (
  echo 应用已在运行，直接打开浏览器。
  call :OPEN
  exit /b 0
)

echo 正在启动应用...
pushd "%ROOT%\app"
start "App" /min app.exe
popd
call :WAIT_APP
if errorlevel 1 (
  echo [错误] 应用启动超时，请查看任务栏里的 App 窗口报错。
  pause
  exit /b 1
)

call :OPEN
echo.
echo 系统已启动：http://127.0.0.1:%APPPORT%
echo 本窗口可以关闭，服务不会停；要停止请运行 stop.bat
ping -n 4 127.0.0.1 >nul
exit /b 0

:OPEN
rem 优先用 Edge/Chrome：IE 和旧版 Edge 不支持本系统的现代 JS，按钮会点不动
set "BROWSER="
if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" set "BROWSER=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if not defined BROWSER if exist "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" set "BROWSER=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
if not defined BROWSER if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" set "BROWSER=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if not defined BROWSER if exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" set "BROWSER=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if defined BROWSER (
  start "" "%BROWSER%" "http://127.0.0.1:%APPPORT%"
) else (
  echo [提示] 没有找到 Edge/Chrome，改用系统默认浏览器。
  echo        如果页面按钮点不动，请安装 Edge 或 Chrome 后再运行本脚本。
  start "" "http://127.0.0.1:%APPPORT%"
)
exit /b 0

:WAIT_DB
set /a __n=0
:WAIT_DB_LOOP
"%BIN%\mysqladmin.exe" -uroot -p%ROOTPW% --protocol=tcp -P %PORT% ping >nul 2>&1
if not errorlevel 1 exit /b 0
set /a __n+=1
if %__n% geq 60 exit /b 1
ping -n 2 127.0.0.1 >nul
goto :WAIT_DB_LOOP

:WAIT_APP
set /a __m=0
:WAIT_APP_LOOP
curl.exe -s -f -o nul --max-time 2 "http://127.0.0.1:%APPPORT%/api/health" >nul 2>&1
if not errorlevel 1 exit /b 0
set /a __m+=1
if %__m% geq 60 exit /b 1
ping -n 2 127.0.0.1 >nul
goto :WAIT_APP_LOOP