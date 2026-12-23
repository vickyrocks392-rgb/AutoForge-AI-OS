$ErrorActionPreference = 'Stop'
$server = 'C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_llama_hp\bin\llama-server.exe'
$model  = 'C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_qwen2.5-coder-0.5b-q4_k_m.gguf'
$outDir = 'C:\Users\autoforge\reconcile2'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

function Stop-All {
    Get-Process llama-server -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
}
function Wait-Healthy($port) {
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
    $argList = @('-m', $model, '--host', '127.0.0.1', '--port', $port, '-c', '2048',
                 '-t', $threads, '-tb', $threads, '-np', '1', '--api-key', "sk-w$i",
                 '--temp', '0', '--seed', '42')
    Start-Process -FilePath $server -ArgumentList $argList `
        -RedirectStandardOutput (Join-Path $outDir "tw${i}.log") `
        -RedirectStandardError (Join-Path $outDir "tw${i}.log.err") `
        -WindowStyle Hidden | Out-Null
    if (-not (Wait-Healthy $port)) { throw "worker $i failed to start" }
    return $port
}

$spec = $args[0]
$parts = $spec -split 'x'
$nw = [int]$parts[0]
$th = [int]$parts[1]

$wl = Get-Content (Join-Path $outDir 'workload_40jobs.json') -Raw | ConvertFrom-Json
$jobs = $wl.jobs

Write-Host "=== TASK BENCH: workers=$nw threads_each=$th jobs=$($jobs.Count) ==="
Stop-All
$ports = @()
for ($i = 0; $i -lt $nw; $i++) { $ports += Start-Worker $i $th }
Write-Host "all workers healthy"

# partition jobs round-robin across workers
$parts2 = @{}
for ($i = 0; $i -lt $jobs.Count; $i++) {
    $w = $i % $nw
    if (-not $parts2.ContainsKey($w)) { $parts2[$w] = @() }
    $parts2[$w] += $i
}

$jobBlocks = @()
for ($w = 0; $w -lt $nw; $w++) {
    $idxs = $parts2[$w]
    $port = $ports[$w]
    $jobBlocks += Start-Job -ArgumentList $idxs, $port -ScriptBlock {
        param($idxs, $port)
        $wl = Get-Content 'C:\Users\autoforge\reconcile2\workload_40jobs.json' -Raw | ConvertFrom-Json
        $jobs = $wl.jobs
        $hdr = @{ 'Authorization' = "Bearer sk-w$(([int]$port) - 19600)"; 'Content-Type' = 'application/json' }
        # warmup excluded from measurement; same chat endpoint + params as Gate 2.3-final
        $wb = @{ model = 'q05b'; messages = @(@{role='user';content='Hello'})
                 temperature = 0; seed = 42; top_k = 1; max_tokens = 8
                 stream = $false; cache_prompt = $false } | ConvertTo-Json -Depth 5
        Invoke-RestMethod -Uri "http://127.0.0.1:$port/v1/chat/completions" -Method Post -Headers $hdr -Body $wb -TimeoutSec 60 | Out-Null

        $out = @()
        foreach ($i in $idxs) {
            $j = $jobs[$i]
            # EXACT Gate 2.3-final request shape: /v1/chat/completions, top_k=1, cache_prompt=false
            $body = @{ model = 'q05b'
                       messages = @(@{role='system';content=$j.system_prompt},
                                    @{role='user';content=$j.input})
                       temperature = 0; seed = 42; top_k = 1
                       max_tokens = [int]$j.max_output_tokens
                       stream = $false; cache_prompt = $false } | ConvertTo-Json -Depth 6
            $sw = [System.Diagnostics.Stopwatch]::StartNew()
            $r = Invoke-RestMethod -Uri "http://127.0.0.1:$port/v1/chat/completions" -Method Post -Headers $hdr -Body $body -TimeoutSec $j.timeout_seconds
            $sw.Stop()
            $t = $r.timings
            $content = $r.choices[0].message.content

            $raw = $false; $sem = $false; $err = ''
            $trimmed = ([string]$content).Trim()
            if ($trimmed.StartsWith('```')) { $err = 'markdown_fence' }
            $parsed = $null
            try { $parsed = $trimmed | ConvertFrom-Json -ErrorAction Stop } catch { $err = 'json_parse_error' }
            if ($null -ne $parsed -and $parsed -is [pscustomobject]) {
                $raw = $true
                $exp = $j.expected
                $ok = $true
                foreach ($p in $exp.PSObject.Properties) {
                    $prop = $parsed.PSObject.Properties[$p.Name]
                    if ($null -eq $prop -or [string]$prop.Value -ne [string]$p.Value) { $ok = $false; break }
                }
                $nExp = @($exp.PSObject.Properties).Count
                $nGot = @($parsed.PSObject.Properties).Count
                if ($ok -and $nGot -eq $nExp) { $sem = $true }
            }
            $out += [pscustomobject]@{
                job_id = $j.job_id; task_class = $j.task_class; port = $port
                wall_s = [math]::Round($sw.ElapsedMilliseconds / 1000.0, 4)
                prompt_tokens = $t.prompt_n; gen_tokens = $t.predicted_n
                prompt_ms = $t.prompt_ms; gen_ms = $t.predicted_ms
                native_tok_s = $t.predicted_per_second
                raw_json_valid = $raw; semantic_correct = $sem; err = $err
                content = ([string]$content)
            }
        }

        $out
    }
}

$swAll = [System.Diagnostics.Stopwatch]::StartNew()
$null = Wait-Job -Job $jobBlocks
$swAll.Stop()
$all = @()
foreach ($jb in $jobBlocks) {
    $r = Receive-Job -Job $jb -ErrorAction SilentlyContinue -ErrorVariable jerr
    Write-Host ("JOB {0} state={1} returned={2} items={3}" -f $jb.Id, $jb.State, $r.Count, @($r).Count)
    foreach ($e in @($jerr)) { Write-Host ("JOBERR: " + $e.ToString()) }
    if ($r) { $all += $r }
}
foreach ($jb in $jobBlocks) { Remove-Job $jb -Force }
$wall = $swAll.ElapsedMilliseconds / 1000.0

$toks   = ($all | Measure-Object gen_tokens -Sum).Sum
$genS   = ($all | Measure-Object gen_ms -Sum).Sum / 1000.0
$prmS   = ($all | Measure-Object prompt_ms -Sum).Sum / 1000.0
$latS   = ($all | Measure-Object wall_s -Sum).Sum
$correct = @($all | Where-Object { $_.semantic_correct })
$ctoks   = ($correct | Measure-Object gen_tokens -Sum).Sum
$rawOk   = @($all | Where-Object { $_.raw_json_valid })

$summary = [ordered]@{
    spec = $spec
    workers = $nw
    threads_each = $th
    jobs = $all.Count
    # --- metric definitions, explicitly labelled ---
    A_server_generation_tok_s = [math]::Round($toks / $genS, 3)          # mean per-stream decode rate
    B_client_end_to_end_tok_s = [math]::Round($toks / $wall, 3)           # all gen tokens / concurrent wall
    C_useful_tok_s = [math]::Round($ctoks / $wall, 3)                     # correct-job tokens / wall
    D_useful_jobs_per_s = [math]::Round($correct.Count / $wall, 4)
    E_aggregate_stream_tok_s = [math]::Round($toks / $latS, 3)            # sum tokens / sum per-request latency
    totals = [ordered]@{
        gen_tokens = $toks
        correct_gen_tokens = $ctoks
        sum_worker_gen_s = [math]::Round($genS, 3)
        sum_prompt_s = [math]::Round($prmS, 3)
        sum_request_latency_s = [math]::Round($latS, 3)
        wall_s = [math]::Round($wall, 3)
        prompt_processing_share_pct = [math]::Round(100 * $prmS / $wall, 1)
    }
    correctness = [ordered]@{
        raw_json_valid = $rawOk.Count
        raw_json_valid_pct = [math]::Round(100 * $rawOk.Count / $all.Count, 1)
        semantic_correct = $correct.Count
        semantic_correct_pct = [math]::Round(100 * $correct.Count / $all.Count, 1)
    }
}

$os = Get-CimInstance Win32_OperatingSystem
$pf = Get-CimInstance Win32_PageFileUsage
$procs = @(Get-Process -Name llama-server -ErrorAction SilentlyContinue)
$summary['telemetry'] = [ordered]@{
    process_count = $procs.Count
    total_ws_mb = [math]::Round((($procs | Measure-Object WorkingSet64 -Sum).Sum) / 1MB, 1)
    ram_total_mb = [math]::Round($os.TotalVisibleMemorySize / 1KB, 1)
    ram_free_mb  = [math]::Round($os.FreePhysicalMemory / 1KB, 1)
    pf_used_mb = ($pf | Measure-Object CurrentUsage -Sum).Sum
    pf_peak_mb  = ($pf | Measure-Object PeakUsage -Sum).Sum
}

Write-Host "--- $spec ---"
Write-Host ("A server gen      = {0} tok/s" -f $summary.A_server_generation_tok_s)
Write-Host ("B end-to-end      = {0} tok/s" -f $summary.B_client_end_to_end_tok_s)
Write-Host ("C useful          = {0} tok/s  ({1}/{2} correct)" -f $summary.C_useful_tok_s, $correct.Count, $all.Count)
Write-Host ("D useful jobs     = {0} jobs/s" -f $summary.D_useful_jobs_per_s)
Write-Host ("E per-stream mean = {0} tok/s" -f $summary.E_aggregate_stream_tok_s)
Write-Host ("prompt share      = {0}%" -f $summary.totals.prompt_processing_share_pct)

$summary | ConvertTo-Json -Depth 6 | Set-Content -Path (Join-Path $outDir "task_$spec.json") -Encoding UTF8
$all | ConvertTo-Json -Depth 5 | Set-Content -Path (Join-Path $outDir "taskraw_$spec.json") -Encoding UTF8

Stop-All
Write-Host "=== DONE $spec ==="