"""Temporary WinINET proxy ownership and recovery for the current user."""
import ctypes
import json
from pathlib import Path
from engine import atomic_write

KEY = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
FIELDS = ("ProxyEnable", "ProxyServer", "ProxyOverride", "AutoConfigURL")

class SystemProxy:
    def __init__(self, home):
        import winreg
        self.reg = winreg
        self.journal = Path(home) / "system-proxy-recovery.json"

    def _read(self, key, name):
        try:
            data, kind = self.reg.QueryValueEx(key, name)
            return [data, kind]
        except FileNotFoundError:
            return None

    def _write(self, key, name, value):
        if value is None:
            try:
                self.reg.DeleteValue(key, name)
            except FileNotFoundError:
                pass
        else:
            self.reg.SetValueEx(key, name, 0, value[1], value[0])

    @staticmethod
    def _refresh():
        refresh = ctypes.windll.wininet.InternetSetOptionW
        refresh(None, 39, None, 0)  # INTERNET_OPTION_SETTINGS_CHANGED
        refresh(None, 37, None, 0)  # INTERNET_OPTION_REFRESH

    def enable(self, port):
        g = self.reg
        if self.journal.exists():
            self.restore()
        with g.OpenKey(g.HKEY_CURRENT_USER, KEY, 0, g.KEY_QUERY_VALUE | g.KEY_SET_VALUE) as key:
            prior = {name: self._read(key, name) for name in FIELDS}
            target = {"ProxyEnable": [1, g.REG_DWORD], "ProxyServer": [f"127.0.0.1:{port}", g.REG_SZ],
                      "ProxyOverride": ["localhost;127.*;[::1];<local>", g.REG_SZ], "AutoConfigURL": None}
            atomic_write(self.journal, json.dumps({"before": prior, "target": target}))
            try:
                for name in (*FIELDS[1:], FIELDS[0]):
                    self._write(key, name, target[name])
                self._refresh()
            except OSError:
                self.restore()
                raise

    def restore(self):
        if not self.journal.exists():
            return
        g = self.reg
        state = json.loads(self.journal.read_text(encoding="utf-8"))
        with g.OpenKey(g.HKEY_CURRENT_USER, KEY, 0, g.KEY_QUERY_VALUE | g.KEY_SET_VALUE) as key:
            # If another program took over the server, do not overwrite its settings.
            cur = self._read(key, "ProxyServer")
            if cur in (state["target"]["ProxyServer"], state["before"]["ProxyServer"]):
                for name in ("ProxyEnable", "ProxyOverride", "AutoConfigURL", "ProxyServer"):
                    if self._read(key, name) == state["target"][name]:
                        self._write(key, name, state["before"][name])
                self._refresh()
        self.journal.unlink()
