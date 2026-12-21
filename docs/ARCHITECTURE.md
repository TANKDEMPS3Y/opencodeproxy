# Architecture

## Goals

1. Ask the user for a SOCKS5 or HTTP proxy (address, port, optional credentials).
2. Route OpenCode's traffic — and traffic from tools it spawns — through that
   proxy.
3. Work identically for SOCKS5 and HTTP proxies, including authenticated ones.
4. Never expose proxy credentials on the command line, in logs, or in
   OpenCode's environment.
5. Make it impossible for a pre-existing OpenCode background service to
   silently bypass the proxy.

## Components

```
bin/tankopencode              Entry point; locates the Python package.
lib/tankopencode/
  cli.py                      Option parsing, interactive collection, flow.
  ui.py                       whiptail / dialog / plain prompts.
  models.py                   ProxyConfig, validation, environment builder.
  upstream.py                 SOCKS5 and HTTP CONNECT client handshakes.
  bridge.py                   Loopback HTTP proxy bridge (asyncio in a thread).
  launcher.py                 OpenCode discovery, child environment, signals.
  config.py                   Non-secret preference persistence.
  log.py                      Rotating log file.
```

## Why a loopback bridge?

OpenCode is a Bun-compiled executable. Its `fetch` implementation honours
`HTTP_PROXY` / `HTTPS_PROXY` and issues HTTP `CONNECT` requests for HTTPS, but
proxy support differs between runtimes for SOCKS5 and for authenticated
proxies. Rather than relying on each client's proxy implementation, the
launcher starts a tiny HTTP proxy on `127.0.0.1` and points every standard
proxy variable at it.

The bridge then talks to the real upstream proxy using the exact protocol the
user chose. From OpenCode's point of view there is always one simple,
unauthenticated HTTP proxy on loopback. This has several benefits:

- SOCKS5 and authenticated HTTP proxies behave identically.
- Credentials stay in the bridge, not in OpenCode's environment.
- Target host names are forwarded to the upstream proxy, so the proxy resolves
  DNS (no local DNS leak, and SOCKS5 remote DNS is the default).
- The bridge is tied to the launcher's lifetime and stops when OpenCode exits.

## Request flow

1. `cli.main()` parses options, collects missing values via `ui.UI`, and builds
   a validated `ProxyConfig`.
2. `ProxyBridge(config).start()` spawns a daemon thread running an asyncio
   event loop with `asyncio.start_server(..., host="127.0.0.1", port=0)`. The
   chosen port is returned once the server is listening.
3. If enabled, the launcher opens a TCP connection to the bridge and sends
   `CONNECT opencode.ai:443`. A `200` response proves the whole chain works.
4. `launcher.build_env()` removes any inherited proxy variables, sets
   `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, their lowercase forms, and
   `NODE_USE_ENV_PROXY=1` to `http://127.0.0.1:<port>`, and sets
   `NO_PROXY=127.0.0.1,localhost,::1`. `TANKOPENCODE_PASSWORD` is removed.
5. OpenCode is started as `opencode --standalone ...`. The launcher ignores
   `SIGINT` while waiting (so OpenCode handles Ctrl+C itself) and forwards
   `SIGTERM`/`SIGHUP` to the child.
6. On exit, the bridge is stopped.

## Bridge protocol handling

The bridge accepts two kinds of requests from local clients:

- `CONNECT host:port HTTP/1.1` — opens a tunnel through the upstream proxy,
  replies `200 Connection Established`, then relays bytes in both directions.
  This is what Bun uses for HTTPS and WebSockets.
- Absolute-form HTTP requests (`GET http://host/path HTTP/1.1`) — for a
  SOCKS5 upstream the request line is rewritten to origin-form, hop-by-hop
  proxy headers are removed, and the request is sent over a tunnel to the
  origin.  For an HTTP upstream the request is forwarded directly to the
  proxy in absolute-form with `Proxy-Authorization`, because many HTTP proxies
  do not allow `CONNECT` to port 80.  Responses stream back to the client.

`upstream.open_tunnel()` performs the chosen handshake:

- **SOCKS5** (RFC 1928): offers no-auth and, when credentials exist,
  username/password (RFC 1929). The CONNECT request uses ATYP domain whenever
  the target is not an IP literal, so the proxy resolves the name. Reply codes
  are mapped to readable errors.
- **HTTP**: sends `CONNECT host:port` with `Proxy-Authorization: Basic ...`
  when credentials exist. A `407` or any non-`200` status becomes a `502` to
  the client.

Errors are returned to the client as `400 Bad Request` (malformed request) or
`502 Bad Gateway` (upstream failure). The listener is bound to loopback only.

## Standalone mode

OpenCode V2 normally connects to a shared background service. If that service
was started before TankOpenCode (without proxy variables), model requests made
by the service would not use the proxy. TankOpenCode therefore launches
OpenCode with `--standalone`, which runs a private server inside the proxied
process tree. `--shared` is available for users who need the shared service,
with a warning that its traffic may bypass the proxy.

## Security considerations

- The bridge requires no authentication because it is loopback-only; any local
  process could use it while it runs, exactly like an environment proxy.
- Credentials are kept in memory, never written to `config.json` or the log.
  The log records a redacted password length only in verbose debug mode.
- The preferences file stores only proxy type, host, port and username, with
  mode `0600` in a `0700` directory.
- Proxy passwords are read via hidden prompts, stdin, or the
  `TANKOPENCODE_PASSWORD` environment variable. `--password-stdin` is
  recommended for scripts.
- Target host names are passed to the upstream proxy, not resolved locally.
