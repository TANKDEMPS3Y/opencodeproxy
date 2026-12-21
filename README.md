<div align="center">

# TankOpenCode

### OpenCode, through the proxy you choose.

An interactive launcher for **SOCKS5** and **HTTP** proxies, with optional
authentication and a local bridge that routes OpenCode traffic through them.

![Linux](https://img.shields.io/badge/Linux-supported-2ea44f?logo=linux&logoColor=white)
![PowerShell launcher](https://img.shields.io/badge/PowerShell-launcher-informational?logo=powershell&logoColor=white)
![Version](https://img.shields.io/badge/version-1.1.0-6f42c1)
![License](https://img.shields.io/badge/license-MIT-blue)

</div>

---

## What it does

Run `tankopencode` (Linux) or `TankOpenCode.ps1` (Windows). Choose a **SOCKS5**
or **HTTP** proxy, enter its address and port, and choose whether to provide
credentials. TankOpenCode checks the connection, then starts OpenCode with its
proxy environment pointed at a loopback bridge for the duration of the run.

```text
 OpenCode ── HTTP proxy variables ──► 127.0.0.1 loopback bridge
                                             │
                       ┌─────────────────────┴─────────────────────┐
                       ▼                                           ▼
                 SOCKS5 proxy                              HTTP proxy
                 optional auth                             optional Basic auth
```

## Highlights

| | Feature |
|---|---|
| 🔀 | **Two upstream types:** SOCKS5 and HTTP |
| 🔐 | **Optional authentication:** enter a username/password or skip it for an open proxy |
| 🛡️ | **Credentials stay private:** passwords are not saved in preferences or passed in OpenCode's arguments/environment |
| 🌐 | **Proxy-side DNS:** target host names are sent to the upstream proxy |
| 🧭 | **Standalone by default:** prevents an already-running OpenCode service from silently using a direct connection |
| 🧪 | **Connection check:** retry, continue, or cancel if the selected proxy cannot connect |
| 🖥️ | **Linux and Windows:** `.deb`/tarball on Linux, native PowerShell launcher on Windows |

## Quick start

### Linux

Install from this GitHub repository with one command. Replace `OWNER/REPO`
with the account and repository name you chose on GitHub:

```sh
curl -fsSL https://raw.githubusercontent.com/OWNER/REPO/main/install.sh | sudo bash -s -- --repository https://github.com/OWNER/REPO
```

This downloads the repository's `main` branch, installs the app under
`/usr/local`, and makes `tankopencode` available in new terminal sessions.
To install just for your Linux user without `sudo`, download the repository
ZIP, extract it, and run `./install.sh --user` from its folder.

For a downloaded Debian package, `sudo apt install ./dist/tankopencode_1.1.0_all.deb`
is also available.

The wizard asks for the proxy type, address, port, and whether authentication
is required. Choose **No** to skip the username and password prompts.

### Windows PowerShell

Requirements: Windows PowerShell 5.1 or PowerShell 7, and OpenCode installed
and available on `PATH`.

From a downloaded or cloned repository, you can run the installer directly:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\powershell\TankOpenCode.ps1
```

Or install directly from GitHub with one PowerShell command. Replace
`OWNER/REPO` with your GitHub account and repository name:

```powershell
$repo='https://github.com/OWNER/REPO'; $file=Join-Path $env:TEMP 'tankopencode-install.ps1'; Set-ExecutionPolicy -Scope Process Bypass -Force; Invoke-WebRequest 'https://raw.githubusercontent.com/OWNER/REPO/main/install.ps1' -OutFile $file; & $file -RepositoryUrl $repo
```

The installer puts `tankopencode.cmd` in your user programs folder and adds
that folder to your user `PATH`. Open a **new** PowerShell or Command Prompt
window and run:

```powershell
tankopencode
```

The first run compiles the bundled .NET bridge in memory. No third-party
PowerShell modules are required. The Windows source is included in this
repository; see [docs/POWERSHELL.md](docs/POWERSHELL.md) for runtime notes.

## Run OpenCode through a proxy

### Interactive

```sh
tankopencode
```

The launcher collects:

1. Proxy type: **SOCKS5** or **HTTP**.
2. Proxy host and port.
3. Optional authentication. Say **No** for proxies without authentication.
4. A final launch confirmation.

Linux uses a full-screen `whiptail`/`dialog` interface when installed and falls
back to plain prompts otherwise. PowerShell uses clear console prompts and
hidden password entry.

### Linux command-line examples

```sh
# Unauthenticated SOCKS5
tankopencode --type socks5 --host 127.0.0.1 --port 1080 --no-auth

# Authenticated HTTP proxy; read the secret from stdin
printf '%s\n' "$PROXY_PASSWORD" | \
  tankopencode --type http --host proxy.example.com --port 8080 \
               --username alice --password-stdin

# Pass arguments through to OpenCode
tankopencode -- run -m opencode/big-pickle "summarize this repository"
```

### PowerShell examples

```powershell
# Interactive wizard
.\powershell\TankOpenCode.ps1

# Unauthenticated SOCKS5
.\powershell\TankOpenCode.ps1 -Type socks5 -ProxyHost 127.0.0.1 -Port 1080 -NoAuth

# Authenticated HTTP; prompts for the password without echoing it
.\powershell\TankOpenCode.ps1 -Type http -ProxyHost proxy.example.com `
    -Port 8080 -Username alice -OpenCodeArgs @('run', '-m', 'opencode/big-pickle')
```

See [docs/USAGE.md](docs/USAGE.md) and [docs/POWERSHELL.md](docs/POWERSHELL.md)
for all options and troubleshooting.

## Downloads and repository archive

The `dist/` folder contains the Linux installers and SHA-256 files:

| File | Purpose |
|---|---|
| `tankopencode_1.1.0_all.deb` | Debian/Ubuntu package |
| `tankopencode-1.1.0-linux.tar.gz` | Generic Linux install archive |
| `*.sha256` | Checksums for the release files |

Build a GitHub-ready repository archive, including source, docs, PowerShell
files, and the Linux release artifacts:

```sh
make github-zip
```

The output is `dist/tankopencode-github-repository-v1.1.0.zip`. Create a new,
empty repository on GitHub, extract this ZIP, then push the extracted project
folder. Run these commands from the extracted project folder:

```sh
git init -b main
git add .
git commit -m "Initial TankOpenCode repository"
git remote add origin https://github.com/OWNER/REPOSITORY.git
git push -u origin main
```

After that push, use the Linux and PowerShell one-line install commands above,
replacing `OWNER/REPO` with the same GitHub path.

## How traffic is routed

TankOpenCode starts a small HTTP proxy bound to `127.0.0.1` on a temporary
port. It sets `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY` and their lowercase
forms in OpenCode's process environment, then launches OpenCode with
`--standalone`. The bridge forwards HTTPS `CONNECT` requests and plain HTTP
requests through the selected upstream proxy. For SOCKS5 it supports RFC 1928
and optional RFC 1929 username/password; for HTTP it supports CONNECT and
optional Basic authentication.

```mermaid
flowchart LR
    A[OpenCode and child tools] -->|HTTP_PROXY / HTTPS_PROXY| B[Loopback bridge]
    B -->|SOCKS5 or HTTP CONNECT| C[Selected proxy]
    C --> D[Destination]
```

The local bridge stops when OpenCode exits. `NO_PROXY` keeps loopback traffic
direct so OpenCode can connect to its own local server. Tools that ignore
standard proxy environment variables and open raw sockets are not covered.

## Security notes

- The bridge binds to loopback only.
- Passwords are held in memory while the launcher runs and are never written
  to the preferences file.
- The Linux launcher accepts `--password-stdin`; PowerShell supports hidden
  console input and `-PasswordStdin`.
- Only proxy type, host, port, and username are remembered.
- Do not put passwords directly in command-line arguments or shell history.

## Build from source

```sh
make check
make test
make dist
make github-zip
```

The Python unit and integration suite runs on Linux without external network
access. `make e2e` optionally exercises a real OpenCode installation and
requires a working model account.

## Project layout

```text
tankopencode/
├── bin/                       Linux command entry point
├── lib/tankopencode/          Python launcher and proxy bridge
├── powershell/                Windows launcher, .NET bridge, installer
├── tests/                     Linux unit, integration, and optional e2e tests
├── packaging/                 Debian, tarball, and repository ZIP builders
├── docs/                      Architecture and usage guides
├── man/                       Linux man page
├── completions/               Bash completion
├── dist/                      Release packages and checksums
├── Makefile
├── VERSION
└── CHANGELOG.md
```

## License

MIT. See [LICENSE](LICENSE).
