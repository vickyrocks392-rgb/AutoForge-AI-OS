$ErrorActionPreference = 'Stop'
# PRISTINE clone of gate22_exact.ps1 -- NO telemetry sampler, NO extra processes.
# Only change vs reconciliation: output directory + result filename (so prior evidence is untouched).
$server = 'C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_llama_hp\bin\llama-server.exe'
$model  = 'C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_qwen2.5-coder-0.5b-q4_k_m.gguf'
$port   = 19700
$key    = 'sk-g22'
$outDir = 'C:\Users\autoforge\powerval'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$tag = $args[0]
if (-not $tag) { $tag = 'run' }

Write-Output ('=== PRE ' + $tag + ' ===')
Write-Output ((powercfg /getactivescheme | Out-String).Trim())
$b = Get-WmiObject -Class Win32_Battery -ErrorAction SilentlyContinue
Write-Output ("BatteryStatus=" + $b.BatteryStatus + " Charge=" + $b.EstimatedChargeRemaining)
$tz0 = (Get-WmiObject -Namespace root\wmi -Class MSAcpi_ThermalZoneTemperature -ErrorAction SilentlyContinue | Where-Object { $_.InstanceName -match 'THRM' }).CurrentTemperature
Write-Output ("ThermalTHRM_C=" + [math]::Round($tz0/10 - 273.15,2))

Get-Process llama-server -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2

$argList = @('-m', $model, '--host', '127.0.0.1', '--port', $port, '-c', '2048',
             '-t', '4', '-tb', '4', '-np', '1', '--api-key', $key,
             '--temp', '0', '--seed', '42')
Start-Process -FilePath $server -ArgumentList $argList `
    -RedirectStandardOutput (Join-Path $outDir ('server_' + $tag + '.log')) `
    -RedirectStandardError (Join-Path $outDir ('server_' + $tag + '.log.err')) -WindowStyle Hidden | Out-Null

$deadline = (Get-Date).AddSeconds(60)
$up = $false
while ((Get-Date) -lt $deadline) {
    try { if ((Invoke-RestMethod -Uri "http://127.0.0.1:$port/health" -TimeoutSec 2).status -eq 'ok') { $up = $true; break } }
    catch { Start-Sleep -Milliseconds 400 }
}
if (-not $up) { throw 'server did not start' }
Write-Host 'server up (t=4)'

$hdr = @{ 'Authorization' = "Bearer $key"; 'Content-Type' = 'application/json' }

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
Fire @{ model='g22'; messages=@(@{role='user';content=$prompts[0].p}); temperature=0; seed=42; stream=$false; cache_prompt=$true } $uri | Out-Null
Fire @{ model='g22'; messages=@(@{role='user';content=$prompts[1].p}); temperature=0; seed=42; stream=$false; cache_prompt=$true } $uri | Out-Null

$rows = @()
for ($i = 0; $i -lt 5; $i++) {
    foreach ($pp in $prompts) {
        $r = Fire @{ model='g22'; messages=@(@{role='user';content=$pp.p}); temperature=0; seed=42; stream=$false; cache_prompt=$true } $uri
        $r | Add-Member -NotePropertyName id -NotePropertyValue $pp.id
        $r | Add-Member -NotePropertyName rep -NotePropertyValue ($i + 1)
        $rows += $r
        Write-Output ("rep{0} {1,-20} pred_n={2,-3} pred_tok_s={3:N3}" -f ($i+1), $pp.id, $r.predicted_n, $r.predicted_per_second)
    }
}

$rows | ConvertTo-Json -Depth 5 | Set-Content -Path (Join-Path $outDir ("clean_" + $tag + ".json")) -Encoding UTF8
$vals = $rows | ForEach-Object { $_.predicted_per_second }
Write-Output ("CLEAN {0} MEAN over {1} = {2:N3}  MIN={3:N3} MAX={4:N3}" -f $tag, $rows.Count, ($vals | Measure-Object -Average).Average, ($vals | Measure-Object -Minimum).Minimum, ($vals | Measure-Object -Maximum).Maximum)
foreach ($i in 1..5) {
    $rep = $rows | Where-Object { $_.rep -eq $i }
    Write-Output ("  rep{0} mean = {1:N3}" -f $i, ($rep | ForEach-Object { $_.predicted_per_second } | Measure-Object -Average).Average)
}
$tz1 = (Get-WmiObject -Namespace root\wmi -Class MSAcpi_ThermalZoneTemperature -ErrorAction SilentlyContinue | Where-Object { $_.InstanceName -match 'THRM' }).CurrentTemperature
Write-Output ("ThermalTHRM_POST_C=" + [math]::Round($tz1/10 - 273.15,2))
Get-Process llama-server -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Write-Output ("CLEAN " + $tag + " DONE")
