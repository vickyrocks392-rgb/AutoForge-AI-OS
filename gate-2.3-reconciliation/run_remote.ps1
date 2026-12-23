
$ErrorActionPreference = 'Stop'
$server = 'C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_llama_hp\bin\llama-server.exe'
$model = 'C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_qwen2.5-coder-0.5b-q4_k_m.gguf'
$port = 19400
$apiKey = 'sk-autoforge-gate2-test'

function Stop-Llama {
    Get-Process llama-server -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
}

function Wait-Healthy {
    $deadline = (Get-Date).AddSeconds(30)
    while ((Get-Date) -lt $deadline) {
        try {
            $res = Invoke-RestMethod -Uri "http://127.0.0.1:$port/health" -TimeoutSec 2
            if ($res.status -eq 'ok') { return $true }
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
    return $false
}

function Get-SysTelemetry {
    $os = Get-CimInstance Win32_OperatingSystem
    $cpu = (Get-Counter '\Processor(_Total)\% Processor Time').CounterSamples.CookedValue
    $pf = Get-CimInstance Win32_PageFileUsage
    $p = @(Get-Process -Name llama-server -ErrorAction SilentlyContinue)
    $ws = @($p | Measure-Object WorkingSet64 -Sum).Sum
    return [pscustomobject]@{
        cpu = $cpu
        ram_total_mb = [math]::Round($os.TotalVisibleMemorySize / 1KB, 2)
        ram_free_mb = [math]::Round($os.FreePhysicalMemory / 1KB, 2)
        ram_used_mb = [math]::Round(($os.TotalVisibleMemorySize - $os.FreePhysicalMemory) / 1KB, 2)
        ws_mb = [math]::Round($ws / 1MB, 2)
        pf_used_mb = ($pf | Measure-Object CurrentUsage -Sum).Sum
    }
}

function Invoke-Completion($prompt, $maxTokens=64) {
    $headers = @{
        'Authorization' = "Bearer $apiKey"
        'Content-Type' = 'application/json'
    }
    $body = @{
        prompt = $prompt
        n_predict = $maxTokens
        temperature = 0
        seed = 42
        stream = $false
    } | ConvertTo-Json
    
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $r = Invoke-RestMethod -Uri "http://127.0.0.1:$port/completion" -Method Post -Headers $headers -Body $body -TimeoutSec 60
    $sw.Stop()
    
    $wallSec = $sw.ElapsedMilliseconds / 1000.0
    $genTokens = $r.timings.predicted_n
    $genMs = $r.timings.predicted_ms
    $promptTokens = $r.timings.prompt_n
    $promptMs = $r.timings.prompt_ms
    
    $serverGenTokS = if ($genMs -gt 0) { $genTokens / ($genMs / 1000.0) } else { 0 }
    $clientWallTokS = if ($wallSec -gt 0) { $genTokens / $wallSec } else { 0 }
    
    return [pscustomobject]@{
        wall_duration_s = $wallSec
        prompt_tokens = $promptTokens
        gen_tokens = $genTokens
        prompt_ms = $promptMs
        gen_ms = $genMs
        server_gen_tok_s = $serverGenTokS
        client_wall_tok_s = $clientWallTokS
        raw_response = $r.content
        timings = $r.timings
    }
}

function Invoke-ChatCompletion($prompt, $maxTokens=64) {
    $headers = @{
        'Authorization' = "Bearer $apiKey"
        'Content-Type' = 'application/json'
    }
    $body = @{
        messages = @(@{ role = 'user'; content = $prompt })
        max_tokens = $maxTokens
        temperature = 0
        seed = 42
    } | ConvertTo-Json
    
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $r = Invoke-RestMethod -Uri "http://127.0.0.1:$port/v1/chat/completions" -Method Post -Headers $headers -Body $body -TimeoutSec 60
    $sw.Stop()
    
    $wallSec = $sw.ElapsedMilliseconds / 1000.0
    $genTokens = $r.timings.predicted_n
    $genMs = $r.timings.predicted_ms
    $promptTokens = $r.timings.prompt_n
    $promptMs = $r.timings.prompt_ms
    
    $serverGenTokS = if ($genMs -gt 0) { $genTokens / ($genMs / 1000.0) } else { 0 }
    $clientWallTokS = if ($wallSec -gt 0) { $genTokens / $wallSec } else { 0 }
    
    return [pscustomobject]@{
        wall_duration_s = $wallSec
        prompt_tokens = $promptTokens
        gen_tokens = $genTokens
        prompt_ms = $promptMs
        gen_ms = $genMs
        server_gen_tok_s = $serverGenTokS
        client_wall_tok_s = $clientWallTokS
        raw_response = $r.choices[0].message.content
        timings = $r.timings
    }
}

$gate22Prompts = @(
    @{ id = 'A_execution_log'; prompt = 'Classify this execution log as PASS, WARN, or FAIL. Return JSON with keys category and reason. Log: worker heartbeat delayed 2.5 seconds; no exception.' },
    @{ id = 'B_workflow_metadata'; prompt = 'Extract metadata from this workflow request. Return JSON with keys intent, priority, and requires_review. Request: "Please review the authentication service before release; do not deploy yet."' },
    @{ id = 'C_test_failure'; prompt = 'Classify this test failure as ASSERTION, IMPORT, TIMEOUT, or UNKNOWN. Return JSON with keys category and next_step. Failure: ModuleNotFoundError: No module named jwt.' },
    @{ id = 'D_escalation'; prompt = 'Decide whether a larger model is needed. Return JSON with keys escalate (true or false) and reason. Task: summarize a four-line execution log; no security, architecture, planning, repair, or code-review decision is involved.' }
)

$gate23SysPrompt = 'The dispatcher selected TASK_CLASS=execution_log. Return exactly one compact JSON object and nothing else. Use exactly two keys: label and action. Do not output task_class, confidence, Markdown, prose, or any other key. Allowed labels: success|dependency_failure|timeout|worker_crash. Allowed actions: none|retry|human. Label success for completed work; dependency_failure for refused/DNS/upstream dependency; timeout for deadline/request timeout; worker_crash for panic/fatal/segfault/process exit. Action none for success, retry for dependency_failure or timeout, human for worker_crash. Example format: {"label":"success","action":"none"}'
$gate23Input = "INPUT:\nINFO worker started\nINFO job completed\nSTATUS=completed"
$gate23FullPrompt = "$gate23SysPrompt`n`n$gate23Input"

$out = [ordered]@{}

# -------------------------------------------------------------
# 1. Gate 2.2 exact reproduction: 4 threads, raw completion API
# -------------------------------------------------------------
Write-Host 'Starting Test 1: Gate 2.2 configuration (4 threads, raw completion)'
Stop-Llama
$cmd1 = "cmd.exe /c `"`"$server`" -m `"`"$model`"`" --host 127.0.0.1 --port $port -c 2048 -t 4 -tb 4 -np 1 --api-key $apiKey --temp 0 --seed 42 > C:\Users\autoforge\reconcile\s1.log 2>&1`""
Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine=$cmd1} | Out-Null
if (-not (Wait-Healthy)) { throw 'Server 1 failed to start' }

# Warmup
Invoke-Completion 'Hello' 10 | Out-Null

$g22Runs = @()
foreach ($p in $gate22Prompts) {
    1..3 | ForEach-Object {
        $res = Invoke-Completion $p.prompt 64
        $res | Add-Member -NotePropertyName prompt_id -NotePropertyValue $p.id
        $res | Add-Member -NotePropertyName rep -NotePropertyValue $_
        $g22Runs += $res
        Start-Sleep -Milliseconds 200
    }
}
$out['gate22_raw_completion_4t'] = @{
    runs = $g22Runs
    telemetry = (Get-SysTelemetry)
}

# -------------------------------------------------------------
# 2. Gate 2.2 chat completions reproduction: 4 threads, v1/chat/completions
# -------------------------------------------------------------
Write-Host 'Starting Test 2: Gate 2.2 chat completions (4 threads, /v1/chat/completions)'
$g22ChatRuns = @()
foreach ($p in $gate22Prompts) {
    1..3 | ForEach-Object {
        $res = Invoke-ChatCompletion $p.prompt 64
        $res | Add-Member -NotePropertyName prompt_id -NotePropertyValue $p.id
        $res | Add-Member -NotePropertyName rep -NotePropertyValue $_
        $g22ChatRuns += $res
        Start-Sleep -Milliseconds 200
    }
}
$out['gate22_chat_completion_4t'] = @{
    runs = $g22ChatRuns
    telemetry = (Get-SysTelemetry)
}

# -------------------------------------------------------------
# 3. Gate 2.3 Task on 4-thread server: 4 threads, Gate 2.3 prompt
# -------------------------------------------------------------
Write-Host 'Starting Test 3: Gate 2.3 Task on 4-thread server'
$g23Task4tRuns = @()
1..3 | ForEach-Object {
    $res = Invoke-ChatCompletion $gate23FullPrompt 64
    $res | Add-Member -NotePropertyName task_id -NotePropertyValue 'E001'
    $res | Add-Member -NotePropertyName rep -NotePropertyValue $_
    $g23Task4tRuns += $res
    Start-Sleep -Milliseconds 200
}
$out['gate23_task_on_4t'] = @{
    runs = $g23Task4tRuns
    telemetry = (Get-SysTelemetry)
}
Stop-Llama

# -------------------------------------------------------------
# 4. Gate 2.3-final 1-worker configuration: 1 thread, -cb, --no-cache-prompt, etc.
# -------------------------------------------------------------
Write-Host 'Starting Test 4: Gate 2.3-final 1-worker configuration (1 thread)'
$cmd4 = "cmd.exe /c `"`"$server`" -m `"`"$model`"`" --host 127.0.0.1 --port $port -c 2048 -t 1 -tb 1 -np 1 -cb --no-warmup --no-cache-prompt --flash-attn off --api-key $apiKey --seed 42 --temp 0 --top-k 1 --metrics > C:\Users\autoforge\reconcile\s4.log 2>&1`""
Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine=$cmd4} | Out-Null
if (-not (Wait-Healthy)) { throw 'Server 4 failed to start' }

$g23Task1tRuns = @()
1..3 | ForEach-Object {
    $res = Invoke-ChatCompletion $gate23FullPrompt 64
    $res | Add-Member -NotePropertyName task_id -NotePropertyValue 'E001'
    $res | Add-Member -NotePropertyName rep -NotePropertyValue $_
    $g23Task1tRuns += $res
    Start-Sleep -Milliseconds 200
}

$g22Short1tRuns = @()
foreach ($p in $gate22Prompts) {
    1..3 | ForEach-Object {
        $res = Invoke-ChatCompletion $p.prompt 64
        $res | Add-Member -NotePropertyName prompt_id -NotePropertyValue $p.id
        $res | Add-Member -NotePropertyName rep -NotePropertyValue $_
        $g22Short1tRuns += $res
        Start-Sleep -Milliseconds 200
    }
}

$out['gate23_task_on_1t'] = @{
    runs = $g23Task1tRuns
    telemetry = (Get-SysTelemetry)
}
$out['gate22_short_on_1t'] = @{
    runs = $g22Short1tRuns
    telemetry = (Get-SysTelemetry)
}
Stop-Llama

$outJson = $out | ConvertTo-Json -Depth 10
[System.IO.File]::WriteAllText('C:\Users\autoforge\reconcile\reconciliation_results.json', $outJson, [System.Text.Encoding]::UTF8)
Write-Host 'COMPLETED RECONCILIATION SUITE'
