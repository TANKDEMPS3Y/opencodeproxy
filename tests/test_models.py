import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))

from tankopencode.models import (  # noqa: E402
    ConfigError,
    ProxyConfig,
    authority,
    normalize_kind,
    split_authority,
    validate_host,
    validate_port,
)


class ModelTests(unittest.TestCase):
    def test_kind_aliases(self):
        self.assertEqual(normalize_kind("SOCKS"), "socks5")
        self.assertEqual(normalize_kind("socks5h"), "socks5")
        self.assertEqual(normalize_kind("HTTP"), "http")
        with self.assertRaises(ConfigError):
            normalize_kind("ftp")

    def test_host_validation(self):
        self.assertEqual(validate_host(" proxy.example.com "), "proxy.example.com")
        self.assertEqual(validate_host("[::1]"), "::1")
        for bad in ("", "http://proxy", "a b", "host/path", "user@host", "a\nb"):
            with self.assertRaises(ConfigError, msg=bad):
                validate_host(bad)

    def test_port_validation(self):
        self.assertEqual(validate_port("1080"), 1080)
        for bad in ("0", "65536", "abc", "", None):
            with self.assertRaises(ConfigError, msg=repr(bad)):
                validate_port(bad)

    def test_authority(self):
        self.assertEqual(authority("example.com", 8080), "example.com:8080")
        self.assertEqual(authority("::1", 1080), "[::1]:1080")
        self.assertEqual(split_authority("[::1]:1080"), ("::1", 1080))
        self.assertEqual(split_authority("example.com:443"), ("example.com", 443))
        with self.assertRaises(ConfigError):
            split_authority("example.com")

    def test_config_normalises_and_describes(self):
        config = ProxyConfig("SOCKS", "127.0.0.1", "1080")
        self.assertEqual(config.kind, "socks5")
        self.assertEqual(config.port, 1080)
        self.assertFalse(config.has_auth)
        self.assertEqual(config.describe(), "SOCKS5 127.0.0.1:1080")

        auth = ProxyConfig("http", "proxy", 8080, "alice", "secret")
        self.assertTrue(auth.has_auth)
        self.assertIn("alice", auth.describe())
        self.assertNotIn("secret", auth.describe())
        self.assertNotIn("secret", repr(auth.to_public_dict()))

    def test_auth_validation(self):
        with self.assertRaises(ConfigError):
            ProxyConfig("socks5", "127.0.0.1", 1080, "alice", "")
        with self.assertRaises(ConfigError):
            ProxyConfig("socks5", "127.0.0.1", 1080, "alice", None)
        with self.assertRaises(ConfigError):
            ProxyConfig("http", "127.0.0.1", 8080, "alice", "a\nb")
        with self.assertRaises(ConfigError):
            ProxyConfig("http", "127.0.0.1", 8080, "", "x")
        # HTTP allows an empty password.
        ProxyConfig("http", "127.0.0.1", 8080, "alice", "")

    def test_env(self):
        config = ProxyConfig("http", "proxy", 8080)
        env = config.env(45678)
        self.assertEqual(env["HTTPS_PROXY"], "http://127.0.0.1:45678")
        self.assertEqual(env["https_proxy"], "http://127.0.0.1:45678")
        self.assertEqual(env["ALL_PROXY"], "http://127.0.0.1:45678")
        self.assertIn("localhost", env["NO_PROXY"])


if __name__ == "__main__":
    unittest.main()
