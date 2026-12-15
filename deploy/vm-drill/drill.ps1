# 在虚拟机内部执行的 6B 验收脚本（由 host_run_drill.ps1 推送并调用）
# 前置：zip 已放到 C:\drill\pkg.zip，且以管理员身份运行
param(
    [string]$Zip = "C:\drill\pkg.zip",
    [string]$Base = "D:\测试",
    [switch]$SkipOffline
)
$ErrorActionPreference = "Continue"
$out = New-Item -ItemType Directory -Force -Path "C:\drill"
$r = [ordered]@{ host = $env:COMPUTERNAME; os = (Get-CimInstance Win32_OperatingSystem).Caption; start = (Get-Date).ToString("s") }

function Step($name, [scriptblock]$fn) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    try { $v = & $fn; $r[$name] = $v; $r["$name" + "_ok"] = $true }
    catch { $r[$name] = $_.Exception.Message; $r["$name" + "_ok"] = $false }
    $r["$name" + "_sec"] = [math]::Round($sw.Elapsed.TotalSeconds, 1)
}

Step "01_extract" {
    if (Test-Path "$Base\零件管理系统-便携版") { Remove-Item "$Base\零件管理系统-便携版" -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $Base | Out-Null
    Expand-Archive -Path $Zip -DestinationPath $Base -Force
    (Get-ChildItem "$Base\零件管理系统-便携版" | Measure-Object).Count
}
$pkg = "$Base\零件管理系统-便携版"

Step "02_init" {
    cmd.exe /c "`"$pkg\init_db.bat`" < nul > C:\drill\init.log 2>&1
    if ($LASTEXITCODE -ne 0) { throw "init exit $LASTEXITCODE" }
    "PASS"
}

Step "03_verify" {
    $env:DB_ADMIN_USER = "root"; $env:DB_ADMIN_PASSWORD = "parts_root_2026"
    $o = & "$pkg\app\app.exe" --verify-db 2>&1 | Out-String
    if ($o -notmatch "结果：PASS") { throw ($o -split "`n" | Select-Object -Last 6) -join " / " }
    "PASS"
}

Step "04_start" {
    cmd.exe /c "`"$pkg\start.bat`" < nul > C:\drill\start.log 2>&1
    $ok = $false
    for ($i = 0; $i -lt 30; $i++) {
        try { $h = Invoke-WebRequest "http://127.0.0.1:5000/api/health" -UseBasicParsing -TimeoutSec 3; if ($h.StatusCode -eq 200) { $ok = $true; break } } catch {}
        Start-Sleep -Milliseconds 500
    }
    if (-not $ok) { throw "health 未就绪" }
    $h.Content
}

Step "05_login" {
    $b = @{ username = "admin"; password = "123456" } | ConvertTo-Json
    $resp = Invoke-WebRequest "http://127.0.0.1:5000/api/login" -Method POST -Body $b -ContentType "application/json" -UseBasicParsing -TimeoutSec 5
    if ($resp.StatusCode -ne 200) { throw "login $($resp.StatusCode)" }
    "200"
}

Step "06_idempotent" {
    cmd.exe /c "`"$pkg\init_db.bat`" < nul > C:\drill\init2.log 2>&1
    if ($LASTEXITCODE -ne 0) { throw "second init exit $LASTEXITCODE" }
    if (-not (Select-String -Path C:\drill\init2.log -Pattern "跳过" -Quiet)) { throw "没有走跳过分支" }
    "SKIP+PASS"
}

Step "07_backup" {
    cmd.exe /c "`"$pkg\backup.bat`" < nul > C:\drill\backup.log 2>&1
    $f = Get-ChildItem "$pkg\backup\*.sql" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $f) { throw "没有生成备份" }
    "$($f.Name) $($f.Length) bytes"
}

Step "08_restore" {
    $bin = "$pkg\runtime\mysql\bin"
    & "$bin\mysql.exe" -uroot -pparts_root_2026 --protocol=tcp -P 5050 -e "CREATE TABLE parts_db.zz_marker(id INT);" 2>$null
    cmd.exe /c "`"$pkg\restore.bat`" 1 /y < nul > C:\drill\restore.log 2>&1
    if ($LASTEXITCODE -ne 0) { throw "restore exit $LASTEXITCODE" }
    $n = & "$bin\mysql.exe" -uroot -pparts_root_2026 --protocol=tcp -P 5050 -N -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='parts_db' AND table_name='zz_marker';" 2>$null
    if ("$n".Trim() -ne "0") { throw "标记表仍在，恢复未替换整库" }
    "REPLACED"
}

if (-not $SkipOffline) {
    Step "09_offline" {
        $adapters = Get-NetAdapter -Physical | Where-Object Status -eq "Up"
        foreach ($a in $adapters) { Disable-NetAdapter -Name $a.Name -Confirm:$false }
        Start-Sleep -Seconds 3
        cmd.exe /c "`"$pkg\stop.bat`" < nul > C:\drill\stop-offline.log 2>&1
        cmd.exe /c "`"$pkg\start.bat`" < nul > C:\drill\start-offline.log 2>&1
        $ok = $false
        for ($i = 0; $i -lt 30; $i++) {
            try { $h = Invoke-WebRequest "http://127.0.0.1:5000/api/health" -UseBasicParsing -TimeoutSec 3; if ($h.StatusCode -eq 200) { $ok = $true; break } } catch {}
            Start-Sleep -Milliseconds 500
        }
        foreach ($a in $adapters) { Enable-NetAdapter -Name $a.Name -Confirm:$false }
        if (-not $ok) { throw "断网后启动失败" }
        $h.Content
    }
}

Step "10_stop" {
    cmd.exe /c "`"$pkg\stop.bat`" < nul > C:\drill\stop.log 2>&1
    Start-Sleep -Seconds 3
    $p = (Test-NetConnection 127.0.0.1 -Port 5050 -InformationLevel Quiet -WarningAction SilentlyContinue)
    if ($p) { throw "5050 仍监听" }
    "CLOSED"
}

$r["end"] = (Get-Date).ToString("s")
$r | ConvertTo-Json -Depth 4 | Set-Content -Path C:\drill\results.json -Encoding UTF8
$r.GetEnumerator() | ForEach-Object { "{0} = {1}" -f $_.Key, $_.Value } | Set-Content -Path C:\drill\results.txt -Encoding UTF8
