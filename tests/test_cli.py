import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "lib"))
sys.path.insert(0, os.path.dirname(__file__))

from fake_proxies import EchoServer, FakeHttpProxy, FakeSocks5Proxy  # noqa: E402
from tankopencode import launcher  # noqa: E402
from tankopencode.models import ProxyConfig  # noqa: E402

BIN = os.path.join(ROOT, "bin", "tankopencode")


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="tankopencode-test-")
        self.env = os.environ.copy()
        self.env.pop("TANKOPENCODE_PASSWORD", None)
        self.env.pop("TANKOPENCODE_OPENCODE", None)
        self.env["XDG_CONFIG_HOME"] = os.path.join(self.tmp, "config")
        self.env["XDG_STATE_HOME"] = os.path.join(self.tmp, "state")
        self.env["TANKOPENCODE_LIBDIR"] = os.path.join(ROOT, "lib")
        self.socks = FakeSocks5Proxy()
        self.socks.start()

    def tearDown(self):
        self.socks.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, args, input_text=None, env=None):
        return subprocess.run(
            [sys.executable, BIN] + args,
            input=input_text,
            text=True,
            capture_output=True,
            env=env or self.env,
            timeout=30,
        )

    def base_args(self, kind="socks5", port=None):
        return [
            "--dry-run",
            "--no-test",
            "--no-remember",
            "--opencode",
            "/bin/true",
            "--type",
            kind,
            "--host",
            "127.0.0.1",
            "--port",
            str(port if port is not None else self.socks.port),
        ]

    def test_dry_run_socks5_no_auth(self):
        proc = self.run_cli(self.base_args() + ["--no-auth"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["proxy"]["kind"], "socks5")
        self.assertFalse(payload["proxy"]["auth"])
        self.assertEqual(payload["command"], ["/bin/true", "--standalone"])
        bridge_port = payload["bridge"]["port"]
        self.assertGreater(bridge_port, 0)
        self.assertEqual(
            payload["env"]["HTTPS_PROXY"], "http://127.0.0.1:%d" % bridge_port
        )
        self.assertEqual(
            payload["env"]["http_proxy"], "http://127.0.0.1:%d" % bridge_port
        )
        self.assertIn("localhost", payload["env"]["NO_PROXY"])

    def test_dry_run_http_auth_password_from_stdin(self):
        proxy = FakeHttpProxy("alice", "topsecret")
        proxy.start()
        try:
            args = self.base_args("http", proxy.port) + [
                "--username",
                "alice",
                "--password-stdin",
            ]
            proc = self.run_cli(args, input_text="topsecret\n")
        finally:
            proxy.stop()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["proxy"]["kind"], "http")
        self.assertTrue(payload["proxy"]["auth"])
        self.assertEqual(payload["proxy"]["username"], "alice")
        self.assertNotIn("topsecret", proc.stdout)
        self.assertNotIn("topsecret", proc.stderr)
        self.assertNotIn("topsecret", json.dumps(payload))

    def test_password_env_is_not_leaked(self):
        env = dict(self.env)
        env["TANKOPENCODE_PASSWORD"] = "envsecret"
        proc = self.run_cli(
            self.base_args("http") + ["--username", "alice"], env=env
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("envsecret", proc.stdout)
        self.assertNotIn("envsecret", proc.stderr)

    def test_passthrough_arguments(self):
        proc = self.run_cli(
            self.base_args()
            + ["--no-auth", "--", "run", "--model", "x/y", "hello world"]
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(
            payload["command"],
            ["/bin/true", "--standalone", "run", "--model", "x/y", "hello world"],
        )

    def test_invalid_port(self):
        proc = self.run_cli(self.base_args(port="70000") + ["--no-auth"])
        self.assertEqual(proc.returncode, 2)
        self.assertIn("port", proc.stderr.lower())

    def test_missing_opencode(self):
        args = [
            "--dry-run",
            "--no-test",
            "--no-remember",
            "--no-auth",
            "--type",
            "socks5",
            "--host",
            "127.0.0.1",
            "--port",
            str(self.socks.port),
            "--opencode",
            "/nonexistent/opencode",
        ]
        proc = self.run_cli(args)
        self.assertEqual(proc.returncode, 4)
        self.assertIn("not found", proc.stderr.lower())

    def test_non_interactive_requires_auth_choice(self):
        proc = self.run_cli(self.base_args())
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--no-auth", proc.stderr)

    def test_remember_preferences_without_password(self):
        args = [
            "--dry-run",
            "--no-test",
            "--opencode",
            "/bin/true",
            "--type",
            "http",
            "--host",
            "127.0.0.1",
            "--port",
            "8080",
            "--username",
            "alice",
            "--password-stdin",
        ]
        proc = self.run_cli(args, input_text="rememberme\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        config_file = os.path.join(self.tmp, "config", "tankopencode", "config.json")
        with open(config_file, "r", encoding="utf-8") as handle:
            raw = handle.read()
        data = json.loads(raw)
        self.assertEqual(data["kind"], "http")
        self.assertEqual(data["host"], "127.0.0.1")
        self.assertEqual(data["port"], 8080)
        self.assertEqual(data["username"], "alice")
        self.assertNotIn("rememberme", raw)

        # Second run can reuse the saved non-secret settings.
        proc2 = self.run_cli(
            [
                "--dry-run",
                "--no-test",
                "--opencode",
                "/bin/true",
                "--password-stdin",
            ],
            input_text="rememberme\n",
        )
        self.assertEqual(proc2.returncode, 0, proc2.stderr)
        payload = json.loads(proc2.stdout)
        self.assertEqual(payload["proxy"]["host"], "127.0.0.1")
        self.assertEqual(payload["proxy"]["port"], 8080)
        self.assertEqual(payload["proxy"]["kind"], "http")

    def test_failed_proxy_test_exits_nonzero(self):
        auth_proxy = FakeSocks5Proxy("alice", "s3cret")
        auth_proxy.start()
        echo = EchoServer()
        echo_port = echo.start()
        try:
            args = [
                "--no-remember",
                "--opencode",
                "/bin/true",
                "--type",
                "socks5",
                "--host",
                "127.0.0.1",
                "--port",
                str(auth_proxy.port),
                "--no-auth",
                "--test-target",
                "127.0.0.1:%d" % echo_port,
            ]
            proc = self.run_cli(args)
        finally:
            auth_proxy.stop()
            echo.stop()
        self.assertEqual(proc.returncode, 3)
        self.assertIn("failed", proc.stderr.lower())

    def test_build_env(self):
        config = ProxyConfig("socks5", "proxy.example", 1080, "alice", "pw")
        base = {
            "PATH": "/usr/bin",
            "HTTP_PROXY": "http://old:1",
            "https_proxy": "http://old:2",
            "NO_PROXY": "*",
            "TANKOPENCODE_PASSWORD": "pw",
            "KEEP": "yes",
        }
        env = launcher.build_env(config, 34567, base=base)
        self.assertEqual(env["HTTPS_PROXY"], "http://127.0.0.1:34567")
        self.assertEqual(env["ALL_PROXY"], "http://127.0.0.1:34567")
        self.assertEqual(env["no_proxy"], "127.0.0.1,localhost,::1")
        self.assertEqual(env["KEEP"], "yes")
        self.assertNotIn("TANKOPENCODE_PASSWORD", env)
        self.assertNotIn("pw", json.dumps(env))
        self.assertEqual(env["TANKOPENCODE_PROXY"], "socks5://proxy.example:1080")


if __name__ == "__main__":
    unittest.main()
