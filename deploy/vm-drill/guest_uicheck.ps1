# -*- coding: utf-8 -*-
$ErrorActionPreference = "Stop"
$edge = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
$prof = "C:\drill\edgeprof"
$port = 9222
$base = "http://127.0.0.1:5000"
$out = "C:\drill\uicheck.json"

try { Invoke-WebRequest "http://127.0.0.1:$port/json/version" -UseBasicParsing -TimeoutSec 2 | Out-Null }
catch {
    Start-Process -FilePath $edge -ArgumentList @("--headless=new", "--disable-gpu", "--remote-debugging-port=$port", "--user-data-dir=$prof", "--no-first-run", "--no-default-browser-check", "about:blank")
    Start-Sleep -Seconds 5
}

$targets = (Invoke-WebRequest "http://127.0.0.1:$port/json" -UseBasicParsing -TimeoutSec 10).Content | ConvertFrom-Json
$page = $targets | Where-Object { $_.type -eq "page" } | Select-Object -First 1
$ws = New-Object System.Net.WebSockets.ClientWebSocket
$ws.ConnectAsync([Uri]$page.webSocketDebuggerUrl, [Threading.CancellationToken]::None).Wait()

$script:n = 0
$script:events = New-Object System.Collections.ArrayList

function Send-Cdp([string]$method, $params) {
    $script:n++
    $msg = @{ id = $script:n; method = $method; params = $params } | ConvertTo-Json -Compress -Depth 12
    $b = [Text.Encoding]::UTF8.GetBytes($msg)
    $ws.SendAsync([ArraySegment[byte]]::new($b), [Net.WebSockets.WebSocketMessageType]::Text, $true, [Threading.CancellationToken]::None).Wait()
    $buf = New-Object byte[] 262144
    while ($true) {
        $sb = New-Object System.Text.StringBuilder
        do {
            $seg = [ArraySegment[byte]]::new($buf)
            $r = $ws.ReceiveAsync($seg, [Threading.CancellationToken]::None).Result
            [void]$sb.Append([Text.Encoding]::UTF8.GetString($buf, 0, $r.Count))
        } while (-not $r.EndOfMessage)
        $obj = $sb.ToString() | ConvertFrom-Json
        if ($obj.id -eq $script:n) { return $obj }
        if ($obj.method -eq "Runtime.exceptionThrown") {
            $d = $obj.params.exceptionDetails
            $t = $d.text
            if ($d.exception.description) { $t = $d.exception.description }
            [void]$script:events.Add("EXC: " + $t)
        }
        elseif ($obj.method -eq "Log.entryAdded") {
            if ($obj.params.entry.level -eq "error") { [void]$script:events.Add("LOG: " + $obj.params.entry.text) }
        }
    }
}
function Eval([string]$expr) {
    $r = Send-Cdp "Runtime.evaluate" @{ expression = $expr; awaitPromise = $true; returnByValue = $true; userGesture = $true }
    if ($r.result.exceptionDetails) { return "EVALERR: " + $r.result.exceptionDetails.text }
    return $r.result.result.value
}
function ClickAt([double]$x, [double]$y) {
    Send-Cdp "Input.dispatchMouseEvent" @{ type = "mouseMoved"; x = $x; y = $y } | Out-Null
    Send-Cdp "Input.dispatchMouseEvent" @{ type = "mousePressed"; x = $x; y = $y; button = "left"; clickCount = 1 } | Out-Null
    Send-Cdp "Input.dispatchMouseEvent" @{ type = "mouseReleased"; x = $x; y = $y; button = "left"; clickCount = 1 } | Out-Null
    Start-Sleep -Milliseconds 900
}

$res = [ordered]@{}
try {
    Send-Cdp "Page.enable" @{} | Out-Null
    Send-Cdp "Runtime.enable" @{} | Out-Null
    Send-Cdp "Log.enable" @{} | Out-Null
    Send-Cdp "Network.enable" @{} | Out-Null
    Send-Cdp "Network.setBlockedURLs" @{ urls = @("*cdn.jsdelivr.net*") } | Out-Null

    Send-Cdp "Page.navigate" @{ url = "$base/login" } | Out-Null
    Start-Sleep -Seconds 2
    $res.login = Eval "(async function(){var r=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'admin',password:'123456'})});return r.status})()"

    Send-Cdp "Page.navigate" @{ url = "$base/" } | Out-Null
    Start-Sleep -Seconds 3
    $res.ua = Eval "navigator.userAgent"
    $res.htmlClass = Eval "document.documentElement.className"
    $res.gsap = Eval "!!window.gsap"

    Eval "(async function(){APP.openPanel('master');await new Promise(function(r){setTimeout(r,1500)});return 1})()" | Out-Null
    $res.segClass = Eval "document.querySelector('#masterSeg').className"
    $res.panesBefore = Eval "Array.from(document.querySelectorAll('#masterPanes > .seg-pane')).map(function(p){return p.getAttribute('data-pane')+':'+getComputedStyle(p).visibility+'/'+getComputedStyle(p).pointerEvents}).join('|')"

    $lp = Eval "(function(){var l=document.querySelector('label[for=mt-cat]');var r=l.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()"
    ClickAt $lp[0] $lp[1]
    $res.checkedCat = Eval "document.querySelector('#mt-cat').checked"
    Start-Sleep -Milliseconds 700
    $res.panesAfter = Eval "Array.from(document.querySelectorAll('#masterPanes > .seg-pane')).map(function(p){return p.getAttribute('data-pane')+':'+getComputedStyle(p).visibility+'/'+getComputedStyle(p).pointerEvents+'/'+getComputedStyle(p).opacity}).join('|')"

    $b = Eval "(function(){var b=document.querySelector('#addCat');var r=b.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2,getComputedStyle(b).pointerEvents]})()"
    $res.btnPe = $b[2]
    $res.hit = Eval "(function(){var b=document.querySelector('#addCat');var r=b.getBoundingClientRect();var t=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return t?(t.id||t.className||t.tagName):null})()"
    ClickAt $b[0] $b[1]
    $res.modal = Eval "(function(){var s=document.querySelector('#modalScrim');return s.className+' | '+(document.querySelector('#modalTitle')||{}).textContent})()"
    $res.errors = $script:events -join " ;; "
    $res.ok = "true"
}
catch {
    $res.error = $_.Exception.Message
    $res.ok = "false"
}
finally { try { $ws.Dispose() } catch {} }

$res | ConvertTo-Json -Depth 5 | Out-File $out -Encoding utf8
Write-Output "DONE"
