# Guest-side acceptance drill for the portable package (ASCII output, PS 5.1 safe)
param(
    [string]$Zip = "C:\drill\pkg.zip",
    [string]$Base = "C:\drill_pkg",
    [switch]$SkipOffline
)
$ErrorActionPreference = "Continue"
New-Item -ItemType Directory -Force -Path "C:\drill" | Out-Null
$r = [ordered]@{ host = $env:COMPUTERNAME; os = (Get-CimInstance Win32_OperatingSystem).Caption; start = (Get-Date).ToString("s") }

function RunBat([string]$bat, [string]$log) {
    $line = '"' + $bat + '" < nul > "' + $log + '" 2>&1'
    & cmd.exe /c $line | Out-Null
    return $LASTEXITCODE
}

function Step([string]$name, [scriptblock]$fn) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    try { $v = & $fn; $r[$name] = "$v"; $r[($name + "_ok")] = $true }
    catch { $r[$name] = "ERR: " + $_.Exception.Message; $r[($name + "_ok")] = $false }
    $r[($name + "_sec")] = [math]::Round($sw.Elapsed.TotalSeconds, 1)
}

Step "01_extract" {
    $dst = Join-Path $Base "parts-portable"
    if (Test-Path $dst) { Remove-Item $dst -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $Base | Out-Null
    Expand-Archive -Path $Zip -DestinationPath $Base -Force
    if (-not (Test-Path (Join-Path $Base "parts-portable"))) {
        $sub = Get-ChildItem $Base -Directory | Select-Object -First 1
        $sub.FullName
    }
    (Get-ChildItem $dst -ErrorAction SilentlyContinue | Measure-Object).Count
}
$pkg = $null
foreach ($n in @("parts-portable", "零件管理系统-便携版")) {
    $cand = Join-Path $Base $n
    if (Test-Path $cand) { $pkg = $cand; break }
}
if (-not $pkg) { $d = Get-ChildItem $Base -Directory | Select-Object -First 1; $pkg = $d.FullName }

Step "02_init" {
    $code = RunBat (Join-Path $pkg "init_db.bat") "C:\drill\init.log"
    if ($code -ne 0) { throw "init exit $code" }
    "PASS"
}

Step "03_verify" {
    $env:DB_ADMIN_USER = "root"; $env:DB_ADMIN_PASSWORD = "parts_root_2026"
    $o = & (Join-Path $pkg "app\app.exe") --verify-db 2>&1 | Out-String
    if ($o -notmatch "PASS") { throw (($o -split "`n" | Select-Object -Last 8) -join " / ") }
    "PASS"
}

Step "04_start" {
    $code = RunBat (Join-Path $pkg "start.bat") "C:\drill\start.log"
    $ok = $false
    for ($i = 0; $i -lt 40; $i++) {
        try { $h = Invoke-WebRequest "http://127.0.0.1:5000/api/health" -UseBasicParsing -TimeoutSec 3; if ($h.StatusCode -eq 200) { $ok = $true; break } } catch {}
        Start-Sleep -Milliseconds 500
    }
    if (-not $ok) { throw "health not ready" }
    $h.Content
}

Step "05_login" {
    $b = @{ username = "admin"; password = "123456" } | ConvertTo-Json
    $resp = Invoke-WebRequest "http://127.0.0.1:5000/api/login" -Method POST -Body $b -ContentType "application/json" -UseBasicParsing -TimeoutSec 5
    if ($resp.StatusCode -ne 200) { throw "login $($resp.StatusCode)" }
    "200"
}

Step "06_idempotent" {
    $code = RunBat (Join-Path $pkg "init_db.bat") "C:\drill\init2.log"
    if ($code -ne 0) { throw "second init exit $code" }
    $txt = Get-Content "C:\drill\init2.log" -Encoding UTF8 | Out-String
    if ($txt -notmatch "PASS|通过") { throw "second init not PASS" }
    "SECOND_INIT_OK"
}

Step "07_backup" {
    $code = RunBat (Join-Path $pkg "backup.bat") "C:\drill\backup.log"
    $f = Get-ChildItem (Join-Path $pkg "backup\*.sql") -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $f) { throw "no backup file" }
    "$($f.Name) $($f.Length)"
}

Step "08_restore" {
    $bin = Join-Path $pkg "runtime\mysql\bin"
    & (Join-Path $bin "mysql.exe") -uroot -pparts_root_2026 --protocol=tcp -P 5050 -e "CREATE TABLE parts_db.zz_marker(id INT);" 2>$null
    $line = '"' + (Join-Path $pkg "restore.bat") + '" 1 /y < nul > "C:\drill\restore.log" 2>&1'
    & cmd.exe /c $line | Out-Null
    $n = & (Join-Path $bin "mysql.exe") -uroot -pparts_root_2026 --protocol=tcp -P 5050 -N -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='parts_db' AND table_name='zz_marker';" 2>$null
    if (("$n").Trim() -ne "0") { throw "marker still there" }
    "REPLACED"
}

if (-not $SkipOffline) {
    Step "09_offline" {
        $ads = @(Get-NetAdapter | Where-Object { $_.Status -eq "Up" -and $_.InterfaceDescription -notmatch "Loopback" })
        $names = @($ads | ForEach-Object { $_.Name })
        $ok = $false
        try {
            foreach ($n in $names) { Disable-NetAdapter -Name $n -Confirm:$false -ErrorAction SilentlyContinue }
            Start-Sleep -Seconds 3
            RunBat (Join-Path $pkg "stop.bat") "C:\drill\stop-offline.log" | Out-Null
            RunBat (Join-Path $pkg "start.bat") "C:\drill\start-offline.log" | Out-Null
            for ($i = 0; $i -lt 40; $i++) {
                try { $h = Invoke-WebRequest "http://127.0.0.1:5000/api/health" -UseBasicParsing -TimeoutSec 3; if ($h.StatusCode -eq 200) { $ok = $true; break } } catch {}
                Start-Sleep -Milliseconds 500
            }
        } finally {
            foreach ($n in $names) { Enable-NetAdapter -Name $n -Confirm:$false -ErrorAction SilentlyContinue }
        }
        if (-not $ok) { throw "failed offline" }
        "OFFLINE_OK adapters=" + ($names -join ",")
    }
}

Step "10_stop" {
    RunBat (Join-Path $pkg "stop.bat") "C:\drill\stop.log" | Out-Null
    Start-Sleep -Seconds 3
    if (Test-NetConnection 127.0.0.1 -Port 5050 -InformationLevel Quiet -WarningAction SilentlyContinue) { throw "5050 still open" }
    "CLOSED"
}

$r["pkg"] = $pkg
$r["end"] = (Get-Date).ToString("s")
$r | ConvertTo-Json -Depth 4 | Set-Content -Path C:\drill\results.json -Encoding UTF8
$r.GetEnumerator() | ForEach-Object { "{0} = {1}" -f $_.Key, $_.Value } | Set-Content -Path C:\drill\results.txt -Encoding UTF8
Write-Output "DONE"