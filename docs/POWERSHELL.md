# Windows PowerShell

TankOpenCode includes a native PowerShell launcher and a small C# loopback
bridge. It supports SOCKS5 and HTTP upstream proxies, optional authentication,
proxy checks, remembered non-secret settings, and OpenCode arguments.

## Requirements

- Windows PowerShell 5.1 or PowerShell 7.
- OpenCode's Windows executable installed and available on `PATH`, or supplied
  with `-OpenCodePath`.
- No third-party PowerShell modules. PowerShell compiles
  `TankOpenCodeBridge.cs` in memory on the first run.

## Run from a checkout

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\powershell\TankOpenCode.ps1
```

The script asks which proxy type to use, then prompts for its address and
port. It asks whether credentials are needed; choose **No** to skip the
username and password prompts. The password prompt uses a `SecureString` and
does not echo input.

## Install for the current Windows user

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\powershell\install.ps1
```

The installer copies the launcher, bridge, command shim, and installer to
`%LOCALAPPDATA%\Programs\TankOpenCode`, then adds that directory to the
current user's `PATH`. Open a new terminal and run `tankopencode`.

Uninstall from a new PowerShell window:

```powershell
powershell -ExecutionPolicy Bypass `
  -File "$env:LOCALAPPDATA\Programs\TankOpenCode\install.ps1" -Uninstall
```

User preferences in `%APPDATA%\TankOpenCode\config.json` are kept when the
launcher is uninstalled.

## Command-line use

```powershell
# Unauthenticated SOCKS5
TankOpenCode.ps1 -Type socks5 -ProxyHost 127.0.0.1 -Port 1080 -NoAuth

# Authenticated HTTP proxy; the script prompts for the password
TankOpenCode.ps1 -Type http -ProxyHost proxy.example.com -Port 8080 `
  -Username alice -OpenCodeArgs @('run', '-m', 'provider/model')

# Read a password from the first stdin line
Get-Content -Raw .\proxy-password.txt | `
  powershell.exe -NoProfile -ExecutionPolicy Bypass `
    -File .\powershell\TankOpenCode.ps1 -Type http `
    -ProxyHost proxy.example.com -Port 8080 -Username alice -PasswordStdin

# Skip the connection test and remembered settings
TankOpenCode.ps1 -NoTest -NoRemember
```

Arguments passed in `-OpenCodeArgs` are appended after OpenCode's
`--standalone` flag. For example:

```powershell
-OpenCodeArgs @('run', '-m', 'provider/model', 'summarize this project')
```

Use `-OpenCodePath C:\path\to\opencode.exe` if OpenCode is not on `PATH`.
`-Password` accepts a PowerShell `SecureString`; the interactive prompt or
`-PasswordStdin` is usually more convenient.

## How the Windows bridge works

The C# helper is compiled in memory and binds an HTTP proxy to `127.0.0.1` on
a temporary port. The launcher sets `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`
and their lowercase forms on the OpenCode process, and starts OpenCode with
`--standalone`. HTTPS uses CONNECT through the selected proxy. Plain HTTP is
forwarded as an absolute-form request to HTTP proxies, or through a SOCKS5
tunnel to SOCKS5 proxies. Domain names are passed to the SOCKS5 proxy so it can
resolve them remotely.

The helper uses only .NET socket and stream APIs available in Windows
PowerShell 5.1 and PowerShell 7. The PowerShell launcher was added to the
repository here; this Linux build environment does not include PowerShell, so
the Windows script still needs a native Windows/PowerShell runtime check.

## Options

| Parameter | Purpose |
|---|---|
| `-Type socks5\|http` | Select upstream proxy type |
| `-ProxyHost HOST` | Proxy host name or IP address |
| `-Port PORT` | Proxy TCP port |
| `-Username USER` | Proxy username; enables authentication |
| `-Password SECURESTRING` | Supply a PowerShell `SecureString` password |
| `-PasswordStdin` | Read the password from standard input |
| `-NoAuth` | Skip authentication |
| `-NoTest` | Skip the proxy connection check |
| `-NoRemember` | Do not read or save preferences |
| `-Yes` | Skip the launch confirmation |
| `-TestTarget HOST:PORT` | Connection-check target, default `opencode.ai:443` |
| `-OpenCodePath PATH` | OpenCode executable location |
| `-OpenCodeArgs ARRAY` | Arguments passed to OpenCode |
| `-Help` | Show the built-in help |

