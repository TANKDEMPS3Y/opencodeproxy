[CmdletBinding()]
param(
    [string] $RepositoryUrl = $env:TANKOPENCODE_REPOSITORY,
    [string] $Ref = $(if ($env:TANKOPENCODE_REF) { $env:TANKOPENCODE_REF } else { 'main' }),
    [string] $InstallDir = (Join-Path $env:LOCALAPPDATA 'Programs\TankOpenCode'),
    [switch] $Uninstall,
    [switch] $Help
)

$ErrorActionPreference = 'Stop'

function Show-Help {
    @'
TankOpenCode PowerShell installer

Install from a cloned repository:
  .\install.ps1

One-line remote install:
  $repo='https://github.com/OWNER/REPO'; $file=Join-Path $env:TEMP 'tankopencode-install.ps1'; `
    Set-ExecutionPolicy -Scope Process Bypass -Force; `
    Invoke-WebRequest 'https://raw.githubusercontent.com/OWNER/REPO/main/install.ps1' -OutFile $file; `
    & $file -RepositoryUrl $repo

Options:
  -RepositoryUrl URL  GitHub repository URL when this file is streamed
  -Ref REF            Branch or tag to install (default: main)
  -InstallDir DIR     Per-user installation directory
  -Uninstall          Remove the installed launcher
  -Help               Show this help
'@ | Write-Host
}

if ($Help) { Show-Help; exit 0 }

$InstallDir = [IO.Path]::GetFullPath($InstallDir)

function Remove-Installation {
    if (Test-Path -LiteralPath $InstallDir) {
        Remove-Item -LiteralPath $InstallDir -Recurse -Force
    }
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    if ($userPath) {
        $parts = @($userPath -split ';' | Where-Object {
            $_ -and ([IO.Path]::GetFullPath($_).TrimEnd('\') -ne $InstallDir.TrimEnd('\'))
        })
        [Environment]::SetEnvironmentVariable('Path', ($parts -join ';'), 'User')
    }
    Write-Host "Removed TankOpenCode from $InstallDir. Open a new terminal to refresh PATH."
}

if ($Uninstall) {
    Remove-Installation
    exit 0
}

$scriptRoot = $PSScriptRoot
$sourceRoot = $null
if ($scriptRoot -and
    (Test-Path -LiteralPath (Join-Path $scriptRoot 'powershell\TankOpenCode.ps1')) -and
    (Test-Path -LiteralPath (Join-Path $scriptRoot 'powershell\TankOpenCodeBridge.cs'))) {
    $sourceRoot = $scriptRoot
}

$temporary = $null
try {
    if (-not $sourceRoot) {
        if ([string]::IsNullOrWhiteSpace($RepositoryUrl)) {
            throw 'This script was streamed to PowerShell. Set TANKOPENCODE_REPOSITORY or pass -RepositoryUrl.'
        }
        $RepositoryUrl = $RepositoryUrl.TrimEnd('/') -replace '\.git$', ''
        $archiveUrl = if ($RepositoryUrl.EndsWith('.zip')) {
            $RepositoryUrl
        } else {
            "$RepositoryUrl/archive/refs/heads/$Ref.zip"
        }
        $temporary = Join-Path ([IO.Path]::GetTempPath()) ("tankopencode-install-" + [Guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $temporary -Force | Out-Null
        $archive = Join-Path $temporary 'source.zip'
        Write-Host "Downloading TankOpenCode from $RepositoryUrl ($Ref)..."
        if ($PSVersionTable.PSEdition -eq 'Desktop') {
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        }
        Invoke-WebRequest -UseBasicParsing -Uri $archiveUrl -OutFile $archive
        Expand-Archive -LiteralPath $archive -DestinationPath $temporary -Force
        $sourceRoot = Get-ChildItem -LiteralPath $temporary -Directory |
            Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'powershell\TankOpenCode.ps1') } |
            Select-Object -First 1 -ExpandProperty FullName
        if (-not $sourceRoot) { throw 'The downloaded archive does not contain the TankOpenCode PowerShell files.' }
    }

    $innerInstaller = Join-Path $sourceRoot 'powershell\install.ps1'
    if (-not (Test-Path -LiteralPath $innerInstaller)) { throw "Missing installer: $innerInstaller" }
    & $innerInstaller -InstallDir $InstallDir
}
finally {
    if ($temporary -and (Test-Path -LiteralPath $temporary)) {
        Remove-Item -LiteralPath $temporary -Recurse -Force -ErrorAction SilentlyContinue
    }
}
