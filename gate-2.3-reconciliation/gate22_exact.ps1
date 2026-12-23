$ErrorActionPreference = 'Stop'
$server = 'C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_llama_hp\bin\llama-server.exe'
$model  = 'C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_qwen2.5-coder-0.5b-q4_k_m.gguf'
$port   = 19700
$key    = 'sk-g22'
$outDir = 'C:\Users\autoforge\reconcile2'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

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
    return [pscustomobject]@{
        elapsed_s = [math]::Round($sw.ElapsedMilliseconds / 1000.0, 4)
        prompt_n = $t.prompt_n; cache_n = $t.cache_n; predicted_n = $t.predicted_n
        prompt_ms = $t.prompt_ms; predicted_ms = $t.predicted_ms
        predicted_per_second = $t.predicted_per_second
        prompt_per_second = $t.prompt_per_second
    }
}

# warmup (2 requests, excluded)
Fire @{ model='g22'; messages=@(@{role='user';content=$prompts[0].p}); temperature=0; seed=42; stream=$false; cache_prompt=$true } "http://127.0.0.1:$port/v1/chat/completions" | Out-Null
Fire @{ model='g22'; messages=@(@{role='user';content=$prompts[1].p}); temperature=0; seed=42; stream=$false; cache_prompt=$true } "http://127.0.0.1:$port/v1/chat/completions" | Out-Null

$rows = @()
$reps = 5
for ($i = 0; $i -lt $reps; $i++) {
    foreach ($pp in $prompts) {
        $r = Fire @{ model='g22'; messages=@(@{role='user';content=$pp.p}); temperature=0; seed=42; stream=$false; cache_prompt=$true } "http://127.0.0.1:$port/v1/chat/completions"
        $r | Add-Member -NotePropertyName id -NotePropertyValue $pp.id
        $r | Add-Member -NotePropertyName rep -NotePropertyValue ($i + 1)
        $rows += $r
        Write-Host ("rep{0} {1,-20} pred_n={2,-3} pred_tok_s={3:N3}" -f ($i+1), $pp.id, $r.predicted_n, $r.predicted_per_second)
    }
}

$rows | ConvertTo-Json -Depth 5 | Set-Content -Path (Join-Path $outDir 'gate22_exact_t4.json') -Encoding UTF8
$vals = $rows | ForEach-Object { $_.predicted_per_second }
$mean = ($vals | Measure-Object -Average).Average
Write-Host ("MEAN predicted_per_second over {0} requests = {1:N3}" -f $rows.Count, $mean)
Get-Process llama-server -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Write-Host 'GATE22 EXACT DONE'
