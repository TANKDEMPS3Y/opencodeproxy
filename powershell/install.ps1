[CmdletBinding()]
param(
    [string] $InstallDir = (Join-Path $env:LOCALAPPDATA 'Programs\TankOpenCode'),
    [switch] $Uninstall
)

$ErrorActionPreference = 'Stop'
$InstallDir = [IO.Path]::GetFullPath($InstallDir)

if ($Uninstall) {
    if (Test-Path -LiteralPath $InstallDir) { Remove-Item -LiteralPath $InstallDir -Recurse -Force }
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    if ($userPath) {
        $parts = @($userPath -split ';' | Where-Object { $_ -and ([IO.Path]::GetFullPath($_).TrimEnd('\') -ne $InstallDir.TrimEnd('\')) })
        [Environment]::SetEnvironmentVariable('Path', ($parts -join ';'), 'User')
    }
    Write-Host "Removed TankOpenCode from $InstallDir. Open a new PowerShell window to refresh PATH."
    exit 0
}

New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
foreach ($fileName in @('TankOpenCode.ps1', 'TankOpenCodeBridge.cs', 'tankopencode.cmd', 'install.ps1')) {
    $source = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot $fileName))
    $destination = [IO.Path]::GetFullPath((Join-Path $InstallDir $fileName))
    if (-not [string]::Equals($source, $destination, [StringComparison]::OrdinalIgnoreCase)) {
        Copy-Item -LiteralPath $source -Destination $destination -Force
    }
}

$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
$entries = @()
if ($userPath) { $entries = @($userPath -split ';' | Where-Object { $_ }) }
if ($entries -notcontains $InstallDir) {
    $entries += $InstallDir
    [Environment]::SetEnvironmentVariable('Path', ($entries -join ';'), 'User')
}
$env:Path = "$InstallDir;$env:Path"

Write-Host "Installed TankOpenCode to $InstallDir" -ForegroundColor Green
Write-Host 'Run tankopencode now, or open a new PowerShell/Command Prompt window to refresh PATH.'
Write-Host 'To uninstall: powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall'
