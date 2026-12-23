$ErrorActionPreference = 'Stop'
$server = 'C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_llama_hp\bin\llama-server.exe'
$model  = 'C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_qwen2.5-coder-0.5b-q4_k_m.gguf'
$outDir = 'C:\Users\autoforge\reconcile2'
$longPrompt = 'Count from 1 to 400 in order, separated by single spaces, with no other text.'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

function Stop-All {
    Get-Process llama-server -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
}

function Wait-Healthy($port, $key) {
    $deadline = (Get-Date).AddSeconds(60)
    while ((Get-Date) -lt $deadline) {
        try {
            $r = Invoke-RestMethod -Uri "http://127.0.0.1:$port/health" -TimeoutSec 2
            if ($r.status -eq 'ok') { return $true }
        } catch { Start-Sleep -Milliseconds 400 }
    }
    return $false
}

function Start-Worker($i, $threads) {
    $port = 19600 + $i
    $key = "sk-w$i"
    $argList = @('-m', $model, '--host', '127.0.0.1', '--port', $port, '-c', '2048',
                 '-t', $threads, '-tb', $threads, '-np', '1', '--api-key', $key,
                 '--temp', '0', '--seed', '42')
    Start-Process -FilePath $server -ArgumentList $argList `
        -RedirectStandardOutput (Join-Path $outDir "w${i}_t${threads}.log") `
        -RedirectStandardError (Join-Path $outDir "w${i}_t${threads}.log.err") `
        -WindowStyle Hidden | Out-Null
    if (-not (Wait-Healthy $port $key)) { throw "worker $i failed" }
    return @{ port = $port; key = $key; threads = $threads }
}

function Fire($port, $key, $n) {
    $headers = @{ 'Authorization' = "Bearer $key"; 'Content-Type' = 'application/json' }
    $body = @{
        prompt = $longPrompt
        n_predict = $n
        temperature = 0
        seed = 42
        stream = $false
        ignore_eos = $true
    } | ConvertTo-Json
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $r = Invoke-RestMethod -Uri "http://127.0.0.1:$port/completion" -Method Post -Headers $headers -Body $body -TimeoutSec 300
    $sw.Stop()
    return [pscustomobject]@{
        wall_s = $sw.ElapsedMilliseconds / 1000.0
        gen_tokens = $r.timings.predicted_n
        gen_ms = $r.timings.predicted_ms
        prompt_ms = $r.timings.prompt_ms
        native = $r.timings.predicted_per_second
    }
}

# args: "<workers>x<threads>"
$spec = $args[0]
if (-not $spec) { $spec = '1x1' }
$parts = $spec -split 'x'
$nw = [int]$parts[0]
$th = [int]$parts[1]

Write-Host "=== CONCURRENCY: workers=$nw threads_each=$th ==="
Stop-All

$ws = @()
for ($i = 0; $i -lt $nw; $i++) { $ws += Start-Worker $i $th }
Write-Host "all $nw workers healthy"

# warmup each
foreach ($w in $ws) { Fire $w.port $w.key 16 | Out-Null }

$rounds = @()
1..3 | ForEach-Object {
    $jobs = @()
    foreach ($w in $ws) { $jobs += Fire $w.port $w.key 192 }
    $genMs = ($jobs | Measure-Object gen_ms -Sum).Sum / 1000.0
    $wall  = ($jobs | Measure-Object wall_s -Maximum).Maximum
    $toks  = ($jobs | Measure-Object gen_tokens -Sum).Sum
    $rounds += [pscustomobject]@{
        round = $_
        total_gen_tokens = $toks
        max_worker_wall_s = [math]::Round($wall, 3)
        sum_worker_gen_s = [math]::Round($genMs, 3)
        aggregate_gen_tok_s = [math]::Round($toks / $genMs, 3)
        benchmark_wall_tok_s = [math]::Round($toks / $wall, 3)
        per_worker_native = (($jobs | ForEach-Object { [math]::Round($_.native,2) }) -join ',')
    }
    Write-Host ("round $_ : agg_gen={0} bench_wall={1} per_worker=({2})" -f $rounds[-1].aggregate_gen_tok_s, $rounds[-1].benchmark_wall_tok_s, $rounds[-1].per_worker_native)
}

$os = Get-CimInstance Win32_OperatingSystem
$pf = Get-CimInstance Win32_PageFileUsage
$procs = @(Get-Process -Name llama-server -ErrorAction SilentlyContinue)
$aggWs = ($procs | Measure-Object WorkingSet64 -Sum).Sum

$out = [ordered]@{
    spec = $spec
    workers = $nw
    threads_each = $th
    rounds = $rounds
    process_count = $procs.Count
    total_ws_mb = [math]::Round($aggWs / 1MB, 1)
    ram_total_mb = [math]::Round($os.TotalVisibleMemorySize / 1KB, 1)
    ram_free_mb  = [math]::Round($os.FreePhysicalMemory / 1KB, 1)
    pf_used_mb = ($pf | Measure-Object CurrentUsage -Sum).Sum
    pf_peak_mb  = ($pf | Measure-Object PeakUsage -Sum).Sum
}
$out | ConvertTo-Json -Depth 6 | Set-Content -Path (Join-Path $outDir "conc_$spec.json") -Encoding UTF8

Stop-All
Write-Host "=== DONE $spec ==="
