"""Run Windows smoke tests on the exact ZIP, without taking over runner routing."""
import http.client
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
from zipfile import ZipFile

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as client
from engine import Core, prepare
import win_tun

CONFIG = b'rules: ["MATCH,DIRECT"]\n'
EXPECTED = "v1.19.35"

def free_ports():
    with socket.socket() as a, socket.socket() as b:
        for s in (a, b):
            s.bind(("127.0.0.1", 0))
        return a.getsockname()[1], b.getsockname()[1]

def get(port, path):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()

def safe_test_profile(*args, **kwargs):
    profile = yaml.safe_load(prepare(*args, **kwargs))
    profile["tun"].update({"auto-route": False, "strict-route": False,
                           "auto-detect-interface": False, "dns-hijack": []})
    profile.pop("dns", None)
    return yaml.safe_dump(profile)

def wait_gone():
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        if not win_tun.link_present():
            return
        time.sleep(.3)
    raise AssertionError("The TUN adapter still exists after stopping the isolated core")

def run(path):
    if sys.platform != "win32" or not win_tun.is_admin():
        raise RuntimeError("This smoke test requires an administrator on an isolated Windows runner.")
    with tempfile.TemporaryDirectory(prefix="Mihomo portable test ") as tmp:
        base = Path(tmp)
        with ZipFile(path) as z:
            root = base / Path(z.namelist()[0]).parts[0]
            if z.testzip() is not None:
                raise AssertionError("Final ZIP is damaged")
            z.extractall(base)
        app, exe = root / "MihomoWinLite.exe", root / "mihomo.exe"
        (root / "config.yaml").write_bytes((root / "config.tun.example.yaml").read_bytes())
        subprocess.run(["cmd.exe", "/d", "/c", "start-core.bat", "--check"],
                       cwd=root, timeout=60, check=True)
        assert (root / "panel-v1.280.2" / "index.html").is_file()
        print("Windows: BAT validated the real bundled core, TUN config and panel.", flush=True)
        assert app.read_bytes()[:2] == b"MZ" and exe.read_bytes()[:2] == b"MZ"
        home = base / "test profile"
        home.mkdir()
        with patch("app.bundle_dir", return_value=root):
            assert client.bundled_panel(home) is None
            assert client.bundled_panel(home) is None  # repeated launch is idempotent
        assert (home / "dashboard" / "index.html").is_file()
        core = Core(home, exe, *free_ports())
        try:
            version = core.start(CONFIG)["version"]
            assert version == EXPECTED, version
            # Check assets via the core's actual mounted path, not just ZIP contents.
            status, document = get(core.controller, "/ui/")
            assert status == 200 and b"MetaCubeXD" in document
            match = re.search(rb'src="(\./_nuxt/[^"]+\.js)"', document)
            assert match and get(core.controller, "/ui/" + match.group(1).decode()[2:])[0] == 200
            assert get(core.controller, "/version")[0] == 401
            core.set_mode("direct")
            assert core.call("/configs")["mode"] == "direct"
            print("Windows: bundled core, local dashboard and authenticated API passed.", flush=True)
        finally:
            core.stop()

        tun = Core(home, exe, *free_ports(), tun=True)
        test_config = home / "tun-validation.yaml"
        test_config.write_text(prepare(CONFIG, tun.mixed, tun.controller, tun.secret, tun=True), encoding="utf-8")
        subprocess.run([str(exe), "-t", "-d", str(home), "-f", str(test_config)], timeout=30, check=True)
        try:
            with patch("engine.prepare", side_effect=safe_test_profile):
                assert tun.start(CONFIG)["version"] == EXPECTED
                assert win_tun.link_present(), "Windows lost the TUN adapter immediately after readiness"
                assert tun.call("/configs")["tun"]["enable"], "Mihomo no longer reports active TUN"
                print("Windows: TUN interface registered in isolated mode (routing and DNS untouched).", flush=True)
        except Exception:
            if tun.launch_log.exists():
                print(tun.launch_log.read_text(encoding="utf-8", errors="replace")[-5000:], flush=True)
            raise
        finally:
            tun.stop()
        wait_gone()
        print("Windows: isolated TUN adapter removed after stop.", flush=True)

if __name__ == "__main__":
    run(Path(sys.argv[1]))
