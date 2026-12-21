#!/usr/bin/env python3
"""Optional end-to-end check against a real OpenCode installation.

Not part of the default unit test run because it needs network access, a
working OpenCode login, and a free model.  Run manually with:

    python3 tests/e2e_opencode.py

It starts a local SOCKS5 proxy (and later an authenticated HTTP proxy), puts
the TankOpenCode bridge in front of it, then runs a one-shot OpenCode request
using the same environment the launcher builds.
"""

import os
import shutil
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "lib"))
sys.path.insert(0, os.path.dirname(__file__))

from fake_proxies import FakeHttpProxy, FakeSocks5Proxy  # noqa: E402
from tankopencode import launcher  # noqa: E402
from tankopencode.bridge import ProxyBridge  # noqa: E402
from tankopencode.models import ProxyConfig  # noqa: E402

MODEL = os.environ.get("TANKOPENCODE_E2E_MODEL", "opencode/big-pickle")
PROMPT = "Reply with exactly this token and nothing else: PROXY_OK"
TOKEN = "PROXY_OK"


def run_case(name, proxy, config):
    bridge = ProxyBridge(config)
    port = bridge.start()
    env = launcher.build_env(config, port)
    command = [
        shutil.which("opencode"),
        "--standalone",
        "run",
        "-m",
        MODEL,
        PROMPT,
    ]
    print("== %s: %s via bridge 127.0.0.1:%d ==" % (name, config.describe(), port))
    try:
        proc = subprocess.run(
            command,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=180,
        )
    finally:
        bridge.stop()
        proxy.stop()
    output = proc.stdout or ""
    tail = output[-2000:]
    if proc.returncode != 0 or TOKEN not in output:
        print(tail)
        raise SystemExit("%s FAILED (exit %d)" % (name, proc.returncode))
    print("%s OK" % name)
    print(tail.strip().splitlines()[-1][:200])


def main():
    opencode = shutil.which("opencode")
    if not opencode:
        raise SystemExit("opencode not found on PATH")
    print("OpenCode:", opencode)

    socks = FakeSocks5Proxy()
    socks.start()
    run_case(
        "SOCKS5 (no auth)",
        socks,
        ProxyConfig("socks5", "127.0.0.1", socks.port),
    )

    http = FakeHttpProxy("alice", "s3cret")
    http.start()
    run_case(
        "HTTP (Basic auth)",
        http,
        ProxyConfig("http", "127.0.0.1", http.port, "alice", "s3cret"),
    )
    print("All end-to-end checks passed.")


if __name__ == "__main__":
    main()
