"""Finding and launching the OpenCode executable."""

from __future__ import annotations

import logging
import os
import shutil
import signal
import subprocess
import sys
from typing import Dict, List, Optional, Sequence

from .models import ProxyConfig

LOG = logging.getLogger("tankopencode.launcher")

CANDIDATE_PATHS = (
    "~/.opencode/bin/opencode",
    "~/.local/bin/opencode",
    "~/.bun/bin/opencode",
    "/usr/local/bin/opencode",
    "/usr/bin/opencode",
    "/opt/opencode/bin/opencode",
)


def find_opencode(explicit: Optional[str] = None) -> Optional[str]:
    """Locate the OpenCode binary, or return None."""
    candidates: List[str] = []
    if explicit:
        expanded = os.path.expanduser(explicit)
        if os.sep in expanded:
            candidates = [expanded]
        else:
            found = shutil.which(expanded)
            candidates = [found] if found else []
    else:
        env_value = os.environ.get("TANKOPENCODE_OPENCODE")
        if env_value:
            candidates.append(os.path.expanduser(env_value))
        found = shutil.which("opencode")
        if found:
            candidates.append(found)
        candidates.extend(os.path.expanduser(path) for path in CANDIDATE_PATHS)

    for candidate in candidates:
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            resolved = os.path.realpath(candidate)
            if os.path.basename(resolved) == "tankopencode":
                continue
            return candidate
    return None


def build_env(
    config: ProxyConfig, bridge_port: int, base: Optional[Dict[str, str]] = None
) -> Dict[str, str]:
    """Return a child environment that sends traffic to the bridge."""
    env = dict(os.environ if base is None else base)

    # Drop inherited proxy settings so nothing bypasses our bridge.
    for key in list(env):
        upper = key.upper()
        if upper in (
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "ALL_PROXY",
            "NO_PROXY",
            "FTP_PROXY",
            "SOCKS_PROXY",
        ):
            del env[key]

    env.update(config.env(bridge_port))
    env.pop("TANKOPENCODE_PASSWORD", None)
    env["NODE_USE_ENV_PROXY"] = "1"
    env["TANKOPENCODE_ACTIVE"] = "1"
    env["TANKOPENCODE_PROXY"] = "%s://%s:%d" % (
        config.kind,
        config.host,
        config.port,
    )
    return env


def build_command(
    opencode: str, standalone: bool, opencode_args: Sequence[str]
) -> List[str]:
    command = [opencode]
    if standalone:
        command.append("--standalone")
    command.extend(opencode_args)
    return command


def run(command: Sequence[str], env: Dict[str, str]) -> int:
    """Run OpenCode in the foreground, forwarding termination signals."""
    LOG.info("starting OpenCode: %s", " ".join(command))
    proc = subprocess.Popen(list(command), env=env)

    old_int = signal.getsignal(signal.SIGINT)
    old_term = signal.getsignal(signal.SIGTERM)
    old_hup = signal.getsignal(signal.SIGHUP)

    def terminate(_signum, _frame):
        if proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    try:
        # Ctrl+C is delivered to the whole foreground process group.  Ignore
        # it in the launcher so OpenCode can handle its own shutdown.
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, terminate)
        signal.signal(signal.SIGHUP, terminate)
        returncode = proc.wait()
    finally:
        signal.signal(signal.SIGINT, old_int)
        signal.signal(signal.SIGTERM, old_term)
        signal.signal(signal.SIGHUP, old_hup)

    if returncode < 0:
        returncode = 128 + (-returncode)
    LOG.info("OpenCode exited with status %d", returncode)
    return returncode


def install_hint() -> str:
    return (
        "OpenCode was not found on PATH.\n\n"
        "Install it first (for example with the official installer), or pass "
        "--opencode /path/to/opencode, or set TANKOPENCODE_OPENCODE."
    )
