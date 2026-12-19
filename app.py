"""Mihomo Win Lite desktop app."""
import json
import os
import queue
from pathlib import Path
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from urllib.error import HTTPError, URLError
import webbrowser

from dashboard import VERSION as DASHBOARD_VERSION, fetch_dashboard, install_dashboard
from engine import Core, MODES, MAX_PROFILE, ProfileError, atomic_write, choose_core, fetch, prepare
from winproxy import SystemProxy
import win_tun

MODES_ZH = dict(zip(MODES, ("规则", "全局", "直连")))
RELEASES = "https://github.com/MetaCubeX/mihomo/releases"
APP = "Mihomo Win Lite"

def bundle_dir():
    entry = sys.executable if getattr(sys, "frozen", False) else __file__
    return Path(entry).resolve().parent

def bundled_panel(home):
    archive = bundle_dir() / "metacubexd.tgz"
    if not archive.is_file() or (home / "dashboard" / "index.html").is_file():
        return None
    try:
        from dashboard import MAX_DOWNLOAD
        with archive.open("rb") as file:
            install_dashboard(home, file.read(MAX_DOWNLOAD + 1))
    except (OSError, RuntimeError, ValueError):
        return "内置面板校验或安装失败。可检查压缩包是否完整。"
    return None

class App:
    def __init__(self, root, home):
        self.root, self.home = root, home
        self.core = None
        self.proxy = SystemProxy(home)
        self.proxy_on = False
        self.busy = False
        self.groups = {}
        self.results = queue.Queue()
        self.profile = home / "profile.yaml"
        self.settings = home / "settings.json"
        self.core_override = None
        if self.settings.exists():
            try:
                self.saved = json.loads(self.settings.read_text(encoding="utf-8"))
                if not isinstance(self.saved, dict):
                    self.saved = {}
            except (OSError, ValueError):
                self.saved = {}
        else:
            self.saved = {}
        self.proxy.restore()
        panel_warning = bundled_panel(home)
        root.title(APP)
        root.minsize(680, 520)
        root.geometry("760x550")
        root.protocol("WM_DELETE_WINDOW", self.close)
        ttk.Style().configure("Heading.TLabel", font=("Microsoft YaHei UI", 20, "bold"))
        main = ttk.Frame(root, padding=22)
        main.pack(fill="both", expand=True)
        ttk.Label(main, text=APP, style="Heading.TLabel").pack(anchor="w")
        self.status = tk.StringVar(value=panel_warning or "未启动 · 导入配置后启动")
        ttk.Label(main, textvariable=self.status).pack(anchor="w", pady=(4, 16))
        setup = ttk.LabelFrame(main, text=" 配置与内核 ", padding=11)
        setup.pack(fill="x")
        self.profile_text = tk.StringVar(value="已保存一个配置" if self.profile.exists() else "尚未导入")
        ttk.Label(setup, textvariable=self.profile_text).pack(anchor="w")
        self.core_label = tk.StringVar()
        ttk.Label(setup, textvariable=self.core_label).pack(anchor="w", pady=(3, 0))
        self.detect_core()
        row = ttk.Frame(setup)
        row.pack(fill="x", pady=(7, 0))
        self.controls = []
        self.button(row, "导入 YAML", self.import_file)
        self.button(row, "导入 HTTPS 订阅", self.import_url)
        self.button(row, "更换内核（可选）", self.pick_core)
        ttk.Button(row, text="官方内核下载", command=lambda: webbrowser.open(RELEASES)).pack(side="left", padx=(0, 7))
        self.use_sub_proxy = tk.BooleanVar(value=False)
        self.sub_proxy_box = ttk.Checkbutton(setup, text="下载订阅时使用系统代理（可选）", variable=self.use_sub_proxy)
        self.sub_proxy_box.pack(anchor="w", pady=(5, 0))
        run = ttk.LabelFrame(main, text=" 连接 ", padding=11)
        run.pack(fill="x", pady=(12, 0))
        row = ttk.Frame(run)
        row.pack(fill="x")
        ports = ttk.Frame(run)
        ports.pack(fill="x", pady=(7, 0))
        self.mixed = self.entry(ports, "代理端口", self.saved.get("mixed", 7890))
        self.api = self.entry(ports, "API 端口", self.saved.get("api", 9090))
        self.tun = tk.BooleanVar(value=False)
        self.tun_btn = ttk.Checkbutton(ports, text="TUN（管理员）", variable=self.tun)
        self.tun_btn.pack(side="left", padx=(7, 0))
        self.start_btn = self.button(row, "启动", self.start)
        self.stop_btn = self.button(row, "停止", self.stop)
        self.proxy_btn = self.button(row, "开启系统代理", self.toggle_proxy)
        self.mode = self.combo(row, list(MODES_ZH.values()), 9, self.mode_change)
        self.mode.set("规则")
        row = ttk.Frame(run)
        row.pack(fill="x", pady=(9, 0))
        self.group = self.combo(row, [], 21, lambda _: self.sync_nodes())
        self.node = self.combo(row, [], 23)
        self.apply_btn = self.button(row, "切换节点", self.change_node)
        dash = ttk.LabelFrame(main, text=" 开源面板 · MetaCubeXD ", padding=11)
        dash.pack(fill="x", pady=(12, 0))
        self.install_btn = self.button(dash, "安装官方面板", self.install_panel)
        self.open_btn = self.button(dash, "打开本机面板", self.open_panel)
        self.secret_btn = self.button(dash, "复制当前 API 密钥", self.copy_secret)
        self.panel_label = tk.StringVar()
        ttk.Label(dash, textvariable=self.panel_label).pack(side="left")
        foot = ttk.Frame(main)
        foot.pack(fill="x", pady=(12, 0))
        ttk.Label(foot, text="TUN 和系统代理分开使用。开 TUN 之前，请先退出其它 VPN 或代理客户端。").pack(side="left")
        ttk.Button(foot, text="打开本地数据目录", command=lambda: os.startfile(str(home))).pack(side="right")
        self.set_controls()
        root.after(100, self.poll)

    def button(self, box, label, action):
        btn = ttk.Button(box, text=label, command=action)
        btn.pack(side="left", padx=(0, 7))
        self.controls.append(btn)
        return btn

    @staticmethod
    def entry(row, label, value):
        ttk.Label(row, text=label).pack(side="left")
        field = ttk.Entry(row, width=8)
        field.insert(0, str(value))
        field.pack(side="left", padx=(4, 12))
        return field

    @staticmethod
    def combo(row, values, width, change=None):
        view = ttk.Combobox(row, state="readonly", values=values, width=width)
        view.pack(side="left", padx=(0, 7))
        if change:
            view.bind("<<ComboboxSelected>>", change)
        return view

    def set_controls(self):
        running = self.core is not None
        for ctrl in self.controls:
            ctrl.configure(state="disabled" if self.busy else "normal")
        for ctrl in (self.start_btn, self.mixed, self.api, self.tun_btn, self.sub_proxy_box, *self.controls[:3]):
            ctrl.configure(state="disabled" if self.busy or running else "normal")
        for ctrl in (self.stop_btn, self.proxy_btn, self.apply_btn):
            ctrl.configure(state="normal" if running and not self.busy else "disabled")
        if running and self.core.tun:
            self.proxy_btn.configure(state="disabled")
        for ctrl in (self.mode, self.group, self.node):
            ctrl.configure(state="readonly" if running and not self.busy else "disabled")

        installed = (self.home / "dashboard" / "index.html").is_file()
        enabled = bool(running and self.core.dashboard and not self.busy)
        self.install_btn.configure(state="normal" if not self.busy and not running and not installed else "disabled")
        for ctrl in (self.open_btn, self.secret_btn):
            ctrl.configure(state="normal" if enabled else "disabled")
        self.panel_label.set(f"已安装 {DASHBOARD_VERSION}" if installed else "未安装 · 可选")

    def install_panel(self):
        self.task(lambda: install_dashboard(self.home, fetch_dashboard()),
                  lambda _: self.status.set("面板已安装 · 启动内核后可打开"))

    def open_panel(self):
        if self.core and self.core.dashboard:
            webbrowser.open(f"http://127.0.0.1:{self.core.controller}/ui/")

    def copy_secret(self):
        if not self.core:
            return
        token = self.core.secret
        self.root.clipboard_clear()
        self.root.clipboard_append(token)
        self.status.set("已复制密钥，有效至内核停止；剪贴板将在 60 秒后尝试清空")
        def clear():
            try:
                if self.root.clipboard_get() == token:
                    self.root.clipboard_clear()
            except tk.TclError:
                pass
        self.root.after(60_000, clear)

    def task(self, work, done, failed=None):
        if self.busy:
            return
        self.busy = True
        self.set_controls()
        def worker():
            try:
                value = work()
            except HTTPError as exc:
                hint = ("请复制服务商的最终 HTTPS 订阅地址。" if 300 <= exc.code < 400 else "请检查订阅是否有效。")
                self.results.put((failed, f"订阅服务返回 HTTP {exc.code}。{hint}", True))
            except (URLError, TimeoutError):
                self.results.put((failed, "无法连接订阅服务。检查网络；若本机需经系统代理访问，可勾选后再试。", True))
            except (ProfileError, RuntimeError) as exc:
                self.results.put((failed, str(exc), True))
            except Exception as exc:
                self.results.put((failed, f"操作失败（{type(exc).__name__}）。", True))
            else:
                self.results.put((done, value, False))
        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        try:
            callback, value, error = self.results.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy = False
            try:
                if callback:
                    callback(value)
                if error:
                    messagebox.showerror(APP, value)
            finally:
                self.set_controls()
        if not self.busy and self.core and self.core.process.poll() is not None:
            core, self.core = self.core, None
            self.proxy_on = False
            self.proxy_btn.configure(text="开启系统代理")
            self.status.set("内核异常退出，正在检查并清理…")
            def failed(_):
                self.status.set("内核已退出。恢复代理失败，请检查 Windows 的代理设置。")
            def cleanup():
                self.proxy.restore()
                core.stop()
                return core.tun and win_tun.link_present()
            self.task(cleanup, lambda remains: self.status.set(
                "内核已退出，但 TUN 网卡仍出现；请检查 Windows 网络设置。"
                if remains else "内核异常退出，已停止。"), failed)
        self.root.after(100, self.poll)

    def save_profile(self, blob):
        # Validation here only, without running the core or changing system settings.
        prepare(blob, 7890, 9090, "not-saved")
        atomic_write(self.profile, blob.decode("utf-8-sig"))

    def import_file(self):
        name = filedialog.askopenfilename(filetypes=[("Clash YAML", "*.yaml *.yml"), ("所有文件", "*.*")])
        if name:
            def work():
                with open(name, "rb") as file:
                    self.save_profile(file.read(MAX_PROFILE + 1))
            self.task(work, lambda _: self.profile_text.set("已导入本地 YAML"))

    def import_url(self):
        url = simpledialog.askstring("HTTPS 订阅", "粘贴可信的 Clash YAML 订阅链接。链接不会保存：", show="•")
        if url:
            proxy = self.use_sub_proxy.get()
            self.task(lambda: self.save_profile(fetch(url, use_system_proxy=proxy)),
                      lambda _: self.profile_text.set("已导入 HTTPS 订阅"))

    def detect_core(self):
        path, source = choose_core(bundle_dir(), self.saved.get("core"), self.core_override)
        if path:
            self.core_label.set(f"内核：{path.name} · {source}")
        else:
            self.core_label.set(f"内核：{source}。请解压整个 ZIP，不要只移动启动器。")
        return path

    def pick_core(self):
        path = filedialog.askopenfilename(title="选择从官方发行页下载并解压的 Mihomo", filetypes=[("内核程序", "*.exe")])
        if path:
            self.core_override = Path(path)
            self.saved["core"] = path
            self.write_settings()
            self.detect_core()
            self.status.set("已更换内核 · 可启动")

    def write_settings(self):
        atomic_write(self.settings, json.dumps(self.saved, ensure_ascii=False))

    def start(self):
        if not self.profile.is_file():
            return messagebox.showinfo(APP, "请先导入 Clash YAML 配置。")
        executable = self.detect_core()
        if executable is None:
            return messagebox.showinfo(APP, "未找到内核。请整包解压并保留同目录的 mihomo.exe；从源码运行时也可手动选择官方内核。")
        try:
            mixed, api = int(self.mixed.get()), int(self.api.get())
            if not (1024 <= mixed <= 65535 and 1024 <= api <= 65535 and mixed != api):
                raise ValueError
        except ValueError:
            return messagebox.showerror(APP, "请输入两个不同的端口，范围 1024–65535。")
        tun = self.tun.get()
        if tun and not win_tun.is_admin():
            return messagebox.showinfo(APP, "关闭本程序后，右键以管理员身份运行，再勾选 TUN。")
        if tun and not messagebox.askyesno(APP, "TUN 会改动 Windows 的路由和 DNS。请先退出旧代理和 VPN，确认你信任已导入的配置。现在启动？"):
            return
        self.saved.update(mixed=mixed, api=api)
        self.write_settings()
        core = Core(self.home, executable, mixed, api, tun=tun)
        self.status.set("校验配置并启动 TUN…" if tun else "校验配置并启动内核…")
        def work():
            try:
                version = core.start(self.profile.read_bytes())["version"]
                return version, core.call("/configs")["mode"], core.selectors()
            except BaseException:
                core.stop()
                raise
        def done(value):
            version, mode, groups = value
            self.core, self.groups = core, groups
            self.mode.set(MODES_ZH.get(mode, "规则"))
            self.refresh_groups()
            self.status.set(f"运行中 · {version} · " + ("TUN 网卡已创建" if tun else f"代理 127.0.0.1:{mixed}"))
        self.task(work, done, lambda _: self.status.set("启动失败 · 系统代理未开启"))

    def refresh_groups(self):
        current = self.group.get()
        self.group.configure(values=list(self.groups))
        self.group.set(current if current in self.groups else next(iter(self.groups), ""))
        self.sync_nodes()

    def sync_nodes(self):
        value = self.groups.get(self.group.get(), {})
        self.node.configure(values=value.get("all", []))
        self.node.set(value.get("now", ""))

    def change_node(self):
        group, node = self.group.get(), self.node.get()
        if group and node:
            def work():
                self.core.select(group, node)
                return self.core.selectors()
            def done(value):
                self.groups = value
                self.refresh_groups()
            self.task(work, done, lambda _: self.sync_nodes())

    def mode_change(self, _):
        mode = next(k for k, v in MODES_ZH.items() if v == self.mode.get())
        self.task(lambda: self.core.set_mode(mode), lambda _: None,
                  lambda _: self.status.set("运行中 · 模式切换失败，请重试"))

    def toggle_proxy(self):
        enable = not self.proxy_on
        if enable and not messagebox.askyesno(APP, "将切换当前用户的 Windows 系统代理。停止或正常退出时恢复原设置。继续？"):
            return
        def work():
            if enable:
                self.core.call("/version")
                self.proxy.enable(self.core.mixed)
            else:
                self.proxy.restore()
        def done(_):
            self.proxy_on = enable
            self.proxy_btn.configure(text="关闭系统代理" if enable else "开启系统代理")
        self.task(work, done)

    def stop(self, closing=False):
        def work():
            self.proxy.restore()
            if self.core:
                self.core.stop()
                return self.core.tun and win_tun.link_present()
            return False
        def done(remains):
            self.core, self.groups, self.proxy_on = None, {}, False
            self.proxy_btn.configure(text="开启系统代理")
            self.refresh_groups()
            self.status.set("已停止 · 系统代理已恢复")
            if remains:
                messagebox.showwarning(APP, "内核已停止，但系统仍列出 TUN 网卡。若网络异常，请检查 Windows 网络设置。")
            if closing:
                self.root.quit()
        self.task(work, done)

    def close(self):
        if self.busy:
            messagebox.showinfo(APP, "操作正在进行，请完成后再关闭。")
        else:
            self.stop(closing=True)

def main():
    root = tk.Tk()
    if sys.platform != "win32":
        root.withdraw()
        messagebox.showerror(APP, "此桌面应用仅支持 Windows。")
        root.destroy()
        return
    import msvcrt
    # A handle lock is released by Windows even on an abnormal application exit.
    home = Path(os.environ["LOCALAPPDATA"]) / "MihomoWinLite"
    home.mkdir(parents=True, exist_ok=True)
    with (home / "instance.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            root.withdraw()
            messagebox.showinfo(APP, "程序已经打开。")
            root.destroy()
            return
        try:
            App(root, home)
        except (OSError, ValueError):
            root.withdraw()
            messagebox.showerror(APP, "无法初始化或恢复代理。请检查本地数据目录及 Windows 的代理设置。")
        else:
            root.mainloop()
        finally:
            root.destroy()

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--mihomo-interrupt":
        raise SystemExit(win_tun.interrupt_helper(sys.argv[1:]))
    main()
