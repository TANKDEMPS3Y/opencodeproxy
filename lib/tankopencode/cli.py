"""Command line orchestration for TankOpenCode."""

from __future__ import annotations

import argparse
import json
import logging
import os
import socket
import sys
from typing import Dict, List, Optional, Sequence, Tuple

from . import __version__
from . import config as config_store
from . import launcher, log
from .bridge import ProxyBridge
from .models import (
    ConfigError,
    ProxyConfig,
    authority,
    normalize_kind,
    split_authority,
    validate_host,
    validate_port,
)
from .ui import Cancelled, UI

LOG = logging.getLogger("tankopencode.cli")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tankopencode",
        description=(
            "Launch OpenCode through a SOCKS5 or HTTP proxy.  Without options "
            "an interactive wizard asks for the proxy type, address, port and "
            "optional credentials."
        ),
        epilog=(
            "Examples:\n"
            "  tankopencode\n"
            "  tankopencode --type socks5 --host 127.0.0.1 --port 1080 --no-auth\n"
            "  tankopencode --type http --host proxy.example.com --port 8080 "
            "--username alice --password-stdin -- run -m opencode/big-pickle 'hi'\n"
            "  tankopencode -- run --help\n"
            "\n"
            "Arguments after '--' are passed to OpenCode unchanged."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--type",
        dest="kind",
        choices=["socks5", "socks", "http"],
        help="proxy protocol (socks5 or http)",
    )
    parser.add_argument("--host", help="proxy host name or IP address")
    parser.add_argument("--port", help="proxy TCP port (1-65535)")
    parser.add_argument("--username", help="proxy username")
    parser.add_argument(
        "--password-stdin",
        action="store_true",
        help="read the proxy password from the first line of standard input",
    )
    parser.add_argument(
        "--no-auth",
        action="store_true",
        help="the proxy does not require authentication",
    )
    parser.add_argument(
        "--no-test",
        action="store_true",
        help="skip the connectivity check through the proxy",
    )
    parser.add_argument(
        "--test-target",
        default="opencode.ai:443",
        metavar="HOST:PORT",
        help="destination used for the connectivity check (default: opencode.ai:443)",
    )
    parser.add_argument(
        "--opencode",
        metavar="PATH",
        help="path to the OpenCode executable",
    )
    parser.add_argument(
        "--shared",
        action="store_true",
        help=(
            "use OpenCode's shared background service instead of a private "
            "standalone server (not recommended: an existing service may "
            "bypass the proxy)"
        ),
    )
    parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="accept the summary without asking for confirmation",
    )
    parser.add_argument(
        "--no-remember",
        action="store_true",
        help="do not read or save remembered proxy preferences",
    )
    parser.add_argument(
        "--plain",
        action="store_true",
        help="use plain line prompts instead of the whiptail/dialog interface",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the bridge environment and OpenCode command without launching",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="also write debug logs to standard error",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="tankopencode %s" % __version__,
    )
    parser.add_argument(
        "opencode_args",
        nargs=argparse.REMAINDER,
        help="arguments passed to OpenCode (put them after '--')",
    )
    return parser


def _load_saved() -> Dict[str, object]:
    data = config_store.load()
    try:
        kind = normalize_kind(str(data.get("kind", "")))
        host = validate_host(str(data.get("host", "")))
        port = validate_port(data.get("port"))
    except ConfigError:
        return {}
    result: Dict[str, object] = {"kind": kind, "host": host, "port": port}
    username = data.get("username")
    if isinstance(username, str) and username:
        result["username"] = username
    return result


def _save(kind: str, host: str, port: int, username: Optional[str]) -> None:
    payload: Dict[str, object] = {"kind": kind, "host": host, "port": port}
    if username:
        payload["username"] = username
    error = config_store.save(payload)
    if error:
        LOG.warning("could not save preferences: %s", error)


def _read_password_stdin() -> str:
    line = sys.stdin.readline()
    if line == "":
        return ""
    return line.rstrip("\r\n")


def _probe_bridge(port: int, target: str, timeout: float = 30.0) -> Tuple[bool, str]:
    """Ask the local bridge to CONNECT to target and inspect the response."""
    try:
        host, target_port = split_authority(target)
    except ConfigError as exc:
        return False, str(exc)
    destination = authority(host, target_port)
    request = (
        "CONNECT %s HTTP/1.1\r\nHost: %s\r\n\r\n" % (destination, destination)
    ).encode("ascii")
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(request)
            buffer = b""
            while b"\r\n\r\n" not in buffer and len(buffer) < 16384:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                buffer += chunk
            if not buffer:
                return False, "the local proxy bridge closed the connection"
            line = buffer.split(b"\r\n", 1)[0].decode("latin-1", "replace")
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "200":
                return True, "connected to %s through the proxy" % destination
            return False, "the proxy test failed: %s" % line
    except socket.timeout:
        return False, "the proxy test timed out after %d seconds" % int(timeout)
    except OSError as exc:
        return False, "the proxy test failed: %s" % exc


def _error(ui: UI, message: str) -> None:
    if ui.interactive and ui.backend != "plain":
        ui.error("TankOpenCode", message)
    else:
        print("tankopencode: error: %s" % message, file=sys.stderr)


def _collect(
    ui: UI, args: argparse.Namespace, saved: Dict[str, object]
) -> ProxyConfig:
    saved_kind = saved.get("kind") if isinstance(saved.get("kind"), str) else None
    saved_host = saved.get("host") if isinstance(saved.get("host"), str) else None
    saved_port = saved.get("port") if isinstance(saved.get("port"), int) else None
    saved_username = (
        saved.get("username") if isinstance(saved.get("username"), str) else None
    )

    # 1. Proxy type ---------------------------------------------------------
    if args.kind:
        kind = normalize_kind(args.kind)
    elif ui.interactive:
        choice = ui.menu(
            "Proxy type",
            "Choose the proxy protocol to use:",
            [
                ("socks5", "SOCKS5 proxy (supports optional username/password)"),
                ("http", "HTTP proxy (supports optional Basic authentication)"),
            ],
            default=saved_kind or "socks5",
        )
        kind = normalize_kind(choice)
    elif saved_kind:
        kind = normalize_kind(saved_kind)
    else:
        raise ConfigError(
            "proxy type is required in non-interactive mode; use --type socks5|http"
        )

    # 2. Proxy address ------------------------------------------------------
    if args.host:
        host = validate_host(args.host)
    elif ui.interactive:
        host = ui.input(
            "Proxy address",
            "Enter the proxy host name or IP address",
            default=saved_host if saved_kind == kind and saved_host else "127.0.0.1",
            validator=lambda value: _validate(lambda: validate_host(value)),
        )
    elif saved_host and saved_kind == kind:
        host = saved_host
    else:
        raise ConfigError(
            "proxy host is required in non-interactive mode; use --host"
        )

    # 3. Proxy port ---------------------------------------------------------
    if args.port is not None:
        port = validate_port(args.port)
    elif ui.interactive:
        default_port = (
            saved_port
            if saved_kind == kind and saved_port
            else (1080 if kind == "socks5" else 8080)
        )
        port = ui.input(
            "Proxy port",
            "Enter the proxy TCP port",
            default=str(default_port),
            validator=lambda value: _validate(lambda: validate_port(value)),
        )
    elif saved_port and saved_kind == kind:
        port = saved_port
    else:
        raise ConfigError(
            "proxy port is required in non-interactive mode; use --port"
        )

    # 4. Authentication -----------------------------------------------------
    username: Optional[str] = None
    password: Optional[str] = None

    if args.no_auth and args.username is not None:
        raise ConfigError("--no-auth cannot be combined with --username")

    def check_username(value: str) -> Optional[str]:
        if not value:
            return "Username cannot be empty."
        return None

    def check_password(value: str) -> Optional[str]:
        if kind == "socks5" and not value:
            return "SOCKS5 requires a non-empty password."
        return None

    env_password = os.environ.get("TANKOPENCODE_PASSWORD")
    use_env_password = env_password is not None

    if args.no_auth:
        pass
    elif args.username is not None:
        username = args.username
        if not username:
            raise ConfigError("proxy username cannot be empty")
        if args.password_stdin:
            password = _read_password_stdin()
        elif use_env_password:
            password = env_password
        elif ui.interactive:
            password = ui.input(
                "Password",
                "Enter the proxy password (input is hidden)",
                password=True,
                validator=check_password,
            )
        else:
            raise ConfigError(
                "a proxy password is required: use --password-stdin, "
                "TANKOPENCODE_PASSWORD, or --no-auth"
            )
    elif not ui.interactive:
        if saved_username and args.password_stdin:
            username = saved_username
            password = _read_password_stdin()
        else:
            raise ConfigError(
                "proxy authentication is not specified; pass --no-auth, or "
                "--username USER --password-stdin"
            )
    else:
        wants_auth = ui.yesno(
            "Proxy authentication",
            "Does this proxy require a username and password?",
            default=bool(saved_username),
        )
        if wants_auth:
            username = ui.input(
                "Username",
                "Enter the proxy username",
                default=saved_username or "",
                validator=check_username,
            )
            if args.password_stdin:
                password = _read_password_stdin()
            elif use_env_password:
                password = env_password
            else:
                password = ui.input(
                    "Password",
                    "Enter the proxy password (input is hidden)",
                    password=True,
                    validator=check_password,
                )

    return ProxyConfig(
        kind=kind,
        host=host,
        port=port,
        username=username,
        password=password,
    )


def _validate(func) -> Optional[str]:
    try:
        func()
    except ConfigError as exc:
        return str(exc)
    return None


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    logger = log.setup(args.verbose)
    ui = UI(force_plain=args.plain)

    opencode_args: List[str] = list(args.opencode_args)
    if opencode_args and opencode_args[0] == "--":
        opencode_args = opencode_args[1:]

    saved = {} if args.no_remember else _load_saved()

    try:
        try:
            config = _collect(ui, args, saved)
        except ConfigError as exc:
            _error(ui, str(exc))
            return 2

        if args.no_test:
            do_test = False
        else:
            do_test = True
            try:
                split_authority(args.test_target)
            except ConfigError as exc:
                _error(ui, "invalid --test-target: %s" % exc)
                return 2

        LOG.info("configuration: %s", config.describe())
        LOG.info(
            "authentication: %s",
            "username=%s password=%s"
            % (config.username, log.redact(config.password))
            if config.has_auth
            else "none",
        )

        standalone = not args.shared
        opencode_path = launcher.find_opencode(args.opencode)
        if opencode_path is None:
            _error(ui, launcher.install_hint())
            return 4
        command = launcher.build_command(opencode_path, standalone, opencode_args)

        # Summary / confirmation -------------------------------------------
        if ui.interactive and not args.yes:
            lines = [
                "Proxy: %s" % config.describe(),
                "Authentication: %s"
                % (
                    "username %r (password hidden)" % config.username
                    if config.has_auth
                    else "none"
                ),
                "OpenCode: %s" % opencode_path,
                "Mode: %s"
                % (
                    "standalone (all traffic through the proxy)"
                    if standalone
                    else "shared background service (may bypass the proxy)"
                ),
                "Connectivity check: %s" % ("yes" if do_test else "skipped"),
            ]
            if not ui.yesno(
                "Ready to launch",
                "\n".join(lines) + "\n\nLaunch now?",
                default=True,
            ):
                print("Cancelled.", file=sys.stderr)
                return 130

        if not args.no_remember:
            _save(config.kind, config.host, config.port, config.username)

        bridge = ProxyBridge(config)
        try:
            port = bridge.start()
        except RuntimeError as exc:
            _error(ui, str(exc))
            return 3

        try:
            if do_test:
                if ui.interactive and ui.backend != "plain":
                    ui.infobox(
                        "Proxy test",
                        "Testing the connection through the proxy...\n\n"
                        "This may take a few seconds.",
                    )
                ok, message = _probe_bridge(port, args.test_target)
                LOG.info("proxy test: %s (%s)", "ok" if ok else "failed", message)
                if ok:
                    if ui.interactive:
                        ui.message("Proxy test", "Success: %s." % message)
                    else:
                        print("Proxy test: %s" % message, file=sys.stderr)
                else:
                    if not ui.interactive:
                        _error(ui, message)
                        return 3
                    while True:
                        choice = ui.menu(
                            "Proxy test failed",
                            "%s\n\nWhat would you like to do?" % message,
                            [
                                ("retry", "Test the proxy connection again"),
                                ("continue", "Continue launching OpenCode anyway"),
                                ("cancel", "Cancel"),
                            ],
                            default="retry",
                        )
                        if choice == "cancel":
                            print("Cancelled.", file=sys.stderr)
                            return 130
                        if choice == "continue":
                            break
                        ok, message = _probe_bridge(port, args.test_target)
                        if ok:
                            ui.message("Proxy test", "Success: %s." % message)
                            break

            if args.dry_run:
                payload = {
                    "proxy": config.to_public_dict(),
                    "bridge": {"host": "127.0.0.1", "port": port},
                    "env": config.env(port),
                    "command": command,
                    "standalone": standalone,
                }
                print(json.dumps(payload, indent=2, sort_keys=True))
                return 0

            env = launcher.build_env(config, port)
            LOG.info(
                "launching %s with bridge 127.0.0.1:%d", " ".join(command), port
            )
            if args.shared:
                print(
                    "tankopencode: warning: --shared uses OpenCode's shared "
                    "background service; if it was already running without the "
                    "proxy, its traffic may bypass the proxy.",
                    file=sys.stderr,
                )
            print(
                "TankOpenCode: %s -> local bridge 127.0.0.1:%d (standalone=%s)"
                % (config.describe(), port, standalone),
                file=sys.stderr,
                flush=True,
            )
            try:
                return launcher.run(command, env)
            except FileNotFoundError:
                _error(ui, launcher.install_hint())
                return 4
            except PermissionError as exc:
                _error(ui, "cannot execute OpenCode: %s" % exc)
                return 4
        finally:
            bridge.stop()
    except Cancelled:
        print("Cancelled.", file=sys.stderr)
        return 130
    except KeyboardInterrupt:
        print("Cancelled.", file=sys.stderr)
        return 130
    finally:
        logger.debug("tankopencode exiting")


if __name__ == "__main__":
    sys.exit(main())
