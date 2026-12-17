<#
.SYNOPSIS
Builds the NX MCP GUI bridge add-in (NxMcpGuiBridge.dll) against a local NX installation.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File nx_gui_bridge\build.ps1 -NxRoot 'C:\Program Files\Siemens\NX2312'
#>
param(
    [string]$NxRoot = $env:UGII_BASE_DIR,
    [string]$OutputDirectory = (Join-Path $PSScriptRoot 'build')
)

$ErrorActionPreference = 'Stop'
if (-not $NxRoot) {
    throw 'Set UGII_BASE_DIR or pass -NxRoot, for example C:\Program Files\Siemens\NX2312.'
}
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$managedCandidates = @(
    (Join-Path $NxRoot 'NXBIN\managed'),
    (Join-Path $NxRoot 'UGII\managed')
)
$managed = $managedCandidates | Where-Object { Test-Path -LiteralPath (Join-Path $_ 'NXOpen.dll') } | Select-Object -First 1
if (-not $managed) {
    throw "NXOpen.dll not found under: $($managedCandidates -join ', ')"
}
foreach ($required in @($compiler, (Join-Path $managed 'NXOpen.dll'))) {
    if (-not (Test-Path -LiteralPath $required)) {
        throw "Required file not found: $required"
    }
}

New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
$output = Join-Path $OutputDirectory 'NxMcpGuiBridge.dll'
$arguments = @('/nologo', '/target:library', '/optimize+', '/warn:4', "/out:$output")
foreach ($assembly in 'NXOpen.dll', 'NXOpen.UF.dll', 'NXOpenUI.dll', 'NXOpen.Utilities.dll') {
    $arguments += "/reference:$(Join-Path $managed $assembly)"
}
$arguments += '/reference:System.Windows.Forms.dll'
$arguments += (Join-Path $PSScriptRoot 'NxMcpGuiBridge.cs')

& $compiler @arguments
if ($LASTEXITCODE -ne 0) {
    throw "csc.exe failed with exit code $LASTEXITCODE"
}
Write-Output $output

# Menu entry points: one tiny DLL per button, each with a public class named
# after its file and a parameterless public static Main(). NX's ACTIONS keyword
# takes a single token, so a button cannot pass an argument to a shared DLL.
# The buttons are REFERENCE-FREE: EntryLoader.cs (compiled into each) finds the
# bridge assembly that startup\ auto-loaded and invokes it by reflection. A
# direct /reference to the bridge would make NX resolve it from application\
# and fail with "external library error / Main".
$entryPoints = @(
    @{ Name = 'NxMcpConnect';    Method = 'Connect' },
    @{ Name = 'NxMcpDisconnect'; Method = 'Disconnect' },
    @{ Name = 'NxMcpDetails';    Method = 'Details' }
)
foreach ($entry in $entryPoints) {
    $entryOutput = Join-Path $OutputDirectory "$($entry.Name).dll"
    $entrySource = Join-Path $OutputDirectory "$($entry.Name).cs"
    $entryLoader = Join-Path $PSScriptRoot 'EntryLoader.cs'
    @"
public class $($entry.Name)
{
    public static void Main()
    {
        NxMcpEntryLoader.Invoke("$($entry.Method)");
    }
}
"@ | Set-Content -LiteralPath $entrySource -Encoding UTF8
    $entryArguments = @(
        '/nologo', '/target:library', '/optimize+', '/warn:4',
        "/out:$entryOutput",
        $entrySource,
        $entryLoader
    )
    & $compiler @entryArguments
    if ($LASTEXITCODE -ne 0) {
        throw "csc.exe failed for $($entry.Name) with exit code $LASTEXITCODE"
    }
    Write-Output $entryOutput
}
