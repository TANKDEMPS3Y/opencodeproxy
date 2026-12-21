[CmdletBinding()]
param(
    [ValidateSet('socks5', 'http')]
    [string] $Type,

    [string] $ProxyHost,

    [ValidateRange(1, 65535)]
    [int] $Port,

    [string] $Username,

    [Security.SecureString] $Password,

    [switch] $PasswordStdin,
    [switch] $NoAuth,
    [switch] $NoTest,
    [switch] $NoRemember,
    [switch] $Yes,
    [string] $TestTarget = 'opencode.ai:443',
    [string] $OpenCodePath,
    [string[]] $OpenCodeArgs = @(),
    [switch] $Help
)

$ErrorActionPreference = 'Stop'

function Show-Help {
    @'
TankOpenCode for PowerShell

Usage:
  .\TankOpenCode.ps1
  .\TankOpenCode.ps1 -Type socks5 -ProxyHost 127.0.0.1 -Port 1080 -NoAuth
  .\TankOpenCode.ps1 -Type http -ProxyHost proxy.example.com -Port 8080 `
      -Username alice -PasswordStdin -OpenCodeArgs @('run', '-m', 'provider/model')

Options:
  -Type socks5|http       Upstream proxy protocol
  -ProxyHost HOST         Proxy host name or IP address
  -Port PORT              Proxy TCP port
  -Username USER          Enable proxy authentication
  -Password SECURESTRING  Supply a PowerShell SecureString password
  -PasswordStdin          Read the password from the first stdin line
  -NoAuth                 Skip authentication prompts
  -NoTest                 Skip the proxy connectivity check
  -NoRemember             Do not read or write remembered preferences
  -Yes                    Skip launch confirmation
  -TestTarget HOST:PORT   Connectivity check destination
  -OpenCodePath PATH      OpenCode executable path
  -OpenCodeArgs ARRAY     Arguments passed to OpenCode, for example @('run','-m','provider/model')
  -Help                   Show this help

The script starts a loopback HTTP bridge and launches OpenCode in standalone
mode. It sets HTTP_PROXY, HTTPS_PROXY and ALL_PROXY (plus lowercase forms) so
OpenCode's traffic goes through the chosen proxy. Passwords are not saved.
'@ | Write-Host
}

function Read-RequiredValue([string] $Prompt, [string] $Default = '') {
    while ($true) {
        if ($Default) { $raw = Read-Host "$Prompt [$Default]" }
        else { $raw = Read-Host $Prompt }
        if ([string]::IsNullOrWhiteSpace($raw) -and $Default) { return $Default }
        if (-not [string]::IsNullOrWhiteSpace($raw)) { return $raw.Trim() }
        Write-Host 'A value is required.' -ForegroundColor Yellow
    }
}

function Read-YesNo([string] $Prompt, [bool] $Default = $false) {
    $hint = if ($Default) { '[Y/n]' } else { '[y/N]' }
    while ($true) {
        $answer = Read-Host "$Prompt $hint"
        if ([string]::IsNullOrWhiteSpace($answer)) { return $Default }
        if ($answer -match '^(y|yes)$') { return $true }
        if ($answer -match '^(n|no)$') { return $false }
        Write-Host 'Please enter yes or no.' -ForegroundColor Yellow
    }
}

function Convert-SecureStringToPlainText([Security.SecureString] $Value) {
    if ($null -eq $Value) { return '' }
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Value)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
}

function Convert-ToSecureString([string] $Value) {
    $secure = New-Object Security.SecureString
    foreach ($character in $Value.ToCharArray()) { $secure.AppendChar($character) }
    $secure.MakeReadOnly()
    return $secure
}

function Get-ConfigPath {
    $base = if ($env:APPDATA) { $env:APPDATA } else { Join-Path $HOME '.config' }
    return Join-Path (Join-Path $base 'TankOpenCode') 'config.json'
}

function Read-SavedConfig {
    if ($NoRemember) { return @{} }
    $path = Get-ConfigPath
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return @{} }
    try {
        $data = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
        if ($data.kind -in @('socks5', 'http') -and $data.host -and $data.port) {
            return @{
                kind = [string]$data.kind
                host = [string]$data.host
                port = [int]$data.port
                username = [string]$data.username
            }
        }
    } catch { }
    return @{}
}

function Save-Config([string] $Kind, [string] $HostName, [int] $ProxyPort, [string] $UserName) {
    if ($NoRemember) { return }
    $path = Get-ConfigPath
    $directory = Split-Path -Parent $path
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
    $data = [ordered]@{ kind = $Kind; host = $HostName; port = $ProxyPort }
    if (-not [string]::IsNullOrEmpty($UserName)) { $data.username = $UserName }
    $temporary = "$path.$PID.tmp"
    $data | ConvertTo-Json | Set-Content -LiteralPath $temporary -Encoding UTF8
    Move-Item -LiteralPath $temporary -Destination $path -Force
}

function Find-OpenCode([string] $ExplicitPath) {
    if ($ExplicitPath) {
        $resolved = Resolve-Path -LiteralPath $ExplicitPath -ErrorAction SilentlyContinue
        if ($resolved) { return $resolved.Path }
        $command = Get-Command $ExplicitPath -ErrorAction SilentlyContinue
        if ($command) { return $command.Source }
        return $null
    }
    if ($env:TANKOPENCODE_OPENCODE) {
        $resolved = Resolve-Path -LiteralPath $env:TANKOPENCODE_OPENCODE -ErrorAction SilentlyContinue
        if ($resolved) { return $resolved.Path }
    }
    $commands = Get-Command opencode.exe, opencode.cmd, opencode.bat, opencode -CommandType Application -ErrorAction SilentlyContinue
    foreach ($command in $commands) {
        if ($command.Source -match '\.(exe|cmd|bat)$') { return $command.Source }
    }
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\OpenCode\opencode.exe'),
        (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links\opencode.exe'),
        (Join-Path $env:APPDATA 'npm\opencode.cmd')
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) { return $candidate }
    }
    return $null
}

function Quote-WindowsArgument([string] $Value) {
    if ($Value.Length -gt 0 -and $Value -notmatch '[\s"]') { return $Value }
    $builder = New-Object Text.StringBuilder
    [void]$builder.Append('"')
    $slashes = 0
    foreach ($character in $Value.ToCharArray()) {
        if ($character -eq '\') { $slashes++; continue }
        if ($character -eq '"') {
            [void]$builder.Append(('\' * ($slashes * 2 + 1))).Append('"')
            $slashes = 0
            continue
        }
        if ($slashes -gt 0) { [void]$builder.Append(('\' * $slashes)); $slashes = 0 }
        [void]$builder.Append($character)
    }
    if ($slashes -gt 0) { [void]$builder.Append(('\' * ($slashes * 2))) }
    [void]$builder.Append('"')
    return $builder.ToString()
}

function Test-ProxyBridge([int] $BridgePort, [string] $Destination) {
    $match = [regex]::Match($Destination, '^\[([^\]]+)\]:(\d+)$|^([^:]+):(\d+)$')
    if (-not $match.Success) { throw "Invalid test target '$Destination'. Use host:port or [IPv6]:port." }
    if ($match.Groups[1].Success) { $hostName = $match.Groups[1].Value; $targetPort = [int]$match.Groups[2].Value }
    else { $hostName = $match.Groups[3].Value; $targetPort = [int]$match.Groups[4].Value }
    if ($targetPort -lt 1 -or $targetPort -gt 65535) { throw 'Test target port must be 1-65535.' }
    $client = New-Object Net.Sockets.TcpClient
    try {
        $client.Connect('127.0.0.1', $BridgePort)
        $stream = $client.GetStream()
        $target = if ($hostName.Contains(':')) { "[$hostName]:$targetPort" } else { "$hostName`:$targetPort" }
        $request = [Text.Encoding]::ASCII.GetBytes("CONNECT $target HTTP/1.1`r`nHost: $target`r`n`r`n")
        $stream.Write($request, 0, $request.Length)
        $stream.ReadTimeout = 30000
        $buffer = New-Object 'System.Collections.Generic.List[byte]'
        while ($buffer.Count -lt 16384) {
            $next = $stream.ReadByte()
            if ($next -lt 0) { break }
            $buffer.Add([byte]$next)
            if ($buffer.Count -ge 4 -and $buffer[$buffer.Count - 4] -eq 13 -and
                $buffer[$buffer.Count - 3] -eq 10 -and $buffer[$buffer.Count - 2] -eq 13 -and
                $buffer[$buffer.Count - 1] -eq 10) { break }
        }
        $response = [Text.Encoding]::ASCII.GetString($buffer.ToArray())
        if ($response -match '^HTTP/\S+\s+200\b') { return $true }
        Write-Host "Proxy test failed: $($response.Split("`r`n")[0])" -ForegroundColor Yellow
        return $false
    } finally { $client.Close() }
}

if ($Help) { Show-Help; exit 0 }

$saved = Read-SavedConfig
if (-not $Type) {
    Write-Host ''
    Write-Host 'TankOpenCode — choose your upstream proxy' -ForegroundColor Cyan
    Write-Host '  1) SOCKS5'
    Write-Host '  2) HTTP'
    $defaultType = if ($saved.kind) { $saved.kind } else { 'socks5' }
    while ($true) {
        $choice = Read-Host "Choose 1 or 2 [$(if ($defaultType -eq 'http') { '2' } else { '1' })]"
        if ([string]::IsNullOrWhiteSpace($choice)) { $Type = $defaultType; break }
        if ($choice -eq '1' -or $choice -eq 'socks5') { $Type = 'socks5'; break }
        if ($choice -eq '2' -or $choice -eq 'http') { $Type = 'http'; break }
        Write-Host 'Enter 1 for SOCKS5 or 2 for HTTP.' -ForegroundColor Yellow
    }
}

if (-not $ProxyHost) {
    $defaultHost = if ($saved.kind -eq $Type -and $saved.host) { $saved.host } else { '127.0.0.1' }
    $ProxyHost = Read-RequiredValue 'Proxy address' $defaultHost
}
if (-not $Port) {
    $defaultPort = if ($saved.kind -eq $Type -and $saved.port) { $saved.port } elseif ($Type -eq 'socks5') { 1080 } else { 8080 }
    $portText = Read-RequiredValue 'Proxy port' ([string]$defaultPort)
    $parsedPort = 0
    if (-not [int]::TryParse($portText, [ref]$parsedPort) -or $parsedPort -lt 1 -or $parsedPort -gt 65535) {
        throw 'Proxy port must be a number from 1 to 65535.'
    }
    $Port = $parsedPort
}
if ($ProxyHost -match '[/@\s]' -or $ProxyHost -match '://') { throw 'Enter only the proxy host, without a scheme or path.' }
if ($ProxyHost.StartsWith('[') -and $ProxyHost.EndsWith(']')) {
    $ProxyHost = $ProxyHost.Substring(1, $ProxyHost.Length - 2)
}

$passwordText = $null
if ($NoAuth) {
    if ($Username -or $Password) { throw '-NoAuth cannot be combined with -Username or -Password.' }
    $Username = $null
} elseif (-not $Username -and -not $Password -and -not $PasswordStdin -and -not $env:TANKOPENCODE_PASSWORD) {
    if (Read-YesNo 'Does this proxy require a username and password?' ([bool]$saved.username)) {
        $Username = Read-RequiredValue 'Proxy username' ([string]$saved.username)
        $Password = Read-Host 'Proxy password (input is hidden)' -AsSecureString
    }
} elseif (-not $Username -and ($Password -or $PasswordStdin -or $env:TANKOPENCODE_PASSWORD)) {
    if ($saved.username) { $Username = [string]$saved.username }
    else { $Username = Read-RequiredValue 'Proxy username' }
}

if ($PasswordStdin) {
    $passwordText = [Console]::In.ReadLine()
    if ($null -eq $passwordText) { throw 'No password was read from standard input.' }
} elseif ($Password) {
    $passwordText = Convert-SecureStringToPlainText $Password
} elseif ($env:TANKOPENCODE_PASSWORD) {
    $passwordText = $env:TANKOPENCODE_PASSWORD
}

if ($Username -and $null -eq $passwordText) {
    if ([Console]::In -and [Console]::Out -and -not [Console]::IsInputRedirected) {
        $Password = Read-Host 'Proxy password (input is hidden)' -AsSecureString
        $passwordText = Convert-SecureStringToPlainText $Password
    } else {
        throw 'Authentication needs a password. Use -PasswordStdin, $env:TANKOPENCODE_PASSWORD, or an interactive prompt.'
    }
}
if ($Type -eq 'socks5' -and $Username -and [string]::IsNullOrEmpty($passwordText)) {
    throw 'SOCKS5 authentication requires a non-empty password.'
}

$opencode = Find-OpenCode $OpenCodePath
if (-not $opencode) { throw 'OpenCode was not found. Install it or pass -OpenCodePath.' }

Add-Type -Path (Join-Path $PSScriptRoot 'TankOpenCodeBridge.cs')
$bridge = [TankOpenCode.ProxyBridge]::new($Type, $ProxyHost, $Port, $Username, $passwordText)
try {
    $bridgePort = $bridge.Start()
    if (-not $NoTest) {
        while ($true) {
            try { $ok = Test-ProxyBridge $bridgePort $TestTarget }
            catch { $ok = $false; Write-Host "Proxy test error: $($_.Exception.Message)" -ForegroundColor Yellow }
            if ($ok) { Write-Host "Proxy test passed: $TestTarget" -ForegroundColor Green; break }
            $action = Read-Host '[R]etry, [C]ontinue anyway, or [Q]uit?'
            if ($action -match '^(c|continue)$') { break }
            if ($action -match '^(q|quit)$') { exit 130 }
        }
    }

    Write-Host ''
    Write-Host 'Ready to launch OpenCode' -ForegroundColor Cyan
    Write-Host "  Proxy: $Type $ProxyHost`:$Port"
    Write-Host "  Authentication: $(if ($Username) { "username '$Username' (password hidden)" } else { 'none' })"
    Write-Host "  OpenCode: $opencode"
    Write-Host '  Mode: standalone (proxy applies to this OpenCode process)'
    if (-not $Yes) {
        $confirmation = Read-Host 'Launch now? [Y/n]'
        if ($confirmation -match '^(n|no)$') { exit 130 }
    }
    if (-not $NoRemember) { Save-Config $Type $ProxyHost $Port $Username }

    $startInfo = New-Object Diagnostics.ProcessStartInfo
    $startInfo.UseShellExecute = $false
    $allArguments = @('--standalone') + @($OpenCodeArgs)
    $quotedArguments = @($allArguments | ForEach-Object { Quote-WindowsArgument ([string]$_) })
    if ($opencode -match '\.(cmd|bat)$') {
        $startInfo.FileName = $env:ComSpec
        $commandLine = (Quote-WindowsArgument $opencode) + ' ' + ($quotedArguments -join ' ')
        $startInfo.Arguments = '/d /s /c "' + $commandLine + '"'
    } else {
        $startInfo.FileName = $opencode
        $startInfo.Arguments = ($quotedArguments -join ' ')
    }
    foreach ($key in @('HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','http_proxy','https_proxy','all_proxy','NO_PROXY','no_proxy','FTP_PROXY','ftp_proxy','SOCKS_PROXY','socks_proxy')) {
        [void]$startInfo.EnvironmentVariables.Remove($key)
    }
    $proxyUrl = "http://127.0.0.1:$bridgePort"
    foreach ($key in @('HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','http_proxy','https_proxy','all_proxy')) {
        $startInfo.EnvironmentVariables[$key] = $proxyUrl
    }
    $startInfo.EnvironmentVariables['NO_PROXY'] = '127.0.0.1,localhost,::1'
    $startInfo.EnvironmentVariables['no_proxy'] = '127.0.0.1,localhost,::1'
    $startInfo.EnvironmentVariables['NODE_USE_ENV_PROXY'] = '1'
    $startInfo.EnvironmentVariables.Remove('TANKOPENCODE_PASSWORD')
    $startInfo.EnvironmentVariables['TANKOPENCODE_ACTIVE'] = '1'

    Write-Host "TankOpenCode: $Type $ProxyHost`:$Port -> local bridge 127.0.0.1:$bridgePort"
    $process = New-Object Diagnostics.Process
    $process.StartInfo = $startInfo
    if (-not $process.Start()) { throw 'Could not start OpenCode.' }
    $process.WaitForExit()
    exit $process.ExitCode
}
finally {
    if ($bridge) { $bridge.Stop() }
}
