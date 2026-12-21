"""Loopback HTTP proxy bridge.

Clients (OpenCode and any tools it spawns) are pointed at
``http://127.0.0.1:<port>``.  For every CONNECT request the bridge opens a
tunnel through the configured upstream proxy.  Plain absolute-form HTTP
requests (``GET http://host/path``) are rewritten and tunnelled too, so HTTP
proxies and SOCKS5 proxies behave identically from the client's point of
view.

The listener binds to loopback only and requires no local authentication.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import threading
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlsplit, urlunsplit

from .models import ConfigError, ProxyConfig, authority, split_authority
from .upstream import ProxyError, open_tunnel

LOG = logging.getLogger("tankopencode.bridge")

MAX_HEADER = 64 * 1024
HTTP_METHODS = {
    "GET",
    "HEAD",
    "POST",
    "PUT",
    "DELETE",
    "OPTIONS",
    "PATCH",
    "TRACE",
    "CONNECT",
}


class BadRequest(Exception):
    pass


class ProxyBridge:
    """Run an HTTP proxy on 127.0.0.1 that forwards via ``config``."""

    def __init__(self, config: ProxyConfig):
        self.config = config
        self.port: Optional[int] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._server: Optional[asyncio.AbstractServer] = None
        self._ready = threading.Event()
        self._error: Optional[BaseException] = None
        self._connections = 0

    # -- lifecycle ---------------------------------------------------------

    def start(self, timeout: float = 5.0) -> int:
        if self._thread is not None:
            raise RuntimeError("bridge already started")
        self._thread = threading.Thread(
            target=self._run, name="tankopencode-bridge", daemon=True
        )
        self._thread.start()
        if not self._ready.wait(timeout):
            raise RuntimeError("proxy bridge did not start in time")
        if self._error is not None:
            raise RuntimeError("proxy bridge failed to start: %s" % self._error)
        assert self.port is not None
        LOG.info("bridge listening on 127.0.0.1:%d", self.port)
        return self.port

    def stop(self) -> None:
        loop = self._loop
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(loop.stop)
        if self._thread is not None:
            self._thread.join(timeout=3.0)
        LOG.info("bridge stopped")

    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            self._server = loop.run_until_complete(
                asyncio.start_server(
                    self._handle_client,
                    host="127.0.0.1",
                    port=0,
                    limit=MAX_HEADER,
                    reuse_address=True,
                )
            )
            sockets = self._server.sockets or []
            if not sockets:
                raise RuntimeError("no listening socket")
            self.port = int(sockets[0].getsockname()[1])
            self._ready.set()
            loop.run_forever()
        except BaseException as exc:  # pragma: no cover - startup failures
            self._error = exc
            self._ready.set()
        finally:
            if self._server is not None:
                self._server.close()
                try:
                    loop.run_until_complete(self._server.wait_closed())
                except BaseException:
                    pass
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            except BaseException:
                pass
            loop.close()

    # -- request handling --------------------------------------------------

    async def _handle_client(self, reader, writer) -> None:
        self._connections += 1
        connection_id = self._connections
        peer = writer.get_extra_info("peername")
        try:
            request = await _read_request(reader)
            if request is None:
                return
            method, target, version, headers = request
            LOG.debug(
                "conn %d from %s: %s %s", connection_id, peer, method, target
            )
            if method == "CONNECT":
                await self._handle_connect(
                    connection_id, reader, writer, target
                )
            elif method in HTTP_METHODS:
                await self._handle_absolute(
                    connection_id, reader, writer, method, target, version, headers
                )
            else:
                await _respond(writer, 405, "Method Not Allowed")
        except BadRequest as exc:
            LOG.info("conn %d bad request: %s", connection_id, exc)
            await _respond(writer, 400, "Bad Request")
        except ProxyError as exc:
            LOG.warning("conn %d upstream error: %s", connection_id, exc)
            await _respond(writer, 502, "Bad Gateway")
        except (ConnectionError, asyncio.IncompleteReadError, asyncio.CancelledError):
            pass
        except Exception as exc:  # pragma: no cover - defensive
            LOG.exception("conn %d unexpected error: %s", connection_id, exc)
            await _respond(writer, 502, "Bad Gateway")
        finally:
            try:
                writer.close()
            except Exception:
                pass
            try:
                await writer.wait_closed()
            except Exception:
                pass

    async def _handle_connect(self, connection_id, reader, writer, target) -> None:
        try:
            host, port = split_authority(target)
        except ConfigError as exc:
            raise BadRequest(str(exc))
        upstream_reader, upstream_writer = await open_tunnel(
            self.config, host, port
        )
        writer.write(
            b"HTTP/1.1 200 Connection Established\r\n"
            b"Proxy-Agent: tankopencode/1.0\r\n\r\n"
        )
        await writer.drain()
        LOG.debug("conn %d tunnelling to %s", connection_id, authority(host, port))
        await _relay(reader, writer, upstream_reader, upstream_writer, half_close=False)

    async def _handle_absolute(
        self, connection_id, reader, writer, method, target, version, headers
    ) -> None:
        try:
            parts = urlsplit(target)
        except ValueError as exc:
            raise BadRequest("invalid URL: %s" % exc)
        if parts.scheme.lower() != "http":
            raise BadRequest(
                "only absolute http:// requests are supported; use CONNECT for HTTPS"
            )
        if parts.username or parts.password:
            raise BadRequest("credentials in request URLs are not supported")
        host = parts.hostname
        if not host:
            raise BadRequest("request URL has no host")
        try:
            port = parts.port or 80
        except ValueError:
            raise BadRequest("request URL has an invalid port")
        host = host.strip("[]")
        path = urlunsplit(("", "", parts.path or "/", parts.query, ""))

        if self.config.kind == "http":
            # Talk to an HTTP proxy the way it expects for plain HTTP:
            # absolute-form request directly to the proxy, with our own
            # Proxy-Authorization header.  This avoids requiring CONNECT to
            # port 80, which many HTTP proxies disallow.
            absolute = urlunsplit(
                (parts.scheme.lower(), parts.netloc, parts.path or "/", parts.query, "")
            )
            await self._forward_via_http_proxy(
                connection_id, reader, writer, method, absolute, version, headers, host, port
            )
            return

        upstream_reader, upstream_writer = await open_tunnel(
            self.config, host, port
        )
        try:
            lines = ["%s %s %s" % (method, path, version)]
            has_host = False
            for name, value in headers:
                lower = name.lower()
                if lower in ("proxy-authorization", "proxy-connection"):
                    continue
                if lower == "host":
                    has_host = True
                lines.append("%s: %s" % (name, value))
            if not has_host:
                lines.append("Host: %s" % authority(host, port))
            upstream_writer.write(
                ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1")
            )
            await upstream_writer.drain()
            LOG.debug(
                "conn %d forwarding %s %s", connection_id, method, authority(host, port)
            )
            await _relay(
                reader, writer, upstream_reader, upstream_writer, half_close=True
            )
        except BaseException:
            upstream_writer.close()
            raise

    async def _forward_via_http_proxy(
        self,
        connection_id,
        reader,
        writer,
        method,
        absolute,
        version,
        headers,
        host,
        port,
    ) -> None:
        try:
            upstream_reader, upstream_writer = await asyncio.open_connection(
                self.config.host, self.config.port
            )
        except OSError as exc:
            raise ProxyError(
                "cannot reach HTTP proxy at %s: %s"
                % (authority(self.config.host, self.config.port), exc)
            )
        try:
            lines = ["%s %s %s" % (method, absolute, version)]
            has_host = False
            for name, value in headers:
                lower = name.lower()
                if lower in ("proxy-authorization", "proxy-connection"):
                    continue
                if lower == "host":
                    has_host = True
                lines.append("%s: %s" % (name, value))
            if not has_host:
                lines.append("Host: %s" % authority(host, port))
            if self.config.has_auth:
                token = base64.b64encode(
                    (
                        "%s:%s"
                        % (self.config.username, self.config.password or "")
                    ).encode("utf-8")
                ).decode("ascii")
                lines.append("Proxy-Authorization: Basic %s" % token)
            upstream_writer.write(
                ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1")
            )
            await upstream_writer.drain()
            LOG.debug(
                "conn %d forwarding absolute-form %s to %s",
                connection_id,
                method,
                authority(host, port),
            )
            await _relay(
                reader, writer, upstream_reader, upstream_writer, half_close=True
            )
        except BaseException:
            upstream_writer.close()
            raise


async def _read_request(reader) -> Optional[Tuple[str, str, str, List[Tuple[str, str]]]]:
    try:
        raw = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=30)
    except asyncio.IncompleteReadError:
        return None
    except asyncio.LimitOverrunError:
        raise BadRequest("request headers too large")
    if len(raw) > MAX_HEADER:
        raise BadRequest("request headers too large")
    text = raw.decode("latin-1")
    lines = text.split("\r\n")
    request_line = lines[0].strip()
    parts = request_line.split(" ")
    if len(parts) != 3:
        raise BadRequest("malformed request line")
    method, target, version = parts
    if not version.startswith("HTTP/"):
        raise BadRequest("malformed HTTP version")
    headers: List[Tuple[str, str]] = []
    for line in lines[1:]:
        if not line:
            continue
        if ":" not in line:
            raise BadRequest("malformed header line")
        name, value = line.split(":", 1)
        name = name.strip()
        if not name:
            raise BadRequest("empty header name")
        headers.append((name, value.strip()))
        if len(headers) > 200:
            raise BadRequest("too many headers")
    return method.upper(), target, version, headers


async def _relay(
    client_reader,
    client_writer,
    upstream_reader,
    upstream_writer,
    half_close: bool,
) -> None:
    """Copy bytes in both directions until the tunnel is finished."""
    counters: Dict[str, int] = {"up": 0, "down": 0}

    async def pump(reader, writer, key):
        try:
            while True:
                data = await reader.read(65536)
                if not data:
                    break
                counters[key] += len(data)
                writer.write(data)
                await writer.drain()
            try:
                if writer.can_write_eof():
                    writer.write_eof()
            except (OSError, RuntimeError):
                pass
        except (ConnectionError, OSError, asyncio.CancelledError):
            pass

    tasks = [
        asyncio.ensure_future(pump(client_reader, upstream_writer, "up")),
        asyncio.ensure_future(pump(upstream_reader, client_writer, "down")),
    ]
    try:
        done, pending = await asyncio.wait(
            tasks, return_when=asyncio.FIRST_COMPLETED
        )
        if pending:
            # Give the other direction a chance to finish.  For HTTP requests
            # the client may half-close its request side while the response is
            # still arriving; for CONNECT tunnels a short grace period covers
            # half-closed TLS connections without leaking sockets.
            grace = 60.0 if half_close else 5.0
            done, pending = await asyncio.wait(pending, timeout=grace)
        for task in pending:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        for writer in (upstream_writer, client_writer):
            try:
                writer.close()
            except Exception:
                pass
        await asyncio.gather(
            *[w.wait_closed() for w in (upstream_writer, client_writer)],
            return_exceptions=True,
        )
        LOG.debug(
            "tunnel finished (up=%d bytes, down=%d bytes)",
            counters["up"],
            counters["down"],
        )


async def _respond(writer, code: int, reason: str) -> None:
    try:
        body = ("%d %s\n" % (code, reason)).encode("ascii", "replace")
        writer.write(
            (
                "HTTP/1.1 %d %s\r\n"
                "Content-Type: text/plain; charset=utf-8\r\n"
                "Content-Length: %d\r\n"
                "Connection: close\r\n\r\n" % (code, reason, len(body))
            ).encode("ascii")
            + body
        )
        await writer.drain()
    except (ConnectionError, OSError):
        pass
