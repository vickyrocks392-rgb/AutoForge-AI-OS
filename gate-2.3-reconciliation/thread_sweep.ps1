$ErrorActionPreference = 'Stop'
$server = 'C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_llama_hp\bin\llama-server.exe'
$model  = 'C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_qwen2.5-coder-0.5b-q4_k_m.gguf'
$port   = 19500
$apiKey = 'sk-autoforge-reconcile2'
$outDir = 'C:\Users\autoforge\reconcile2'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

function Stop-Llama {
    Get-Process llama-server -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
}

function Wait-Healthy {
    $deadline = (Get-Date).AddSeconds(60)
    while ((Get-Date) -lt $deadline) {
        try {
            $res = Invoke-RestMethod -Uri "http://127.0.0.1:$port/health" -TimeoutSec 2
            if ($res.status -eq 'ok') { return $true }
        } catch { Start-Sleep -Milliseconds 500 }
    }
    return $false
}

function Invoke-Completion($prompt, $maxTokens, $long) {
    $headers = @{ 'Authorization' = "Bearer $apiKey"; 'Content-Type' = 'application/json' }
    $body = @{
        prompt = $prompt
        n_predict = $maxTokens
        temperature = 0
        seed = 42
        stream = $false
    }
    if ($long) { $body['ignore_eos'] = $true }
    $json = $body | ConvertTo-Json

    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $r = Invoke-RestMethod -Uri "http://127.0.0.1:$port/completion" -Method Post -Headers $headers -Body $json -TimeoutSec 300
    $sw.Stop()
    $wallSec = $sw.ElapsedMilliseconds / 1000.0

    $t = $r.timings
    return [pscustomobject]@{
        wall_duration_s = $wallSec
        prompt_tokens = $t.prompt_n
        gen_tokens = $t.predicted_n
        prompt_ms = $t.prompt_ms
        gen_ms = $t.predicted_ms
        native_predicted_per_second = $t.predicted_per_second
        native_predicted_per_token_ms = $t.predicted_per_token_ms
        prompt_per_second = $t.prompt_per_second
        derived_gen_tok_s = $(if ($t.predicted_ms -gt 0) { $t.predicted_n / ($t.predicted_ms / 1000.0) } else { 0 })
        client_wall_tok_s = $(if ($wallSec -gt 0) { $t.predicted_n / $wallSec } else { 0 })
        stop_type = $r.stop_type
    }
}

function Start-Server($threads, $logname) {
    $log = Join-Path $outDir $logname
    $err = Join-Path $outDir ($logname + '.err')
    $argList = @('-m', $model, '--host', '127.0.0.1', '--port', $port, '-c', '2048',
                 '-t', $threads, '-tb', $threads, '-np', '1', '--api-key', $apiKey,
                 '--temp', '0', '--seed', '42')
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $p = Start-Process -FilePath $server -ArgumentList $argList -RedirectStandardOutput $log -RedirectStandardError $err -WindowStyle Hidden -PassThru
    if (-not (Wait-Healthy)) {
        Write-Host "SERVER FAILED t=$threads"
        Get-Content $log -ErrorAction SilentlyContinue | Select-Object -Last 20
        Get-Content $err -ErrorAction SilentlyContinue | Select-Object -Last 20
        throw "server failed t=$threads"
    }
    $sw.Stop()
    return [math]::Round($sw.ElapsedMilliseconds / 1000.0, 3)
}


$gate22 = @(
    @{ id='A'; prompt='Classify this execution log as PASS, WARN, or FAIL. Return JSON with keys category and reason. Log: worker heartbeat delayed 2.5 seconds; no exception.' },
    @{ id='B'; prompt='Extract metadata from this workflow request. Return JSON with keys intent, priority, and requires_review. Request: "Please review the authentication service before release; do not deploy yet."' },
    @{ id='C'; prompt='Classify this test failure as ASSERTION, IMPORT, TIMEOUT, or UNKNOWN. Return JSON with keys category and next_step. Failure: ModuleNotFoundError: No module named jwt.' },
    @{ id='D'; prompt='Decide whether a larger model is needed. Return JSON with keys escalate (true or false) and reason. Task: summarize a four-line execution log; no security, architecture, planning, repair, or code-review decision is involved.' }
)
$longPrompt = 'Count from 1 to 400 in order, separated by single spaces, with no other text.'

$threadsToTest = $args[0]
if (-not $threadsToTest) { $threadsToTest = 4 }

foreach ($t in @($threadsToTest -split ',')) {
    Write-Host "=== THREAD CONFIG: t=$t ==="
    Stop-Llama
    $loadS = Start-Server $t "server_t$t.log"
    Write-Host "load_s=$loadS"

    Invoke-Completion 'Hello' 10 $false | Out-Null

    $exact = @()
    foreach ($p in $gate22) {
        1..2 | ForEach-Object {
            $res = Invoke-Completion $p.prompt 64 $false
            $res | Add-Member -NotePropertyName prompt_id -NotePropertyValue $p.id
            $res | Add-Member -NotePropertyName rep -NotePropertyValue $_
            $exact += $res
        }
    }

    $sustained = @()
    1..2 | ForEach-Object {
        $res = Invoke-Completion $longPrompt 256 $true
        $res | Add-Member -NotePropertyName rep -NotePropertyValue $_
        $sustained += $res
    }

    $os = Get-CimInstance Win32_OperatingSystem
    $pf = Get-CimInstance Win32_PageFileUsage
    $ws = @(Get-Process -Name llama-server -ErrorAction SilentlyContinue | Measure-Object WorkingSet64 -Sum).Sum

    $rec = [ordered]@{
        threads = [int]$t
        server_load_seconds = $loadS
        gate22_exact_prompts = $exact
        sustained_256tok = $sustained
        telemetry = [ordered]@{
            ram_total_mb = [math]::Round($os.TotalVisibleMemorySize / 1KB, 2)
            ram_free_mb  = [math]::Round($os.FreePhysicalMemory / 1KB, 2)
            ws_mb = [math]::Round($ws / 1MB, 2)
            pf_used_mb = ($pf | Measure-Object CurrentUsage -Sum).Sum
            pf_peak_mb  = ($pf | Measure-Object PeakUsage -Sum).Sum
        }
    }
    $rec | ConvertTo-Json -Depth 8 | Set-Content -Path (Join-Path $outDir "sweep_t$t.json") -Encoding UTF8

    Write-Host "t=$t exact_native: $(($exact | ForEach-Object { [math]::Round($_.native_predicted_per_second,3) }) -join ', ')"
    Write-Host "t=$t sust_native: $(($sustained | ForEach-Object { [math]::Round($_.native_predicted_per_second,3) }) -join ', ')"
    Write-Host "t=$t prompt_per_s: $(($exact | ForEach-Object { [math]::Round($_.prompt_per_second,1) }) -join ', ')"
}

Stop-Llama
Write-Host 'CONFIG COMPLETE'
