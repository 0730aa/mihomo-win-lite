from unittest.mock import patch
import tempfile
import unittest

from winproxy import SystemProxy

class Registry:
    HKEY_CURRENT_USER = "current-user"
    KEY_QUERY_VALUE = 1
    KEY_SET_VALUE = 2
    REG_DWORD = 4
    REG_SZ = 1

    def __init__(self):
        self.values = {"ProxyEnable": (0, 4), "ProxyServer": ("old:8080", 1),
                       "AutoConfigURL": ("https://example.test/example.pac", 1)}

    def OpenKey(self, *args):
        from contextlib import nullcontext
        return nullcontext(object())

    def QueryValueEx(self, key, name):
        if name not in self.values:
            raise FileNotFoundError
        return self.values[name]

    def SetValueEx(self, key, name, reserved, kind, data):
        self.values[name] = (data, kind)

    def DeleteValue(self, key, name):
        if name not in self.values:
            raise FileNotFoundError
        del self.values[name]

class TestSystemProxy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.reg = Registry()
        with patch.dict("sys.modules", {"winreg": self.reg}):
            self.proxy = SystemProxy(self.tmp.name)
        self.proxy._refresh = lambda: None
        self.old = dict(self.reg.values)

    def test_enable_and_restore(self):
        self.proxy.enable(7890)
        self.assertEqual(self.reg.values["ProxyServer"], ("127.0.0.1:7890", 1))
        self.assertNotIn("AutoConfigURL", self.reg.values)
        self.assertTrue(self.proxy.journal.exists())
        self.proxy.restore()
        self.assertEqual(self.old, self.reg.values)
        self.assertFalse(self.proxy.journal.exists())
        self.proxy.restore()

    def test_restore_does_not_override_another_proxy(self):
        self.proxy.enable(7890)
        self.reg.values["ProxyServer"] = ("different:3128", 1)
        configured = dict(self.reg.values)
        self.proxy.restore()
        self.assertEqual(configured, self.reg.values)

if __name__ == "__main__":
    unittest.main()
