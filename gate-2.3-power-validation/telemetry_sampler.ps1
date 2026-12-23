$ErrorActionPreference = 'Continue'
$csv = 'C:\Users\autoforge\powerval\telemetry.csv'
$deadline = (Get-Date).AddSeconds(1800)

# Fast .NET counters (no Get-Counter cmdlet 1-second spin-up)
$cpu  = New-Object System.Diagnostics.PerformanceCounter('\Processor(_Total)', '% Processor Time', $null)
$frq  = New-Object System.Diagnostics.PerformanceCounter('\Processor Information(_Total)', 'Processor Frequency', $null)
$perf = New-Object System.Diagnostics.PerformanceCounter('\Processor Information(_Total)', '% Processor Performance', $null)
$null = $cpu.NextValue(); $null = $frq.NextValue(); $null = $perf.NextValue()
Start-Sleep -Milliseconds 300

"ts,phase,cpu_pct,freq_mhz,perf_pct,thermal_thrm_c,thermal_tz01_c,battery_status,charge_pct,ram_free_mb,pf_used_mb,pf_peak_mb" | Set-Content -Path $csv -Encoding UTF8

$i = 0
while ((Get-Date) -lt $deadline) {
    $i++
    $c = 0.0; $f = 0.0; $p = 0.0
    try { $c = $cpu.NextValue(); $f = $frq.NextValue(); $p = $perf.NextValue() } catch {}

    $th1 = ''; $th2 = ''; $bs = ''; $ch = ''; $rf = ''; $pu = ''; $pp = ''
    if ($i % 5 -eq 1) {
        try {
            $tz = Get-WmiObject -Namespace root\wmi -Class MSAcpi_ThermalZoneTemperature -ErrorAction SilentlyContinue
            foreach ($z in $tz) {
                if ($z.InstanceName -match 'THRM') { $th1 = [math]::Round($z.CurrentTemperature/10 - 273.15,2) }
                if ($z.InstanceName -match 'TZ01') { $th2 = [math]::Round($z.CurrentTemperature/10 - 273.15,2) }
            }
        } catch {}
        try {
            $b = Get-WmiObject -Class Win32_Battery -ErrorAction SilentlyContinue
            if ($b) { $bs = $b.BatteryStatus; $ch = $b.EstimatedChargeRemaining }
        } catch {}
        try {
            $os = Get-CimInstance Win32_OperatingSystem
            $rf = [math]::Round($os.FreePhysicalMemory/1KB,1)
            $pf = Get-CimInstance Win32_PageFileUsage
            if ($pf) { $pu = ($pf | Measure-Object CurrentUsage -Sum).Sum; $pp = ($pf | Measure-Object PeakUsage -Sum).Sum }
        } catch {}
    }

    $line = "{0},sample,{1:N2},{2:N0},{3:N2},{4},{5},{6},{7},{8},{9},{10}" -f `
        (Get-Date).ToString('o'), $c, $f, $p, $th1, $th2, $bs, $ch, $rf, $pu, $pp
    Add-Content -Path $csv -Value $line -Encoding UTF8
    Start-Sleep -Milliseconds 1000
}
Write-Output 'SAMPLER_DONE'
