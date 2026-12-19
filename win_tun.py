"""Windows-specific TUN startup checks and graceful Mihomo console exit."""
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import time

DEVICE = "MihomoWinLiteTUN"

def is_admin():
    return sys.platform == "win32" and bool(ctypes.windll.shell32.IsUserAnAdmin())

def link_present():
    # IP Helper API: ConvertInterfaceAliasToLuidW and ConvertInterfaceLuidToIndex.
    # The adapter must actually be registered, not merely listed in a YAML config.
    if sys.platform != "win32":
        return False
    api = ctypes.windll.iphlpapi
    luid, index = ctypes.c_ulonglong(), ctypes.c_ulong()
    return (api.ConvertInterfaceAliasToLuid(DEVICE, ctypes.byref(luid)) == 0
            and api.ConvertInterfaceLuidToIndex(ctypes.byref(luid), ctypes.byref(index)) == 0
            and index.value != 0)

def hidden_console():
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return {"creationflags": subprocess.CREATE_NEW_CONSOLE, "startupinfo": info}

def request_interrupt(pid):
    # The helper is a separate process and attaches only to the private console
    # created together with the app's owned Mihomo subprocess.
    if getattr(sys, "frozen", False):
        command = [sys.executable, "--mihomo-interrupt", str(pid)]
    else:
        # Console behavior is controlled by creationflags, including under pythonw.
        command = [sys.executable, str(Path(__file__).resolve()), "--mihomo-interrupt", str(pid)]
    env = os.environ.copy()
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, timeout=3, env=env,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    return result.returncode == 0

def interrupt_helper(argv):
    if sys.platform != "win32" or len(argv) != 2 or argv[0] != "--mihomo-interrupt":
        return 2
    try:
        pid = int(argv[1])
    except ValueError:
        return 2
    if not 0 < pid < 2**32:
        return 2
    api = ctypes.windll.kernel32
    api.FreeConsole()
    if not api.AttachConsole(pid):
        return 1
    try:
        if not api.SetConsoleCtrlHandler(None, 1):
            return 1
        sent = api.GenerateConsoleCtrlEvent(0, 0)  # CTRL_C_EVENT in this console only
        if sent:
            time.sleep(.3)
        return 0 if sent else 1
    finally:
        api.FreeConsole()

if __name__ == "__main__":
    raise SystemExit(interrupt_helper(sys.argv[1:]))
