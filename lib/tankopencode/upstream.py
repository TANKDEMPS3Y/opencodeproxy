"""Client handshakes for the two supported upstream proxy protocols.

The bridge always speaks HTTP CONNECT to local clients.  This module turns
that request into either a SOCKS5 CONNECT or an HTTP CONNECT (with Basic
authentication when credentials were supplied).
"""

from __future__ import annotations

import asyncio
import base64
import ipaddress
from typing import Tuple

from .models import ProxyConfig, authority

SOCKS5_REPLY_MESSAGES = {
    0x01: "general SOCKS server failure",
    0x02: "connection not allowed by ruleset",
    0x03: "network unreachable",
    0x04: "host unreachable",
    0x05: "connection refused",
    0x06: "TTL expired",
    0x07: "command not supported",
    0x08: "address type not supported",
}

MAX_HEADER = 64 * 1024


class ProxyError(Exception):
    """A failure while talking to the upstream proxy."""


async def open_tunnel(
    config: ProxyConfig, host: str, port: int, timeout: float = 20.0
) -> Tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    """Open a TCP tunnel to ``host:port`` through ``config``."""
    try:
        return await asyncio.wait_for(_open(config, host, port), timeout)
    except asyncio.TimeoutError:
        raise ProxyError(
            "timed out while connecting to %s at %s"
            % (config.kind.upper(), authority(config.host, config.port))
        )
    except OSError as exc:
        raise ProxyError(
            "cannot reach %s at %s: %s"
            % (config.kind.upper(), authority(config.host, config.port), exc)
        )


async def _open(config: ProxyConfig, host: str, port: int):
    reader, writer = await asyncio.open_connection(config.host, config.port)
    try:
        if config.kind == "socks5":
            await _socks5_connect(reader, writer, config, host, port)
        else:
            await _http_connect(reader, writer, config, host, port)
        return reader, writer
    except BaseException:
        writer.close()
        try:
            await writer.wait_closed()
        except (OSError, asyncio.CancelledError):
            pass
        raise


async def _socks5_connect(reader, writer, config: ProxyConfig, host: str, port: int):
    # Greeting: offer no-auth, and username/password when configured.
    methods = b"\x00"
    if config.has_auth:
        methods += b"\x02"
    writer.write(b"\x05" + bytes([len(methods)]) + methods)
    await writer.drain()

    version, method = await reader.readexactly(2)
    if version != 0x05:
        raise ProxyError("upstream is not a SOCKS5 proxy")
    if method == 0xFF:
        raise ProxyError("SOCKS5 proxy rejected all authentication methods")
    if method == 0x02:
        if not config.has_auth:
            raise ProxyError("SOCKS5 proxy requires authentication")
        username = config.username.encode("utf-8")
        password = (config.password or "").encode("utf-8")
        writer.write(
            b"\x01"
            + bytes([len(username)])
            + username
            + bytes([len(password)])
            + password
        )
        await writer.drain()
        auth_version, status = await reader.readexactly(2)
        if auth_version != 0x01:
            raise ProxyError("invalid SOCKS5 authentication response")
        if status != 0x00:
            raise ProxyError("SOCKS5 proxy rejected the username/password")
    elif method != 0x00:
        raise ProxyError("SOCKS5 proxy selected unsupported method 0x%02x" % method)

    # CONNECT request.  Prefer sending a domain name so the proxy resolves
    # DNS; this also prevents local DNS leaks.
    request = b"\x05\x01\x00"
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        try:
            name = host.encode("idna")
        except UnicodeError:
            raise ProxyError("invalid target host name %r" % host)
        if len(name) > 255:
            raise ProxyError("target host name is too long")
        request += b"\x03" + bytes([len(name)]) + name
    else:
        if address.version == 4:
            request += b"\x01" + address.packed
        else:
            request += b"\x04" + address.packed
    request += int(port).to_bytes(2, "big")
    writer.write(request)
    await writer.drain()

    reply = await reader.readexactly(4)
    if reply[0] != 0x05:
        raise ProxyError("invalid SOCKS5 reply")
    if reply[1] != 0x00:
        message = SOCKS5_REPLY_MESSAGES.get(reply[1], "unknown SOCKS5 error")
        raise ProxyError("SOCKS5 proxy could not connect: %s" % message)

    address_type = reply[3]
    if address_type == 0x01:
        await reader.readexactly(4)
    elif address_type == 0x04:
        await reader.readexactly(16)
    elif address_type == 0x03:
        length = (await reader.readexactly(1))[0]
        await reader.readexactly(length)
    else:
        raise ProxyError("invalid SOCKS5 address type in reply")
    await reader.readexactly(2)  # bound port


async def _http_connect(reader, writer, config: ProxyConfig, host: str, port: int):
    target = authority(host, port)
    lines = [
        "CONNECT %s HTTP/1.1" % target,
        "Host: %s" % target,
        "Proxy-Connection: Keep-Alive",
        "User-Agent: tankopencode/1.0",
    ]
    if config.has_auth:
        token = base64.b64encode(
            ("%s:%s" % (config.username, config.password or "")).encode("utf-8")
        ).decode("ascii")
        lines.append("Proxy-Authorization: Basic %s" % token)
    writer.write(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1"))
    await writer.drain()

    try:
        raw = await reader.readuntil(b"\r\n\r\n")
    except asyncio.IncompleteReadError:
        raise ProxyError("HTTP proxy closed the connection during CONNECT")
    except asyncio.LimitOverrunError:
        raise ProxyError("HTTP proxy sent an oversized response")
    if len(raw) > MAX_HEADER:
        raise ProxyError("HTTP proxy sent an oversized response")

    status_line = raw.split(b"\r\n", 1)[0].decode("latin-1", "replace").strip()
    parts = status_line.split(None, 2)
    if len(parts) < 2 or not parts[0].startswith("HTTP/"):
        raise ProxyError("invalid response from HTTP proxy: %r" % status_line[:120])
    try:
        code = int(parts[1])
    except ValueError:
        raise ProxyError("invalid status from HTTP proxy: %r" % status_line[:120])

    if code == 407:
        raise ProxyError("HTTP proxy requires authentication (407)")
    if code != 200:
        raise ProxyError("HTTP proxy refused the tunnel: %s" % status_line[:160])
