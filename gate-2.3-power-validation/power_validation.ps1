$ErrorActionPreference = 'Stop'
# EXACT CLONE of gate-2.3-reconciliation/gate22_exact.ps1
# Only changes: output directory, telemetry sampling, added Phase A single-request set.
$server = 'C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_llama_hp\bin\llama-server.exe'
$model  = 'C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_qwen2.5-coder-0.5b-q4_k_m.gguf'
$port   = 19700
$key    = 'sk-g22'
$outDir = 'C:\Users\autoforge\powerval'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

Write-Output '=== PRE-BENCH POWER/IDENTITY STATE ==='
Write-Output ((powercfg /getactivescheme | Out-String).Trim())
$batPre = Get-WmiObject -Class Win32_Battery -ErrorAction SilentlyContinue
Write-Output ("BatteryStatus=" + $batPre.BatteryStatus + " Charge=" + $batPre.EstimatedChargeRemaining)
$cpuPre = Get-CimInstance Win32_Processor
Write-Output ("CPU=" + $cpuPre.Name + " Logical=" + $cpuPre.NumberOfLogicalProcessors + " MaxMHz=" + $cpuPre.MaxClockSpeed)
$osPre = Get-CimInstance Win32_OperatingSystem
$pfPre = Get-CimInstance Win32_PageFileUsage
Write-Output ("FreeRAM_MB=" + [math]::Round($osPre.FreePhysicalMemory/1KB,1) + " PagefileUsed=" + ($pfPre | Measure-Object CurrentUsage -Sum).Sum + " PagefilePeak=" + ($pfPre | Measure-Object PeakUsage -Sum).Sum)

Start-Process -FilePath 'powershell.exe' -ArgumentList @('-ExecutionPolicy','Bypass','-File','C:\Users\autoforge\powerval\telemetry_sampler.ps1') -WindowStyle Hidden | Out-Null
Start-Sleep -Seconds 2
Write-Output 'telemetry sampler started'

Get-Process llama-server -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2

$argList = @('-m', $model, '--host', '127.0.0.1', '--port', $port, '-c', '2048',
             '-t', '4', '-tb', '4', '-np', '1', '--api-key', $key,
             '--temp', '0', '--seed', '42')
Start-Process -FilePath $server -ArgumentList $argList `
    -RedirectStandardOutput (Join-Path $outDir 'g22_server.log') `
    -RedirectStandardError (Join-Path $outDir 'g22_server.log.err') -WindowStyle Hidden | Out-Null

$deadline = (Get-Date).AddSeconds(60)
$up = $false
while ((Get-Date) -lt $deadline) {
    try { if ((Invoke-RestMethod -Uri "http://127.0.0.1:$port/health" -TimeoutSec 2).status -eq 'ok') { $up = $true; break } }
    catch { Start-Sleep -Milliseconds 400 }
}
if (-not $up) { throw 'server did not start' }
Write-Host 'server up (t=4)'

$hdr = @{ 'Authorization' = "Bearer $key"; 'Content-Type' = 'application/json' }

# Verbatim Gate 2.2 prompts from micro_results.json
$prompts = @(
    @{ id = 'A_execution_log';   p = 'Classify this execution log as PASS, WARN, or FAIL. Return JSON with keys category and reason. Log: worker heartbeat delayed 2.5 seconds; no exception.' },
    @{ id = 'B_workflow_metadata'; p = 'Extract metadata from this workflow request. Return JSON with keys intent, priority, and requires_review. Request: "Please review the authentication service before release; do not deploy yet."' },
    @{ id = 'C_test_failure';    p = 'Classify this test failure as ASSERTION, IMPORT, TIMEOUT, or UNKNOWN. Return JSON with keys category and next_step. Failure: ModuleNotFoundError: No module named jwt.' },
    @{ id = 'D_escalation';      p = 'Decide whether a larger model is needed. Return JSON with keys escalate (true or false) and reason. Task: summarize a four-line execution log; no security, architecture, planning, repair, or code-review decision is involved.' }
)

function Fire($body, $uri) {
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $r = Invoke-RestMethod -Uri $uri -Method Post -Headers $hdr -Body ($body | ConvertTo-Json -Depth 6) -TimeoutSec 120
    $sw.Stop()
    $t = $r.timings
    $wall = $sw.ElapsedMilliseconds / 1000.0
    return [pscustomobject]@{
        ts = (Get-Date).ToString('o')
        elapsed_s = [math]::Round($wall, 4)
        prompt_n = $t.prompt_n; cache_n = $t.cache_n; predicted_n = $t.predicted_n
        prompt_ms = $t.prompt_ms; predicted_ms = $t.predicted_ms
        predicted_per_second = $t.predicted_per_second
        prompt_per_second = $t.prompt_per_second
        client_wall_tok_s = $(if ($wall -gt 0) { $t.predicted_n / $wall } else { 0 })
    }
}

$uri = "http://127.0.0.1:$port/v1/chat/completions"
# warmup (2 requests, excluded) -- identical to reconciliation protocol
Fire @{ model='g22'; messages=@(@{role='user';content=$prompts[0].p}); temperature=0; seed=42; stream=$false; cache_prompt=$true } $uri | Out-Null
Fire @{ model='g22'; messages=@(@{role='user';content=$prompts[1].p}); temperature=0; seed=42; stream=$false; cache_prompt=$true } $uri | Out-Null
Write-Output 'warmup done (2 requests, excluded)'


# ---------- PHASE A: 5 warm single-request measurements ----------
$phaseA = @()
1..5 | ForEach-Object {
    $r = Fire @{ model='g22'; messages=@(@{role='user';content=$prompts[0].p}); temperature=0; seed=42; stream=$false; cache_prompt=$true } $uri
    $r | Add-Member -NotePropertyName id -NotePropertyValue 'A_execution_log'
    $r | Add-Member -NotePropertyName rep -NotePropertyValue $_
    $phaseA += $r
    Write-Output ("PHASE_A rep{0} pred_n={1,-3} pred_tok_s={2:N3}" -f $_, $r.predicted_n, $r.predicted_per_second)
}
$phaseA | ConvertTo-Json -Depth 5 | Set-Content -Path (Join-Path $outDir 'phaseA_single_t4.json') -Encoding UTF8
$valsA = $phaseA | ForEach-Object { $_.predicted_per_second }
Write-Output ("PHASE_A MEAN={0:N3} MIN={1:N3} MAX={2:N3}" -f ($valsA | Measure-Object -Average).Average, ($valsA | Measure-Object -Minimum).Minimum, ($valsA | Measure-Object -Maximum).Maximum)

# ---------- PHASE B: the exact 20-request sequence used in reconciliation ----------
$rows = @()
$reps = 5
for ($i = 0; $i -lt $reps; $i++) {
    foreach ($pp in $prompts) {
        $r = Fire @{ model='g22'; messages=@(@{role='user';content=$pp.p}); temperature=0; seed=42; stream=$false; cache_prompt=$true } $uri
        $r | Add-Member -NotePropertyName id -NotePropertyValue $pp.id
        $r | Add-Member -NotePropertyName rep -NotePropertyValue ($i + 1)
        $rows += $r
        Write-Output ("PHASE_B rep{0} {1,-20} pred_n={2,-3} pred_tok_s={3:N3}" -f ($i+1), $pp.id, $r.predicted_n, $r.predicted_per_second)
    }
}

$rows | ConvertTo-Json -Depth 5 | Set-Content -Path (Join-Path $outDir 'phaseB_seq20_t4.json') -Encoding UTF8
$vals = $rows | ForEach-Object { $_.predicted_per_second }
Write-Output ("PHASE_B MEAN over {0} requests = {1:N3}" -f $rows.Count, ($vals | Measure-Object -Average).Average)
Write-Output ("PHASE_B MIN={0:N3} MAX={1:N3}" -f ($vals | Measure-Object -Minimum).Minimum, ($vals | Measure-Object -Maximum).Maximum)
foreach ($i in 1..5) {
    $rep = $rows | Where-Object { $_.rep -eq $i }
    Write-Output ("  rep{0} mean = {1:N3}" -f $i, ($rep | ForEach-Object { $_.predicted_per_second } | Measure-Object -Average).Average)
}

Write-Output '=== POST-BENCH POWER STATE ==='
Write-Output ((powercfg /getactivescheme | Out-String).Trim())
$batPost = Get-WmiObject -Class Win32_Battery -ErrorAction SilentlyContinue
Write-Output ("BatteryStatus=" + $batPost.BatteryStatus + " Charge=" + $batPost.EstimatedChargeRemaining)
$osPost = Get-CimInstance Win32_OperatingSystem
$pfPost = Get-CimInstance Win32_PageFileUsage
Write-Output ("FreeRAM_MB=" + [math]::Round($osPost.FreePhysicalMemory/1KB,1) + " PagefileUsed=" + ($pfPost | Measure-Object CurrentUsage -Sum).Sum + " PagefilePeak=" + ($pfPost | Measure-Object PeakUsage -Sum).Sum)
foreach ($z in (Get-WmiObject -Namespace root\wmi -Class MSAcpi_ThermalZoneTemperature -ErrorAction SilentlyContinue)) { Write-Output ("THERMAL " + $z.InstanceName + " = " + [math]::Round($z.CurrentTemperature/10 - 273.15,2) + " C") }

Get-Process llama-server -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Write-Output 'GATE22 EXACT DONE'
