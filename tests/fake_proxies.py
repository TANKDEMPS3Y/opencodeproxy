"""In-process SOCKS5 and HTTP proxy servers used by the test suite."""

import base64
import select
import socket
import socketserver
import struct
import threading
import urllib.parse


def recv_exact(sock, count):
    data = b""
    while len(data) < count:
        chunk = sock.recv(count - len(data))
        if not chunk:
            raise ConnectionError("unexpected EOF")
        data += chunk
    return data


def _pipe(source, destination):
    try:
        while True:
            data = source.recv(65536)
            if not data:
                break
            destination.sendall(data)
    except OSError:
        pass
    finally:
        try:
            destination.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def relay(a, b):
    thread = threading.Thread(target=_pipe, args=(a, b), daemon=True)
    thread.start()
    _pipe(b, a)
    thread.join(timeout=5)
    for sock in (a, b):
        try:
            sock.close()
        except OSError:
            pass


class _ThreadedServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class _BaseProxy:
    def __init__(self, username=None, password=None):
        self.username = username
        self.password = password
        self._server = None
        self._thread = None

    def start(self):
        outer = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                try:
                    self.request.settimeout(10)
                    outer.handle(self.request)
                except Exception:
                    pass

        self._server = _ThreadedServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self._thread.start()
        return self.port

    def stop(self):
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def handle(self, sock):
        raise NotImplementedError


class FakeSocks5Proxy(_BaseProxy):
    def handle(self, sock):
        version, count = recv_exact(sock, 2)
        if version != 5:
            return
        methods = recv_exact(sock, count)
        if self.username is not None:
            if 2 not in methods:
                sock.sendall(b"\x05\xff")
                return
            sock.sendall(b"\x05\x02")
            auth_version, ulen = recv_exact(sock, 2)
            username = recv_exact(sock, ulen).decode("utf-8")
            plen = recv_exact(sock, 1)[0]
            password = recv_exact(sock, plen).decode("utf-8")
            if username != self.username or password != self.password:
                sock.sendall(b"\x01\x01")
                return
            sock.sendall(b"\x01\x00")
        else:
            if 0 not in methods:
                sock.sendall(b"\x05\xff")
                return
            sock.sendall(b"\x05\x00")

        version, command, _reserved, address_type = recv_exact(sock, 4)
        if version != 5 or command != 1:
            sock.sendall(b"\x05\x07\x00\x01\x00\x00\x00\x00\x00\x00")
            return
        if address_type == 1:
            host = socket.inet_ntoa(recv_exact(sock, 4))
        elif address_type == 3:
            length = recv_exact(sock, 1)[0]
            host = recv_exact(sock, length).decode("idna")
        elif address_type == 4:
            host = socket.inet_ntop(socket.AF_INET6, recv_exact(sock, 16))
        else:
            sock.sendall(b"\x05\x08\x00\x01\x00\x00\x00\x00\x00\x00")
            return
        port = struct.unpack("!H", recv_exact(sock, 2))[0]

        try:
            upstream = socket.create_connection((host, port), timeout=10)
        except OSError:
            sock.sendall(b"\x05\x05\x00\x01\x00\x00\x00\x00\x00\x00")
            return
        sock.sendall(b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00")
        relay(sock, upstream)


class FakeHttpProxy(_BaseProxy):
    def __init__(self, username=None, password=None, allow_connect=True):
        super().__init__(username, password)
        self.allow_connect = allow_connect

    def handle(self, sock):
        data = b""
        while b"\r\n\r\n" not in data and len(data) < 65536:
            chunk = sock.recv(4096)
            if not chunk:
                return
            data += chunk
        if b"\r\n\r\n" not in data:
            return
        head, leftover = data.split(b"\r\n\r\n", 1)
        lines = head.decode("latin-1").split("\r\n")
        parts = lines[0].split(" ")
        if len(parts) != 3:
            return
        method, target, version = parts
        headers = []
        for line in lines[1:]:
            if ":" in line:
                name, value = line.split(":", 1)
                headers.append((name.strip(), value.strip()))

        if self.username is not None:
            expected = "Basic " + base64.b64encode(
                ("%s:%s" % (self.username, self.password)).encode("utf-8")
            ).decode("ascii")
            provided = None
            for name, value in headers:
                if name.lower() == "proxy-authorization":
                    provided = value
            if provided != expected:
                sock.sendall(
                    b"HTTP/1.1 407 Proxy Authentication Required\r\n"
                    b'Proxy-Authenticate: Basic realm="test"\r\n'
                    b"Content-Length: 0\r\nConnection: close\r\n\r\n"
                )
                return

        if method.upper() == "CONNECT":
            if not self.allow_connect:
                sock.sendall(
                    b"HTTP/1.1 405 Method Not Allowed\r\nContent-Length: 0\r\n\r\n"
                )
                return
            host, port_text = target.rsplit(":", 1)
            host = host.strip("[]")
            port = int(port_text)
            try:
                upstream = socket.create_connection((host, port), timeout=10)
            except OSError:
                sock.sendall(
                    b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n"
                )
                return
            sock.sendall(
                b"HTTP/1.1 200 Connection Established\r\n\r\n"
            )
            relay(sock, upstream)
            return

        parsed = urllib.parse.urlsplit(target)
        if parsed.scheme != "http" or not parsed.hostname:
            sock.sendall(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n")
            return
        port = parsed.port or 80
        path = urllib.parse.urlunsplit(
            ("", "", parsed.path or "/", parsed.query, "")
        )
        out = ["%s %s %s" % (method, path, version)]
        for name, value in headers:
            if name.lower() in ("proxy-authorization", "proxy-connection"):
                continue
            out.append("%s: %s" % (name, value))
        payload = ("\r\n".join(out) + "\r\n\r\n").encode("latin-1") + leftover
        try:
            upstream = socket.create_connection(
                (parsed.hostname, port), timeout=10
            )
        except OSError:
            sock.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
            return
        upstream.sendall(payload)
        relay(sock, upstream)


class EchoServer:
    """TCP server that echoes everything back."""

    def __init__(self):
        self._server = None
        self._thread = None

    def start(self):
        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                while True:
                    try:
                        data = self.request.recv(65536)
                    except OSError:
                        break
                    if not data:
                        break
                    try:
                        self.request.sendall(data)
                    except OSError:
                        break

        self._server = _ThreadedServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self._thread.start()
        return self.port

    def stop(self):
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)


class TinyHttpServer:
    """Serves a fixed response and records the request path."""

    def __init__(self, body=b"hello from origin"):
        self.body = body
        self.requests = []
        self._server = None
        self._thread = None

    def start(self):
        outer = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                data = b""
                while b"\r\n\r\n" not in data:
                    chunk = self.request.recv(4096)
                    if not chunk:
                        return
                    data += chunk
                first = data.split(b"\r\n", 1)[0].decode("latin-1")
                outer.requests.append(first)
                response = (
                    b"HTTP/1.1 200 OK\r\n"
                    b"Content-Type: text/plain\r\n"
                    b"Content-Length: %d\r\n"
                    b"Connection: close\r\n\r\n" % len(outer.body)
                ) + outer.body
                self.request.sendall(response)

        self._server = _ThreadedServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self._thread.start()
        return self.port

    def stop(self):
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
