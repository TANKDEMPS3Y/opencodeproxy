# Usage Guide

## Quick start

```sh
tankopencode
```

The wizard shows a menu:

```
Choose the proxy protocol to use:
  socks5  SOCKS5 proxy (supports optional username/password)
  http    HTTP proxy (supports optional Basic authentication)
```

Use the arrow keys and Enter (or plain numbers when whiptail/dialog is not
installed). Then enter:

1. **Proxy address** — host name or IP address, without `http://`.
2. **Proxy port** — 1 to 65535.
3. **Proxy authentication** — choose **Yes** to enter a username and hidden
   password, or **No** to skip authentication entirely.
4. **Confirmation** — review the summary and launch.

After confirming, TankOpenCode tests the proxy by connecting to
`opencode.ai:443` through it. On success it launches OpenCode; on failure you
can retry, continue anyway, or cancel.

## Examples

### Unauthenticated SOCKS5 proxy

```sh
tankopencode
# Protocol: socks5
# Address: 127.0.0.1
# Port: 1080
# Authentication: No
```

Non-interactive equivalent:

```sh
tankopencode --type socks5 --host 127.0.0.1 --port 1080 --no-auth
```

### Authenticated HTTP proxy

```sh
tankopencode
# Protocol: http
# Address: proxy.example.com
# Port: 8080
# Authentication: Yes
# Username: alice
# Password: ********
```

Non-interactive with the password on stdin:

```sh
printf '%s\n' "$PROXY_PASSWORD" | \
  tankopencode --type http --host proxy.example.com --port 8080 \
               --username alice --password-stdin
```

Or using an environment variable:

```sh
TANKOPENCODE_PASSWORD="$PROXY_PASSWORD" \
  tankopencode --type http --host proxy.example.com --port 8080 --username alice
```

### Passing arguments to OpenCode

Everything after `--` is passed to OpenCode. TankOpenCode adds `--standalone`
before those arguments by default.

```sh
tankopencode -- run -m opencode/big-pickle "explain this error"
tankopencode -- --continue
tankopencode -- run --help
```

### Scripting and CI

- Use `--no-test` to skip the connectivity check.
- Use `--yes` to skip the confirmation summary.
- Use `--no-remember` to avoid reading or writing preferences.
- Use `--dry-run` to print JSON describing the bridge, environment and
  command; this still performs the proxy test unless `--no-test` is given.

```sh
tankopencode --dry-run --no-test --no-auth --type socks5 --host 127.0.0.1 --port 1080
```

Example output (abridged):

```json
{
  "bridge": {"host": "127.0.0.1", "port": 40221},
  "command": ["/usr/local/bin/opencode", "--standalone"],
  "env": {
    "ALL_PROXY": "http://127.0.0.1:40221",
    "HTTPS_PROXY": "http://127.0.0.1:40221",
    "NO_PROXY": "127.0.0.1,localhost,::1",
    "...": "..."
  },
  "proxy": {"auth": false, "host": "127.0.0.1", "kind": "socks5", "port": 1080}
}
```

## Exit status

| Code | Meaning |
| --- | --- |
| 0 | Success (or `--dry-run` completed) |
| 2 | Invalid or missing configuration |
| 3 | Bridge failed to start or proxy test failed |
| 4 | OpenCode not found or not executable |
| 130 | Cancelled or interrupted |
| other | OpenCode's own exit status |

## Environment variables

| Variable | Purpose |
| --- | --- |
| `TANKOPENCODE_OPENCODE` | Default OpenCode executable path |
| `TANKOPENCODE_PASSWORD` | Password for non-interactive runs (removed from OpenCode's environment) |
| `TANKOPENCODE_LIBDIR` | Override the Python package location |
| `XDG_CONFIG_HOME` | Base directory for preferences |
| `XDG_STATE_HOME` | Base directory for logs |

## Files

| Path | Contents |
| --- | --- |
| `~/.config/tankopencode/config.json` | Last proxy type, host, port and username (no password) |
| `~/.local/state/tankopencode/tankopencode.log` | Rotating diagnostic log |

Delete `config.json` to forget remembered preferences.

## Troubleshooting

**`OpenCode was not found on PATH`**

Install OpenCode or pass its location:

```sh
tankopencode --opencode /path/to/opencode
```

**Proxy test failed with `407` or "requires authentication"**

Enable authentication and re-enter the username and password. For HTTP proxies
TankOpenCode sends Basic authentication; proxies that only accept NTLM/Kerberos
are not supported.

**Proxy test failed but I know the proxy works**

The test connects to `opencode.ai:443`. Some proxies restrict destinations.
Try another target:

```sh
tankopencode --test-target example.com:443
```

or skip the test with `--no-test`.

**A SOCKS5 proxy requires authentication but I answered No**

Re-run and choose Yes. For SOCKS5 the password must not be empty.

**OpenCode cannot connect to its own local server**

TankOpenCode sets `NO_PROXY=127.0.0.1,localhost,::1` to keep local IPC direct.
If you use custom local hostnames, add them to `NO_PROXY` after launch or use
`--shared` (with caution).

**I want to see what is happening**

Run with `--verbose` and inspect `~/.local/state/tankopencode/tankopencode.log`.
Passwords are never logged.
