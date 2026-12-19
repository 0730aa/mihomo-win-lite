import base64
import os
from unittest.mock import MagicMock, patch
import socket
import tempfile
import unittest

import yaml
from engine import Core, ProfileError, choose_core, fetch, prepare
from pathlib import Path

DIRECT = b"""proxies:
  - {name: Backup, type: direct}
proxy-groups:
  - {name: Test Group, type: select, proxies: [DIRECT, Backup]}
rules:
  - MATCH,Test Group
"""

def ports():
    with socket.socket() as a, socket.socket() as b:
        a.bind(("127.0.0.1", 0))
        b.bind(("127.0.0.1", 0))
        return a.getsockname()[1], b.getsockname()[1]

class TestProfile(unittest.TestCase):
    def test_controls_and_tun_removed(self):
        extras = b"""
allow-lan: true
external-controller: '0.0.0.0:8000'
external-controller-pipe: pipe
external-controller-unix: socket
external-controller-tls: '0.0.0.0:8443'
external-controller-cors: {allow-origins: ['*']}
listeners: [{name: external, port: 1234}]
tunnels: []
dns: {enable: true, listen: '0.0.0.0:53'}
tun: {enable: true}
"""
        x = yaml.safe_load(prepare(DIRECT + extras, 7891, 9091, "test"))
        self.assertEqual(x["mixed-port"], 7891)
        self.assertEqual(x["external-controller"], "127.0.0.1:9091")
        self.assertEqual(x["secret"], "test")
        self.assertEqual(x["tun"], {"enable": False})
        self.assertEqual(x["bind-address"], "127.0.0.1")
        self.assertIs(x["allow-lan"], False)
        for k in ("listeners", "tunnels", "external-controller-tls", "external-controller-pipe",
                  "external-controller-unix", "external-controller-cors"):
            self.assertNotIn(k, x)
        self.assertNotIn("listen", x["dns"])

    def test_rejects_wrong_formats_and_invalid_ports(self):
        for content in (b"ss://abc", b'{"outbounds":[]}', b"rules: [", b"foo: &x {a: *x}"):
            with self.subTest(content=content), self.assertRaises(ProfileError):
                prepare(content, 7891, 9091, "test")
        for values in [(0, 7890), (7890, 7890), (65536, 7891)]:
            with self.subTest(values=values), self.assertRaises(ProfileError):
                prepare(DIRECT, *values, "test")

    def test_yaml_anchors_and_merge(self):
        fixture = b"""anchor: &base {type: http, interval: 86400}
rule-providers:
  synthetic: {<<: *base, behavior: domain, url: 'https://example.test/demo.mrs'}
rules: [MATCH,DIRECT]
"""
        loaded = yaml.safe_load(prepare(fixture, 7891, 9091, "test"))
        self.assertEqual(loaded["rule-providers"]["synthetic"]["interval"], 86400)
        self.assertEqual(loaded["rule-providers"]["synthetic"]["type"], "http")

    def test_managed_tun_is_explicit_and_windows_safe(self):
        input_yaml = DIRECT + b"tun: {enable: true, auto-redirect: true, device: other}\ndns: {listen: '0.0.0.0:53', nameserver: ['192.0.2.53']}\n"
        raw = yaml.safe_load(prepare(input_yaml, 7891, 9091, "test", dashboard=True, tun=True))
        self.assertTrue(raw["tun"]["enable"])
        self.assertTrue(raw["tun"]["auto-route"])
        self.assertEqual(raw["tun"]["device"], "MihomoWinLiteTUN")
        self.assertNotIn("auto-redirect", raw["tun"])
        self.assertEqual(raw["dns"]["nameserver"], ["192.0.2.53"])
        self.assertNotIn("listen", raw["dns"])
        self.assertEqual(raw["external-ui"], "dashboard")

    def test_packaged_core_wins_over_previous_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            saved = path / "old.exe"
            saved.touch()
            official = path / "mihomo.exe"
            official.touch()
            self.assertEqual(choose_core(path, str(saved)), (official, "同目录自动识别"))
            self.assertEqual(choose_core(path, str(official), saved), (saved, "手动选择"))
            official.unlink()
            self.assertEqual(choose_core(path, str(saved))[0], saved)
            self.assertIsNone(choose_core(path, None)[0])

    def test_subscription_negotiates_clash_yaml_without_exposing_url(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = DIRECT
        with patch("engine.build_opener") as build:
            build.return_value.open.return_value = response
            self.assertEqual(fetch("https://example.test/public-synthetic-test"), DIRECT)
            request = build.return_value.open.call_args.args[0]
            self.assertEqual(request.get_header("User-agent"), "Clash.Meta")
            self.assertEqual(build.call_args.args[0].proxies, {})
        with patch("engine.ProxyHandler") as proxy, patch("engine.build_opener") as build:
            build.return_value.open.return_value = response
            fetch("https://example.test/public-synthetic-test", use_system_proxy=True)
            proxy.assert_called_once_with()

    def test_distinguishes_encoded_list_and_html_without_showing_content(self):
        text = b"ss://synthetic-only@reserved.example:9999"
        with self.assertRaisesRegex(ProfileError, "节点清单") as err:
            prepare(base64.b64encode(text), 7890, 9090, "test")
        self.assertNotIn("synthetic-only", str(err.exception))
        with self.assertRaisesRegex(ProfileError, "网页"):
            prepare(b"<!doctype html><html>example</html>", 7890, 9090, "test")

    def test_subscription_https_only(self):
        for url in ("http://example.test", "file:///test.yaml", "https://a:b@example.test", "https://example.test/#fragment"):
            with self.subTest(url=url), self.assertRaises(ProfileError):
                fetch(url)

    def test_rejects_bound_port_without_starting(self):
        with tempfile.TemporaryDirectory() as tmp, socket.socket() as occupied:
            occupied.bind(("127.0.0.1", 0))
            occupied.listen()
            port = occupied.getsockname()[1]
            instance = Core(tmp, "not-needed", port, 9091)
            with self.assertRaisesRegex(RuntimeError, "端口"):
                instance.start(DIRECT)
            self.assertIsNone(instance.process)
            self.assertFalse(instance.path.exists())

    @unittest.skipUnless(os.getenv("MIHOMO_TEST_EXE"), "Set MIHOMO_TEST_EXE for real-core integration")
    def test_real_core(self):
        with tempfile.TemporaryDirectory() as tmp:
            mixed, control = ports()
            instance = Core(tmp, os.environ["MIHOMO_TEST_EXE"], mixed, control)
            try:
                self.assertIn("version", instance.start(DIRECT))
                self.assertIn("Backup", instance.selectors()["Test Group"]["all"])
                instance.select("Test Group", "Backup")
                self.assertEqual(instance.selectors()["Test Group"]["now"], "Backup")
                instance.set_mode("direct")
                self.assertEqual(instance.call("/configs")["mode"], "direct")
            finally:
                instance.stop()
            self.assertIsNone(instance.process)
            self.assertFalse(instance.path.exists())

if __name__ == "__main__":
    unittest.main()
