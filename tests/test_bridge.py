import logging
import os
import socket
import sys
import unittest

logging.disable(logging.CRITICAL)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))
sys.path.insert(0, os.path.dirname(__file__))

from fake_proxies import (  # noqa: E402
    EchoServer,
    FakeHttpProxy,
    FakeSocks5Proxy,
    TinyHttpServer,
)
from tankopencode.bridge import ProxyBridge  # noqa: E402
from tankopencode.models import ProxyConfig  # noqa: E402


def read_until(sock, marker):
    data = b""
    while marker not in data and len(data) < 65536:
        chunk = sock.recv(4096)
        if not chunk:
            break
        data += chunk
    return data


def read_exact(sock, count):
    data = b""
    while len(data) < count:
        chunk = sock.recv(count - len(data))
        if not chunk:
            raise AssertionError("unexpected EOF")
        data += chunk
    return data


def connect_through_bridge(bridge_port, target):
    sock = socket.create_connection(("127.0.0.1", bridge_port), timeout=10)
    sock.settimeout(10)
    request = (
        "CONNECT %s HTTP/1.1\r\nHost: %s\r\n\r\n" % (target, target)
    ).encode("ascii")
    sock.sendall(request)
    response = read_until(sock, b"\r\n\r\n")
    return sock, response


class BridgeTestCase(unittest.TestCase):
    def setUp(self):
        self.echo = EchoServer()
        self.echo_port = self.echo.start()
        self.bridge = None

    def tearDown(self):
        if self.bridge is not None:
            self.bridge.stop()
        self.echo.stop()

    def start_bridge(self, config):
        self.bridge = ProxyBridge(config)
        return self.bridge.start()

    def assert_tunnel_works(self, bridge_port, target):
        sock, response = connect_through_bridge(bridge_port, target)
        try:
            self.assertIn(b" 200 ", response.split(b"\r\n", 1)[0])
            payload = os.urandom(200000)
            sock.sendall(payload)
            self.assertEqual(read_exact(sock, len(payload)), payload)
        finally:
            sock.close()

    def assert_connect_rejected(self, bridge_port, target):
        sock, response = connect_through_bridge(bridge_port, target)
        try:
            self.assertIn(b" 502 ", response.split(b"\r\n", 1)[0])
        finally:
            sock.close()


class Socks5BridgeTests(BridgeTestCase):
    def test_no_auth(self):
        proxy = FakeSocks5Proxy()
        proxy.start()
        try:
            port = self.start_bridge(
                ProxyConfig("socks5", "127.0.0.1", proxy.port)
            )
            self.assert_tunnel_works(port, "127.0.0.1:%d" % self.echo_port)
        finally:
            proxy.stop()

    def test_auth_success(self):
        proxy = FakeSocks5Proxy("alice", "s3cret")
        proxy.start()
        try:
            port = self.start_bridge(
                ProxyConfig("socks5", "127.0.0.1", proxy.port, "alice", "s3cret")
            )
            self.assert_tunnel_works(port, "127.0.0.1:%d" % self.echo_port)
        finally:
            proxy.stop()

    def test_auth_wrong_password(self):
        proxy = FakeSocks5Proxy("alice", "s3cret")
        proxy.start()
        try:
            port = self.start_bridge(
                ProxyConfig("socks5", "127.0.0.1", proxy.port, "alice", "wrong")
            )
            self.assert_connect_rejected(port, "127.0.0.1:%d" % self.echo_port)
        finally:
            proxy.stop()

    def test_auth_required_but_not_supplied(self):
        proxy = FakeSocks5Proxy("alice", "s3cret")
        proxy.start()
        try:
            port = self.start_bridge(
                ProxyConfig("socks5", "127.0.0.1", proxy.port)
            )
            self.assert_connect_rejected(port, "127.0.0.1:%d" % self.echo_port)
        finally:
            proxy.stop()

    def test_domain_target(self):
        proxy = FakeSocks5Proxy()
        proxy.start()
        try:
            port = self.start_bridge(
                ProxyConfig("socks5", "127.0.0.1", proxy.port)
            )
            self.assert_tunnel_works(port, "localhost:%d" % self.echo_port)
        finally:
            proxy.stop()


class HttpBridgeTests(BridgeTestCase):
    def test_no_auth(self):
        proxy = FakeHttpProxy()
        proxy.start()
        try:
            port = self.start_bridge(
                ProxyConfig("http", "127.0.0.1", proxy.port)
            )
            self.assert_tunnel_works(port, "127.0.0.1:%d" % self.echo_port)
        finally:
            proxy.stop()

    def test_auth_success(self):
        proxy = FakeHttpProxy("bob", "hunter2")
        proxy.start()
        try:
            port = self.start_bridge(
                ProxyConfig("http", "127.0.0.1", proxy.port, "bob", "hunter2")
            )
            self.assert_tunnel_works(port, "127.0.0.1:%d" % self.echo_port)
        finally:
            proxy.stop()

    def test_auth_wrong_password(self):
        proxy = FakeHttpProxy("bob", "hunter2")
        proxy.start()
        try:
            port = self.start_bridge(
                ProxyConfig("http", "127.0.0.1", proxy.port, "bob", "wrong")
            )
            self.assert_connect_rejected(port, "127.0.0.1:%d" % self.echo_port)
        finally:
            proxy.stop()

    def test_auth_required_but_not_supplied(self):
        proxy = FakeHttpProxy("bob", "hunter2")
        proxy.start()
        try:
            port = self.start_bridge(
                ProxyConfig("http", "127.0.0.1", proxy.port)
            )
            self.assert_connect_rejected(port, "127.0.0.1:%d" % self.echo_port)
        finally:
            proxy.stop()

    def test_http_absolute_form_via_http_proxy(self):
        origin = TinyHttpServer(b"origin body")
        origin.start()
        # Refuse CONNECT entirely: the bridge must use absolute-form requests
        # for plain HTTP through an HTTP proxy.
        proxy = FakeHttpProxy("bob", "hunter2", allow_connect=False)
        proxy.start()
        try:
            port = self.start_bridge(
                ProxyConfig("http", "127.0.0.1", proxy.port, "bob", "hunter2")
            )
            sock = socket.create_connection(("127.0.0.1", port), timeout=10)
            sock.settimeout(10)
            try:
                sock.sendall(
                    (
                        "GET http://127.0.0.1:%d/hello?x=1 HTTP/1.1\r\n"
                        "Host: 127.0.0.1:%d\r\n"
                        "Proxy-Connection: keep-alive\r\n"
                        "Connection: close\r\n\r\n"
                        % (origin.port, origin.port)
                    ).encode("ascii")
                )
                response = b""
                while True:
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    response += chunk
            finally:
                sock.close()
            self.assertIn(b" 200 OK", response.split(b"\r\n", 1)[0])
            self.assertTrue(response.endswith(b"origin body"))
            self.assertEqual(origin.requests, ["GET /hello?x=1 HTTP/1.1"])
        finally:
            proxy.stop()
            origin.stop()

    def test_http_absolute_form_via_socks5(self):
        origin = TinyHttpServer(b"via socks")
        origin.start()
        proxy = FakeSocks5Proxy()
        proxy.start()
        try:
            port = self.start_bridge(
                ProxyConfig("socks5", "127.0.0.1", proxy.port)
            )
            sock = socket.create_connection(("127.0.0.1", port), timeout=10)
            sock.settimeout(10)
            try:
                sock.sendall(
                    (
                        "GET http://127.0.0.1:%d/a/b HTTP/1.1\r\n"
                        "Host: 127.0.0.1:%d\r\n"
                        "Connection: close\r\n\r\n"
                        % (origin.port, origin.port)
                    ).encode("ascii")
                )
                response = b""
                while True:
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    response += chunk
            finally:
                sock.close()
            self.assertIn(b" 200 OK", response.split(b"\r\n", 1)[0])
            self.assertTrue(response.endswith(b"via socks"))
            self.assertEqual(origin.requests, ["GET /a/b HTTP/1.1"])
        finally:
            proxy.stop()
            origin.stop()

    def test_https_absolute_form_is_rejected(self):
        proxy = FakeSocks5Proxy()
        proxy.start()
        try:
            port = self.start_bridge(
                ProxyConfig("socks5", "127.0.0.1", proxy.port)
            )
            sock = socket.create_connection(("127.0.0.1", port), timeout=10)
            sock.settimeout(10)
            try:
                sock.sendall(
                    b"GET https://example.com/ HTTP/1.1\r\n"
                    b"Host: example.com\r\n\r\n"
                )
                response = read_until(sock, b"\r\n\r\n")
            finally:
                sock.close()
            self.assertIn(b" 400 ", response.split(b"\r\n", 1)[0])
        finally:
            proxy.stop()


if __name__ == "__main__":
    unittest.main()
