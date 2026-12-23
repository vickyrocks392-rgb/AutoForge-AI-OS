$ErrorActionPreference = 'Continue'
$out = @()
foreach ($c in @(
    '\Processor(_Total)\% Processor Time',
    '\Processor Information(_Total)\Processor Frequency',
    '\Processor Information(_Total)\% Processor Performance',
    '\Processor Information(_Total)\% Processor Utility'
)) {
    try {
        $s = (Get-Counter $c -SampleInterval 1 -MaxSamples 1 -ErrorAction Stop).CounterSamples
        $out += [pscustomobject]@{ counter = $c; ok = $true; value = [math]::Round($s.CookedValue,2) }
    } catch {
        $out += [pscustomobject]@{ counter = $c; ok = $false; value = $null; err = $_.Exception.Message }
    }
}
Write-Output '=== COUNTER TEST ==='
$out | Format-Table -AutoSize | Out-String | Write-Output

Write-Output '=== THERMAL TEST ==='
try {
    $t = Get-WmiObject -Namespace root\wmi -Class MSAcpi_ThermalZoneTemperature -ErrorAction Stop
    if ($t) { foreach ($z in $t) { Write-Output ($z.InstanceName + ' = ' + [math]::Round($z.CurrentTemperature/10 - 273.15,2) + ' C') } }
    else { Write-Output 'NO_THERMAL_DATA (null)' }
} catch { Write-Output ('THERMAL_ERROR: ' + $_.Exception.Message) }

Write-Output '=== CIM FREQ TEST ==='
try {
    $c = Get-CimInstance Win32_Processor
    Write-Output ('CurrentClockSpeed=' + $c.CurrentClockSpeed + ' MaxClockSpeed=' + $c.MaxClockSpeed)
} catch { Write-Output ('CIM_ERR: ' + $_.Exception.Message) }
Write-Output 'TESTDONE'
