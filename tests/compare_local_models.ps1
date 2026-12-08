# Run the frozen comparison on Windows and retain one-second host samples.
param(
    [Parameter(Mandatory)][string]$Database,
    [Parameter(Mandatory)][string]$Trials,
    [Parameter(Mandatory)][string]$Samples
)
$ErrorActionPreference = 'Stop'
$samplePath = [IO.Path]::GetFullPath($Samples)
if ((Test-Path -LiteralPath $samplePath) -or (Test-Path -LiteralPath $Trials) -or
    (Test-Path -LiteralPath $Database)) { throw 'Choose new comparison output paths.' }
Add-Type -AssemblyName System.Windows.Forms
if ([Windows.Forms.SystemInformation]::PowerStatus.PowerLineStatus -ne 'Online') {
    throw 'Connect AC power for the frozen comparison.'
}
$sampler = Start-Job -ArgumentList $samplePath -ScriptBlock {
    param($path)
    $ErrorActionPreference = 'Stop'
    Add-Type -AssemblyName System.Windows.Forms
    $free = [Diagnostics.PerformanceCounter]::new('Memory','Available MBytes')
    $reads = [Diagnostics.PerformanceCounter]::new('Memory','Pages Input/sec')
    $writes = [Diagnostics.PerformanceCounter]::new('Memory','Pages Output/sec')
    $null = $reads.NextValue()
    $null = $writes.NextValue()
    'utc,available_mib,daemon_runner_ws_bytes,pages_in_s,pages_out_s,power' |
        Set-Content -Encoding ascii -LiteralPath $path
    while ($true) {
        Start-Sleep -Seconds 1
        $ws = (Get-Process -Name 'ollama','llama-server','ollama_llama_server' -ErrorAction SilentlyContinue |
            Measure-Object WorkingSet64 -Sum).Sum
        $line = [string]::Format([Globalization.CultureInfo]::InvariantCulture,
            '{0:o},{1},{2},{3:F2},{4:F2},{5}', [datetime]::UtcNow, $free.NextValue(),
            [long]$ws, $reads.NextValue(), $writes.NextValue(),
            [Windows.Forms.SystemInformation]::PowerStatus.PowerLineStatus)
        Add-Content -Encoding ascii -LiteralPath $path -Value $line
    }
}
try {
    for ($i=0; $i -lt 30 -and !(Test-Path -LiteralPath $samplePath); $i++) {
        Start-Sleep -Seconds 1
    }
    if (!(Test-Path -LiteralPath $samplePath)) { throw 'Memory sampler did not start.' }
    $env:PYTHONPATH='.'
    $env:OPSPILOT_LOCAL_MODEL='1'
    # The MCP SDK emits ordinary request logs on stderr. Use the Python exit status.
    $ErrorActionPreference='Continue'
    & .\.venv\Scripts\python.exe tests/combined_model_benchmark.py $Database $Trials --compare
    $result=$LASTEXITCODE
    $ErrorActionPreference='Stop'
    if ($sampler.State -ne 'Running') { throw 'Memory sampler stopped early.' }
} finally {
    Stop-Job $sampler
    Receive-Job $sampler
    Remove-Job $sampler
}
exit $result
