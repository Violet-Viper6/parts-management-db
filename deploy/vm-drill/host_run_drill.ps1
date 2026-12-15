# 宿主机侧：把 6B 便携包推进 VMware 虚拟机，自动跑完验收，再取回结果
#
# 前置：
#   1) VMware Workstation 已安装（本机 G:\vmware\vmrun.exe）
#   2) 虚拟机已装 VMware Tools，且知道 guest 的账号密码（管理员）
#   3) 虚拟机已有一个可用快照（脚本默认不还原快照，避免误伤）
#
# 用法：
#   pwsh -File deploy/vm-drill/host_run_drill.ps1 -Vmx "G:\vmwin10\Windows 10 x64.vmx" -GuestUser "xxx" -GuestPass "xxx"
#   可选：-SkipOffline 跳过断网用例

param(
    [Parameter(Mandatory = $true)][string]$Vmx,
    [Parameter(Mandatory = $true)][string]$GuestUser,
    [Parameter(Mandatory = $true)][string]$GuestPass,
    [string]$Zip = "",
    [string]$HostWork = "C:\temp\parts_pkg\vmdrill",
    [string]$Vmrun = "G:\vmware\vmrun.exe",
    [switch]$SkipOffline,
    [switch]$NoStart
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if (-not $Zip) { $Zip = Join-Path $repo "release\零件管理系统-便携版-v1.0.zip" }
if (-not (Test-Path $Zip)) { throw "找不到 zip：$Zip" }
New-Item -ItemType Directory -Force -Path $HostWork | Out-Null

function VRun { param([string[]]$Args) & $Vmrun -T ws @Args; if ($LASTEXITCODE -ne 0) { throw "vmrun 失败：$($Args -join ' ')" } }

if (-not $NoStart) {
    $running = (& $Vmrun -T ws list) -join "`n"
    if ($running -notmatch [regex]::Escape($Vmx)) {
        Write-Host "[1/5] 启动虚拟机（无界面）..."
        & $Vmrun -T ws start $Vmx nogui
        Start-Sleep -Seconds 10
    }
}

Write-Host "[2/5] 等待 guest 就绪（VMware Tools）..."
for ($i = 0; $i -lt 30; $i++) {
    & $Vmrun -T ws -gu $GuestUser -gp $GuestPass checkToolsState $Vmx 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) { break }
    Start-Sleep -Seconds 5
}

Write-Host "[3/5] 推送 zip 与脚本 ..."
& $Vmrun -T ws -gu $GuestUser -gp $GuestPass createDirectoryInGuest $Vmx "C:\drill" | Out-Null
& $Vmrun -T ws -gu $GuestUser -gp $GuestPass copyFileFromHostToGuest $Vmx $Zip "C:\drill\pkg.zip"
& $Vmrun -T ws -gu $GuestUser -gp $GuestPass copyFileFromHostToGuest $Vmx (Join-Path $PSScriptRoot "drill.ps1") "C:\drill\drill.ps1"

Write-Host "[4/5] 在 guest 内执行验收 ..."
$guestArgs = "-NoProfile -ExecutionPolicy Bypass -File C:\drill\drill.ps1"
if ($SkipOffline) { $guestArgs += " -SkipOffline" }
$sw = [Diagnostics.Stopwatch]::StartNew()
& $Vmrun -T ws -gu $GuestUser -gp $GuestPass runProgramInGuest $Vmx "C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe" $guestArgs
Write-Host ("    执行耗时 {0:N1} 秒" -f $sw.Elapsed.TotalSeconds)

Write-Host "[5/5] 取回结果 ..."
$outTxt = Join-Path $HostWork ("results-{0}.txt" -f (Get-Date -Format "yyyyMMdd-HHmmss"))
$outJson = [System.IO.Path]::ChangeExtension($outTxt, ".json")
& $Vmrun -T ws -gu $GuestUser -gp $GuestPass copyFileFromGuestToHost $Vmx "C:\drill\results.txt" $outTxt
& $Vmrun -T ws -gu $GuestUser -gp $GuestPass copyFileFromGuestToHost $Vmx "C:\drill\results.json" $outJson
Get-Content $outTxt
Write-Host "结果已保存：$outJson"
