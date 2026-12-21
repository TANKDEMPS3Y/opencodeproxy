<div align="center">

# TankOpenCode

### Use OpenCode through the proxy you choose.

A clean, interactive launcher for **SOCKS5** and **HTTP** proxies on Linux and
Windows PowerShell — with optional authentication, a local proxy bridge, and
one-command installation.

[![Linux](https://img.shields.io/badge/Linux-supported-2ea44f?logo=linux&logoColor=white)](https://github.com/TANKDEMPS3Y/opencodeproxy)
[![PowerShell](https://img.shields.io/badge/PowerShell-supported-2671be?logo=powershell&logoColor=white)](https://github.com/TANKDEMPS3Y/opencodeproxy/tree/main/powershell)
[![Version](https://img.shields.io/badge/version-1.1.0-6f42c1)](https://github.com/TANKDEMPS3Y/opencodeproxy)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

</div>

---

## What is TankOpenCode?

TankOpenCode starts OpenCode through the proxy server you select. It asks for:

1. **Proxy type:** SOCKS5 or HTTP
2. **Proxy address and port**
3. **Optional username and password**
4. **Launch confirmation**

If your proxy does not require authentication, choose **No** and the username
and password prompts are skipped.

```text
┌────────────────────────┐       HTTP_PROXY / HTTPS_PROXY       ┌──────────────────────┐
│ OpenCode + child tools │ ───────────────────────────────────► │ Local bridge         │
└────────────────────────┘                                     │ 127.0.0.1:<port>     │
                                                               └──────────┬───────────┘
                                                                          │
                                             SOCKS5 or HTTP CONNECT       │
                                                                          ▼
                                                               ┌──────────────────────┐
                                                               │ Selected proxy      │
                                                               └──────────┬───────────┘
                                                                          ▼
                                                                    Internet
```

## Features

- SOCKS5 and HTTP upstream proxies
- Optional username/password authentication
- Skip authentication for open proxies
- Passwords are not saved in the preferences file
- Passwords are not placed in the OpenCode command line
- Connectivity check before launch
- Retry, continue, or cancel when the proxy test fails
- OpenCode starts in standalone mode by default
- Proxy-side DNS for SOCKS5 host names
- Full-screen Linux terminal UI with `whiptail`/`dialog`
- Plain Linux prompt fallback when those tools are unavailable
- Native PowerShell launcher for Windows
- Debian package and generic Linux installer
- One-command installation directly from this GitHub repository

## Install on Linux

### Recommended: one command

Run this command in a Linux terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/TANKDEMPS3Y/opencodeproxy/main/install.sh | sudo bash
```

This will:

- download the current `main` branch from GitHub;
- install TankOpenCode under `/usr/local`;
- install the `tankopencode` command;
- install documentation, the man page, and shell completion.

After installation, run:

```bash
tankopencode
```

### Install only for your user

This version does not need `sudo`:

```bash
curl -fsSL https://raw.githubusercontent.com/TANKDEMPS3Y/opencodeproxy/main/install.sh | bash -s -- --user
```

If `~/.local/bin` is not on your `PATH`, add it once:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

To keep that change after reboot, add the same line to `~/.bashrc` or
`~/.zshrc`.

### Install from a downloaded Debian package

```bash
sudo apt install ./dist/tankopencode_1.1.0_all.deb
```

## Install on Windows PowerShell

Open PowerShell and run this one command:

```powershell
Set-ExecutionPolicy -Scope Process Bypass -Force; Invoke-Expression (Invoke-RestMethod 'https://raw.githubusercontent.com/TANKDEMPS3Y/opencodeproxy/main/install.ps1')
```

This installs TankOpenCode for the current Windows user under:

```text
%LOCALAPPDATA%\Programs\TankOpenCode
```

It also adds the installation folder to the user's `PATH`. Close PowerShell,
open a **new** PowerShell window, and run:

```powershell
tankopencode
```

No administrator account is required for the PowerShell installation.

> OpenCode must already be installed and available on `PATH`, or you can pass
> its path with the launcher options described below.

## First run

Run:

```text
tankopencode
```

Then answer the prompts:

```text
1. Choose SOCKS5 or HTTP
2. Enter the proxy host or IP address
3. Enter the proxy port
4. Answer whether authentication is required
5. Enter username/password if needed
6. Confirm the launch
```

For an unauthenticated proxy, answer **No** at step 4.

## Examples

### Linux: unauthenticated SOCKS5

```bash
tankopencode --type socks5 --host 127.0.0.1 --port 1080 --no-auth
```

### Linux: authenticated HTTP proxy

```bash
printf '%s\n' "$PROXY_PASSWORD" | \
  tankopencode \
    --type http \
    --host proxy.example.com \
    --port 8080 \
    --username alice \
    --password-stdin
```

### Linux: pass an OpenCode command

```bash
tankopencode -- run -m opencode/big-pickle "summarize this project"
```

### PowerShell: unauthenticated SOCKS5

```powershell
TankOpenCode.ps1 -Type socks5 -ProxyHost 127.0.0.1 -Port 1080 -NoAuth
```

### PowerShell: authenticated HTTP proxy

```powershell
TankOpenCode.ps1 `
  -Type http `
  -ProxyHost proxy.example.com `
  -Port 8080 `
  -Username alice `
  -OpenCodeArgs @('run', '-m', 'opencode/big-pickle')
```

The PowerShell launcher hides the password while you type it.

## How traffic is routed

TankOpenCode starts a small HTTP bridge listening only on `127.0.0.1`.
OpenCode receives these proxy variables:

```text
HTTP_PROXY=http://127.0.0.1:<bridge-port>
HTTPS_PROXY=http://127.0.0.1:<bridge-port>
ALL_PROXY=http://127.0.0.1:<bridge-port>
NO_PROXY=127.0.0.1,localhost,::1
```

The bridge then forwards traffic through the selected upstream proxy:

- **SOCKS5:** SOCKS5 CONNECT with optional username/password authentication
- **HTTP HTTPS traffic:** HTTP CONNECT with optional Basic authentication
- **HTTP traffic:** absolute-form HTTP forwarding through the HTTP proxy

OpenCode starts with `--standalone` by default. This prevents an already
running OpenCode background service from bypassing the selected proxy.

## Security

- The bridge listens on loopback only.
- Passwords are kept in memory while the launcher is running.
- Passwords are not saved in the preferences file.
- Passwords are not placed in the OpenCode command line.
- The Linux `TANKOPENCODE_PASSWORD` environment variable is removed before
  OpenCode starts.
- Only the proxy type, host, port, and username may be remembered.

Do not put a real proxy password directly into a shell command or Git commit.

## Useful options

### Linux

| Option | Description |
|---|---|
| `--type socks5\|http` | Select the proxy protocol |
| `--host HOST` | Proxy host or IP address |
| `--port PORT` | Proxy port |
| `--username USER` | Proxy username |
| `--password-stdin` | Read the password from standard input |
| `--no-auth` | Skip authentication |
| `--no-test` | Skip the connectivity test |
| `--test-target HOST:PORT` | Destination used by the connectivity test |
| `--opencode PATH` | Path to the OpenCode executable |
| `--no-remember` | Do not read or save preferences |
| `--plain` | Use plain prompts instead of `whiptail`/`dialog` |
| `--dry-run` | Print the launch configuration as JSON |
| `--verbose` | Enable diagnostic logging |

### PowerShell

| Parameter | Description |
|---|---|
| `-Type socks5\|http` | Select the proxy protocol |
| `-ProxyHost HOST` | Proxy host or IP address |
| `-Port PORT` | Proxy port |
| `-Username USER` | Proxy username |
| `-Password SECURESTRING` | Supply a PowerShell `SecureString` password |
| `-PasswordStdin` | Read the password from standard input |
| `-NoAuth` | Skip authentication |
| `-NoTest` | Skip the connectivity test |
| `-NoRemember` | Do not read or save preferences |
| `-TestTarget HOST:PORT` | Destination used by the connectivity test |
| `-OpenCodePath PATH` | Path to the OpenCode executable |
| `-OpenCodeArgs ARRAY` | Arguments passed to OpenCode |

## Preferences and logs

Linux preferences:

```text
~/.config/tankopencode/config.json
```

Windows preferences:

```text
%APPDATA%\TankOpenCode\config.json
```

Passwords are never stored. Diagnostic logs on Linux are written to:

```text
~/.local/state/tankopencode/tankopencode.log
```

## Uninstall

### Linux

```bash
sudo /usr/local/bin/tankopencode --help
curl -fsSL https://raw.githubusercontent.com/TANKDEMPS3Y/opencodeproxy/main/install.sh | sudo bash -s -- --uninstall
```

The second command removes the installed application but keeps your user
preferences and logs.

### Windows PowerShell

```powershell
powershell -ExecutionPolicy Bypass `
  -File "$env:LOCALAPPDATA\Programs\TankOpenCode\install.ps1" -Uninstall
```

## Repository

GitHub: [TANKDEMPS3Y/opencodeproxy](https://github.com/TANKDEMPS3Y/opencodeproxy)

Useful folders:

```text
bin/                 Linux command entry point
lib/tankopencode/    Python launcher and proxy bridge
powershell/          PowerShell launcher and .NET bridge
packaging/           Linux package builders and installer
docs/                Architecture and usage documentation
tests/               Unit and integration tests
dist/                Linux release packages and checksums
```

## Development

```bash
make check
make test
make dist
make github-zip
```

The test suite runs locally without requiring an external proxy. The optional
end-to-end test uses a real OpenCode installation and network access.

## License

MIT — see [LICENSE](LICENSE).
