# Changelog

All notable changes to TankOpenCode are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and this project adheres to [Semantic Versioning](https://semver.org/).

## [1.1.0] - 2026-12-21

### Added

- Native Windows PowerShell launcher with the same SOCKS5/HTTP proxy wizard,
  authenticated upstream support, loopback bridge, proxy environment setup,
  standalone OpenCode launch, and per-user installer.
- GitHub repository ZIP build target that includes source, documentation,
  PowerShell files, and Linux release artifacts.
- Expanded cross-platform README and PowerShell usage guide.

## [1.0.0] - 2026-12-21

### Added

- Interactive wizard for choosing a SOCKS5 or HTTP proxy, entering the proxy
  address and port, and optionally supplying a username and password.
- Ability to skip authentication for proxies that do not require it.
- Loopback HTTP proxy bridge supporting SOCKS5 (RFC 1928/1929) and HTTP CONNECT
  with optional Basic authentication, including absolute-form HTTP requests.
- Automatic launch of OpenCode with `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`
  and lowercase variants pointing at the bridge, in `--standalone` mode so a
  pre-existing background service cannot bypass the proxy.
- Connectivity check through the proxy before launching, with retry/continue
  options.
- `whiptail`/`dialog` terminal interface with a plain-prompt fallback.
- Non-interactive options (`--type`, `--host`, `--port`, `--username`,
  `--password-stdin`, `--no-auth`, `--dry-run`) and pass-through arguments.
- Remembered non-secret preferences (proxy type, address, port, username).
- Debian/Ubuntu `.deb` package build and a generic tarball installer.
- Man page, bash completion, desktop entry, and documentation.
- Unit, integration, and optional real-OpenCode end-to-end tests.
