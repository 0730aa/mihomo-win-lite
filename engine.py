"""Mihomo profile preparation and loopback API; no Windows dependencies."""
import base64
import binascii
import http.client
import re
import json
import secrets
import socket
import subprocess
import time
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

import yaml

import win_tun

MAX_PROFILE = 4 * 1024 * 1024
MAX_API = 4 * 1024 * 1024
SUBSCRIPTION_USER_AGENT = "Clash.Meta"
MODES = ("rule", "global", "direct")
REMOVED = (
    "external-controller-pipe", "external-controller-unix", "external-controller-tls",
    "external-controller-cors", "external-doh-server", "external-ui", "external-ui-url",
    "external-ui-name", "tls", "listeners", "tunnels", "iptables",
    "port", "socks-port", "redir-port", "tproxy-port", "authentication",
    "skip-auth-prefixes", "lan-allowed-ips", "lan-disallowed-ips",
)

class ProfileError(ValueError):
    pass

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def fetch(url, use_system_proxy=False):
    link = url.strip()
    target = urlsplit(link)
    if target.scheme != "https" or not target.hostname or target.username or target.password or target.fragment:
        raise ProfileError("请输入不带用户名、密码或片段的 HTTPS 订阅链接。")
    # The client family negotiates a full Clash YAML with compatible providers.
    # Never follow redirects or print the URL. A proxy is used only by explicit choice.
    request = Request(link, headers={"User-Agent": SUBSCRIPTION_USER_AGENT, "Accept": "*/*"})
    proxy = ProxyHandler() if use_system_proxy else ProxyHandler({})
    with build_opener(proxy, NoRedirect()).open(request, timeout=20) as response:
        blob = response.read(MAX_PROFILE + 1)
    if len(blob) > MAX_PROFILE:
        raise ProfileError("配置大于 4 MiB。")
    return blob

_NODE_URI = re.compile(rb"(?mi)^\s*(?:ss|ssr|vless|vmess|hy2|hysteria2?|trojan|tuic|socks5?)://")

def format_hint(blob):
    raw = blob.lstrip(b"\xef\xbb\xbf \r\n\t")
    if re.match(rb"(?i)<(?:!doctype|html|head|body|script|title)\b", raw):
        return "地址返回了网页而不是 Clash YAML。请在服务商页面复制 Clash Meta/Mihomo 专用订阅。"
    if _NODE_URI.search(raw[:256_000]):
        return "地址返回了节点链接清单，而不是 Clash YAML。请用服务商提供的 Clash Meta/Mihomo 订阅。"
    if len(raw) <= 256_000:
        encoded = b"".join(raw.split()).rstrip(b"=")
        if encoded and re.fullmatch(rb"[A-Za-z0-9_+/\-]+", encoded):
            try:
                decoded = base64.b64decode(encoded + b"=" * (-len(encoded) % 4),
                                           altchars=b"-_", validate=True)
                if _NODE_URI.search(decoded):
                    return "地址返回了编码后的节点清单，而不是 Clash YAML。请用服务商提供的 Clash Meta/Mihomo 订阅。"
            except (ValueError, binascii.Error):
                pass
    return None

def bounded_yaml(blob):
    """Accept common YAML anchors, but reject cycles and excessive expansion."""
    root = yaml.compose(blob, Loader=yaml.SafeLoader)
    active, memo = set(), {}

    def measure(node):
        key = id(node)
        if key in active:
            raise ProfileError("配置含循环引用的 YAML 锚点。")
        if key in memo:
            return memo[key]
        if len(active) >= 64:
            raise ProfileError("YAML 嵌套过深。")
        active.add(key)
        if isinstance(node, yaml.nodes.MappingNode):
            children = (child for pair in node.value for child in pair)
        elif isinstance(node, yaml.nodes.SequenceNode):
            children = iter(node.value)
        else:
            children = ()
        count, height = 1, 1
        for child in children:
            n, h = measure(child)
            count += n
            height = max(height, h + 1)
            if count > 400_000 or height > 64:
                raise ProfileError("YAML 锚点展开后过大或嵌套过深。")
        active.remove(key)
        memo[key] = count, height
        return count, height

    if root is not None:
        measure(root)
    return yaml.safe_load(blob)

def prepare(blob, mixed, api, secret, dashboard=False, tun=False):
    if not 1024 <= mixed <= 65535 or not 1024 <= api <= 65535 or mixed == api:
        raise ProfileError("代理端口和 API 端口必须是不同的非特权端口。")
    if len(blob) > MAX_PROFILE:
        raise ProfileError("配置大于 4 MiB。")
    try:
        config = bounded_yaml(blob)
    except (yaml.YAMLError, UnicodeError, RecursionError):
        raise ProfileError(format_hint(blob) or "不是有效的 Clash/Mihomo YAML。") from None
    if not isinstance(config, dict) or not all(isinstance(k, str) for k in config):
        raise ProfileError(format_hint(blob) or "需要完整的 Clash/Mihomo YAML 配置。")
    if not any(k in config for k in ("rules", "proxies", "proxy-providers", "proxy-groups")):
        raise ProfileError("未找到 Clash 规则、代理节点、策略组或订阅提供器。")
    for key in REMOVED:
        config.pop(key, None)
    if isinstance(config.get("dns"), dict):
        config["dns"].pop("listen", None)
    config.update({
        "mixed-port": mixed, "bind-address": "127.0.0.1", "allow-lan": False,
        "external-controller": f"127.0.0.1:{api}", "secret": secret, "tun": {"enable": False},
        "profile": {"store-selected": True}, "log-level": "warning",
    })
    if tun:
        config["tun"] = {
            "enable": True, "device": win_tun.DEVICE, "stack": "mixed",
            "auto-route": True, "auto-detect-interface": True, "strict-route": True,
            "dns-hijack": ["any:53", "tcp://any:53"],
        }
        dns = config.get("dns")
        if not isinstance(dns, dict):
            dns = {}
            config["dns"] = dns
        dns["enable"] = True
        dns.setdefault("enhanced-mode", "redir-host")
        dns.setdefault("default-nameserver", ["1.1.1.1", "8.8.8.8"])
        dns.setdefault("nameserver", ["https://1.1.1.1/dns-query", "https://8.8.8.8/dns-query"])
    if dashboard:
        config["external-ui"] = "dashboard"
    return yaml.safe_dump(config, allow_unicode=True, sort_keys=False)

def choose_core(directory, saved=None, manual=None):
    """Prefer the packaged core to stale preferences, without searching PATH."""
    base = Path(directory)
    if manual and Path(manual).is_file():
        return Path(manual), "手动选择"
    bundled = base / "mihomo.exe"
    if bundled.is_file():
        return bundled, "同目录自动识别"
    # An explicitly selected core remains valid when running the source-only app.
    if saved and isinstance(saved, str) and Path(saved).is_file():
        return Path(saved), "上次选择"
    return None, "未找到同目录的 mihomo.exe"

def atomic_write(path, value):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(value, encoding="utf-8")
    tmp.replace(path)

class Core:
    def __init__(self, home, executable, mixed=7890, controller=9090, tun=False):
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True)
        self.executable = str(Path(executable).resolve())
        self.mixed, self.controller = mixed, controller
        self.tun = tun
        self.secret = secrets.token_urlsafe(32)
        self.dashboard = (self.home / "dashboard" / "index.html").is_file()
        self.process = None
        self.path = self.home / "runtime.yaml"
        self.log = self.home / "core.log"
        self.launch_log = self.home / "core-runtime.log"
        self._log_reader = None
        self.args = [self.executable, "-d", str(self.home), "-f", str(self.path)]
        self.flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    def call(self, path, method="GET", data=None):
        headers = {"Authorization": "Bearer " + self.secret}
        if data is not None:
            headers["Content-Type"] = "application/json"
        conn = http.client.HTTPConnection("127.0.0.1", self.controller, timeout=2)
        try:
            conn.request(method, path, None if data is None else json.dumps(data), headers)
            response = conn.getresponse()
            if response.status == 204:
                return None
            if response.status != 200:
                raise RuntimeError(f"Mihomo API 返回 HTTP {response.status}。")
            payload = response.read(MAX_API + 1)
            if len(payload) > MAX_API:
                raise RuntimeError("Mihomo API 响应过大。")
            return json.loads(payload)
        finally:
            conn.close()

    def start(self, blob):
        if self.process and self.process.poll() is None:
            raise RuntimeError("内核已启动。")
        if self.tun and not win_tun.is_admin():
            raise RuntimeError("TUN 需要 Windows 管理员权限。请关闭并以管理员身份重新打开。")
        if self.tun and win_tun.link_present():
            raise RuntimeError("TUN 网卡已存在。请先结束旧客户端或上一轮 Mihomo，再启动 TUN。")
        for port in (self.mixed, self.controller):
            try:
                with socket.socket() as check:
                    check.bind(("127.0.0.1", port))
            except OSError:
                raise RuntimeError(f"本机端口 {port} 已被占用，请先关闭冲突程序或修改端口。") from None
        atomic_write(self.path, prepare(blob, self.mixed, self.controller, self.secret, self.dashboard, self.tun))
        try:
            with self.log.open("wb") as log:
                checked = subprocess.run(self.args + ["-t"], cwd=self.home, stdout=log,
                                         stderr=subprocess.STDOUT, timeout=30, creationflags=self.flags)
                if checked.returncode != 0:
                    raise RuntimeError("配置未通过 Mihomo 检查。可在本地查看 core.log。")
            child_options = win_tun.hidden_console() if self.tun else {"creationflags": self.flags}
            self.process = subprocess.Popen(self.args, cwd=self.home, stdin=subprocess.DEVNULL,
                                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **child_options)
            import threading
            self._log_reader = threading.Thread(target=self._drain_log,
                                                args=(self.process.stdout,), daemon=True)
            self._log_reader.start()
            deadline = time.monotonic() + (30 if self.tun else 10)
            healthy_since = None
            while time.monotonic() < deadline and self.process.poll() is None:
                try:
                    version = self.call("/version")
                    with socket.create_connection(("127.0.0.1", self.mixed), timeout=.4):
                        if not self.tun:
                            return version
                    configured = self.call("/configs").get("tun", {}).get("enable") is True
                    if configured and win_tun.link_present():
                        now = time.monotonic()
                        if healthy_since is None:
                            healthy_since = now
                        elif now - healthy_since >= .3 and self.process.poll() is None:
                            return version
                    else:
                        healthy_since = None
                except (OSError, RuntimeError, ValueError):
                    healthy_since = None
                time.sleep(.15)
            if self.tun:
                raise RuntimeError("未同时确认 TUN 网卡与内核启用状态，已停止内核。请查看本地 core-runtime.log。")
            raise RuntimeError("内核未就绪。请检查端口、配置或本地 core-runtime.log。")
        except BaseException:
            self.stop()
            raise

    def _drain_log(self, source):
        # Limit the private local log to its first 256 KiB; always drain the pipe.
        remaining = 256 * 1024
        try:
            log = self.launch_log.open("wb", buffering=0)
        except OSError:
            log = None
        try:
            with source:
                while chunk := source.read1(4096):
                    if log is not None and remaining > 0:
                        segment = chunk[:remaining]
                        try:
                            log.write(segment)
                        except OSError:
                            remaining = 0
                        else:
                            remaining -= len(segment)
        finally:
            if log is not None:
                log.close()

    def stop(self):
        if self.process and self.process.poll() is None:
            if self.tun:
                try:
                    if win_tun.request_interrupt(self.process.pid):
                        self.process.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=4)
        if self._log_reader:
            self._log_reader.join(timeout=1)
            self._log_reader = None
        self.process = None
        self.path.unlink(missing_ok=True)

    def set_mode(self, mode):
        if mode not in MODES:
            raise ValueError("无效的代理模式。")
        self.call("/configs", "PATCH", {"mode": mode})

    def selectors(self):
        items = self.call("/proxies")["proxies"]
        return {name: value for name, value in items.items()
                if value.get("type") == "Selector" and isinstance(value.get("all"), list)}

    def select(self, group, node):
        self.call("/proxies/" + quote(group, safe=""), "PUT", {"name": node})
