"""Proxy configuration model and validation.

Everything that touches user input lives here so the rest of the program can
assume a normalised, safe configuration.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from typing import Dict, Optional

SUPPORTED_KINDS = ("socks5", "http")

_KIND_ALIASES = {
    "socks": "socks5",
    "socks5": "socks5",
    "socks5h": "socks5",
    "http": "http",
    "https": "http",
}

# Environment variables that tell clients where the proxy is.  Both cases are
# set because different runtimes disagree about which spelling they read.
PROXY_ENV_KEYS = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
)

# Traffic to these hosts must stay direct: it is OpenCode's own local server.
NO_PROXY_VALUE = "127.0.0.1,localhost,::1"


class ConfigError(ValueError):
    """Raised for invalid proxy configuration."""


def normalize_kind(value: str) -> str:
    """Return the canonical proxy kind, or raise ConfigError."""
    kind = (value or "").strip().lower()
    kind = _KIND_ALIASES.get(kind, kind)
    if kind not in SUPPORTED_KINDS:
        raise ConfigError(
            "unsupported proxy type %r (choose socks5 or http)" % value
        )
    return kind


def validate_host(value: str) -> str:
    """Validate and normalise a proxy host name or IP address."""
    host = (value or "").strip()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    if not host:
        raise ConfigError("proxy host cannot be empty")
    if "://" in host:
        raise ConfigError("enter only the host, without a scheme such as http://")
    if any(ch.isspace() for ch in host):
        raise ConfigError("proxy host cannot contain whitespace")
    if "/" in host or "@" in host:
        raise ConfigError("proxy host cannot contain '/', '@' or a path")
    if len(host) > 253:
        raise ConfigError("proxy host is too long")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in host):
        raise ConfigError("proxy host contains control characters")
    return host


def validate_port(value) -> int:
    """Validate a TCP port, accepting ints and numeric strings."""
    try:
        port = int(str(value).strip(), 10)
    except (TypeError, ValueError):
        raise ConfigError("proxy port must be a number between 1 and 65535")
    if not 1 <= port <= 65535:
        raise ConfigError("proxy port must be between 1 and 65535")
    return port


def authority(host: str, port: int) -> str:
    """Format host:port, bracketing IPv6 literals."""
    host = validate_host(host)
    try:
        if ipaddress.ip_address(host).version == 6:
            return "[%s]:%d" % (host, int(port))
    except ValueError:
        pass
    return "%s:%d" % (host, int(port))


def split_authority(value: str):
    """Split ``host:port`` or ``[v6]:port`` into a validated pair."""
    text = (value or "").strip()
    if not text:
        raise ConfigError("missing host and port")
    if text.startswith("["):
        end = text.find("]")
        if end < 0:
            raise ConfigError("invalid IPv6 address %r" % value)
        host = text[1:end]
        rest = text[end + 1:]
        if not rest.startswith(":"):
            raise ConfigError("missing port in %r" % value)
        port_text = rest[1:]
    else:
        if ":" not in text:
            raise ConfigError("missing port in %r" % value)
        host, port_text = text.rsplit(":", 1)
    return validate_host(host), validate_port(port_text)


@dataclass(frozen=True)
class ProxyConfig:
    """A validated upstream proxy configuration."""

    kind: str
    host: str
    port: int
    username: Optional[str] = None
    password: Optional[str] = None

    def __post_init__(self) -> None:
        kind = normalize_kind(self.kind)
        host = validate_host(self.host)
        port = validate_port(self.port)
        username = self.username
        password = self.password

        if username is not None:
            username = str(username)
            if not username:
                raise ConfigError("proxy username cannot be empty")
            if any(ch in username for ch in "\r\n"):
                raise ConfigError("proxy username cannot contain newlines")
            if len(username.encode("utf-8")) > 255:
                raise ConfigError("proxy username is too long")
        if password is not None:
            password = str(password)
            if any(ch in password for ch in "\r\n"):
                raise ConfigError("proxy password cannot contain newlines")
        if username is None and password is not None:
            raise ConfigError("proxy password was given without a username")
        if username is not None and password is None:
            password = ""

        if kind == "socks5" and username is not None:
            if len((password or "").encode("utf-8")) > 255:
                raise ConfigError("proxy password is too long for SOCKS5")
            if password == "":
                raise ConfigError("SOCKS5 requires a non-empty password")

        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "host", host)
        object.__setattr__(self, "port", port)
        object.__setattr__(self, "username", username)
        object.__setattr__(self, "password", password)

    @property
    def has_auth(self) -> bool:
        return self.username is not None

    def describe(self) -> str:
        """Human readable description that never contains the password."""
        text = "%s %s" % (self.kind.upper(), authority(self.host, self.port))
        if self.has_auth:
            text += " (auth: %s)" % self.username
        return text

    def to_public_dict(self) -> Dict[str, object]:
        """Serialisable form safe to print or store."""
        return {
            "kind": self.kind,
            "host": self.host,
            "port": self.port,
            "username": self.username,
            "auth": self.has_auth,
        }

    def env(self, bridge_port: int) -> Dict[str, str]:
        """Environment that points clients at the local loopback bridge."""
        url = "http://127.0.0.1:%d" % int(bridge_port)
        env = {key: url for key in PROXY_ENV_KEYS}
        env["NO_PROXY"] = NO_PROXY_VALUE
        env["no_proxy"] = NO_PROXY_VALUE
        return env
