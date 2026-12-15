# 阶段 6B 便携包构建脚本（在开发机上运行）
#
# 作用：把「官方 MySQL 8.0.40 绿色版 + PyInstaller 打包的 app.exe + bat 脚本」
#       组装成可直接拷到别的电脑运行的绿色包，并压成 zip。
#
# 前置：
#   1) F:\code\vb微项目\零件管理系统数据库\.venv-build 已装 flask/waitress/pymysql/pyinstaller
#   2) 联网可下载 mysql-8.0.40-winx64.zip（约 232MB）
#
# 用法：
#   pwsh -File deploy/build_package.ps1
#   pwsh -File deploy/build_package.ps1 -SkipDownload    # 复用已下好的 zip

param(
    [string]$DownloadDir = "C:\temp\parts_pkg\downloads",
    [string]$BuildDir    = "C:\temp\parts_pkg\build",
    [string]$PkgRoot     = "C:\temp\parts_pkg\pkg",
    [string]$OutDir      = "",
    [switch]$SkipDownload
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
if (-not $OutDir) { $OutDir = Join-Path $repo "release" }
$pkg = Join-Path $PkgRoot "PartsSystemPortable"
$mysqlZip = Join-Path $DownloadDir "mysql-8.0.40-winx64.zip"
$mysqlUrl = "https://cdn.mysql.com//archives/mysql-8.0/mysql-8.0.40-winx64.zip"

New-Item -ItemType Directory -Force -Path $DownloadDir, $BuildDir, $PkgRoot, $OutDir | Out-Null

# 1) 下载官方绿色版
if (-not (Test-Path $mysqlZip)) {
    if ($SkipDownload) { throw "缺少 $mysqlZip，且指定了 -SkipDownload" }
    Write-Host "[1/6] 下载 MySQL 8.0.40 ZIP ..."
    curl.exe -L --retry 5 --retry-delay 3 -o $mysqlZip $mysqlUrl
}
$size = (Get-Item $mysqlZip).Length
if ($size -lt 200MB) { throw "MySQL ZIP 不完整（$size 字节）" }

# 2) 解压 + 裁剪（去掉 pdb/docs/include/mecab 与多余工具）
Write-Host "[2/6] 解压并裁剪 MySQL ..."
$ex = Join-Path $BuildDir "mysql"
if (Test-Path $ex) { Remove-Item $ex -Recurse -Force }
Expand-Archive -Path $mysqlZip -DestinationPath $ex -Force
$src = Join-Path $ex "mysql-8.0.40-winx64"
Get-ChildItem $src -Recurse -Filter *.pdb -File | Remove-Item -Force
foreach ($d in @("docs", "include", "lib\mecab")) {
    $p = Join-Path $src $d
    if (Test-Path $p) { Remove-Item $p -Recurse -Force }
}
Get-ChildItem (Join-Path $src "lib") -Filter *.lib -File | Remove-Item -Force
$keep = @("mysqld.exe", "mysql.exe", "mysqldump.exe", "mysqladmin.exe", "echo.exe")
Get-ChildItem (Join-Path $src "bin") -Filter *.exe |
    Where-Object { $keep -notcontains $_.Name } | Remove-Item -Force
Get-ChildItem (Join-Path $src "bin") -Filter *.lib -File | Remove-Item -Force
$lib = Join-Path $src "lib\libmysql.dll"
if (Test-Path $lib) { Remove-Item $lib -Force }

# 3) PyInstaller 打包 app.exe
Write-Host "[3/6] PyInstaller 打包 app.exe ..."
$pye = Join-Path $repo ".venv-build\Scripts\pyinstaller.exe"
if (-not (Test-Path $pye)) { throw "找不到 .venv-build，请先创建并安装依赖" }
& $pye --noconfirm --clean --onedir --name app --console `
    --distpath (Join-Path $BuildDir "dist") --workpath (Join-Path $BuildDir "work") --specpath $BuildDir `
    --add-data "$repo\server\templates;templates" --add-data "$repo\server\static;static" `
    --hidden-import pymysql --collect-submodules pymysql --exclude-module tkinter `
    "$repo\server\run_prod.py" | Out-Null

# 4) 组装包目录
Write-Host "[4/6] 组装便携包 ..."
if (Test-Path $pkg) { Remove-Item $pkg -Recurse -Force }
foreach ($d in @("runtime\mysql", "app", "sql", "data", "logs", "backup")) {
    New-Item -ItemType Directory -Force -Path (Join-Path $pkg $d) | Out-Null
}
robocopy $src (Join-Path $pkg "runtime\mysql") /E /NFL /NDL /NJH /NJS /NP | Out-Null
robocopy (Join-Path $BuildDir "dist\app") (Join-Path $pkg "app") /E /NFL /NDL /NJH /NJS /NP | Out-Null
Copy-Item "$repo\deploy\portable\*.bat" $pkg -Force
Copy-Item "$repo\deploy\portable\my.ini" (Join-Path $pkg "runtime\mysql\my.ini") -Force
Copy-Item "$repo\deploy\portable\部署说明.txt" $pkg -Force
Copy-Item "$repo\db\schema\01_schema.sql" (Join-Path $pkg "sql\01_schema.sql") -Force
Copy-Item "$repo\db\objects\02_index.sql" (Join-Path $pkg "sql\02_index.sql") -Force
Copy-Item "$repo\db\objects\03_view.sql" (Join-Path $pkg "sql\03_view.sql") -Force
Copy-Item "$repo\db\objects\04_trigger.sql" (Join-Path $pkg "sql\04_trigger.sql") -Force
Copy-Item "$repo\db\objects\05_procedure.sql" (Join-Path $pkg "sql\05_procedure.sql") -Force
Copy-Item "$repo\db\objects\06_grant.sql" (Join-Path $pkg "sql\06_grant.sql") -Force
Copy-Item "$repo\db\seed\07_seed.sql" (Join-Path $pkg "sql\07_seed.sql") -Force
# MySQL 官方 ZIP 不自带 VC 运行库，从 app 的 _internal 与系统补两份，保证换机可启动
foreach ($f in @("VCRUNTIME140.dll", "VCRUNTIME140_1.dll")) {
    Copy-Item (Join-Path $pkg "app\_internal\$f") (Join-Path $pkg "runtime\mysql\bin\$f") -Force
}
Copy-Item "C:\Windows\System32\msvcp140.dll" (Join-Path $pkg "runtime\mysql\bin\msvcp140.dll") -Force
Set-Content -Path (Join-Path $pkg "data\.keep") -Value "" -Encoding ascii
Set-Content -Path (Join-Path $pkg "logs\.keep") -Value "" -Encoding ascii
Set-Content -Path (Join-Path $pkg "backup\.keep") -Value "" -Encoding ascii

# 5) 打包 zip
Write-Host "[5/6] 压缩 ..."
$zip = Join-Path $OutDir "零件管理系统-便携版-v1.4.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
tar.exe -a -c -f $zip -C $PkgRoot "PartsSystemPortable"

# 6) 汇总
Write-Host "[6/6] 完成"
$pkgSize = (Get-ChildItem $pkg -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
"{0}: {1:N1} MB（解压后 {2:N1} MB）" -f (Split-Path $zip -Leaf), ((Get-Item $zip).Length / 1MB), $pkgSize
Write-Host "下一步：把 zip 拷到干净的 Win10/Win11 虚拟机，按 docs/阶段6B-部署包说明.md 的演练清单验收。"
