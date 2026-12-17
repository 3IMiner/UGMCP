<#
.SYNOPSIS
    Stops the NX MCP bridge started by start-nx-bridge.ps1.

.DESCRIPTION
    The batch journal polls for .\state\stop.flag between requests, so the file is
    what asks it to finish: the bridge then removes its descriptor and the journal
    exits, taking NX with it. If NX ignores the request (a stuck call), -Force
    terminates the journal process, which is the same as closing NX.
#>
param(
    [string]$StateDirectory = (Join-Path (Split-Path -Parent $PSScriptRoot) 'state'),
    [switch]$Force,
    [int]$TimeoutSeconds = 30
)

$ErrorActionPreference = 'Stop'
$stopFile = Join-Path $StateDirectory 'stop.flag'
$descriptor = Join-Path $StateDirectory 'bridge.json'
New-Item -ItemType Directory -Force -Path $StateDirectory | Out-Null

$journal = Get-Process -Name run_journal -ErrorAction SilentlyContinue
if (-not $journal) {
    Write-Host "No run_journal process is running."
    if (Test-Path -LiteralPath $descriptor) { Remove-Item -LiteralPath $descriptor -Force }
    return
}

$port = $null
if (Test-Path -LiteralPath $descriptor) {
    try { $port = (Get-Content -LiteralPath $descriptor -Raw | ConvertFrom-Json).port } catch { }
}
Write-Host "Asking the bridge to stop (pid $($journal.Id -join ', '), port $port) ..."
Set-Content -LiteralPath $stopFile -Value 'stop' -Encoding ASCII

$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
while ((Get-Date) -lt $deadline) {
    if (-not (Get-Process -Name run_journal -ErrorAction SilentlyContinue)) { break }
    Start-Sleep -Milliseconds 500
}

if (Get-Process -Name run_journal -ErrorAction SilentlyContinue) {
    if (-not $Force) {
        throw "NX did not stop within $TimeoutSeconds s. Re-run with -Force to terminate it."
    }
    Get-Process -Name run_journal -ErrorAction SilentlyContinue | Stop-Process -Force
    Write-Host "Terminated run_journal."
}

if (Test-Path -LiteralPath $stopFile) { Remove-Item -LiteralPath $stopFile -Force }
if (Test-Path -LiteralPath $descriptor) { Remove-Item -LiteralPath $descriptor -Force }
Write-Host "Bridge stopped."
