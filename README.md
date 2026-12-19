# Mihomo Win Lite

Windows 上的简洁中文 Mihomo（Clash Meta）客户端。首版是独立编写的桌面前端，不是「神秘」或 sing-box 的修改版，也不是 Mihomo 官方发行版。

## 首次使用

1. 从 [Mihomo 官方 Releases](https://github.com/MetaCubeX/mihomo/releases) 下载与你的 Windows 架构匹配的内核，解压后选择对应的 exe。也可以将其命名为 `mihomo.exe`，放到本程序同一目录。
2. 从源码运行需要 Windows 10/11、Python 3.12（含 Tkinter）。在目录里执行：

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe app.py
   ```

   安装依赖后，也可以双击 `start.bat`。如果已通过 Windows CI 下载程序，则不需要本机 Python。
3. 导入完整、可信的 **Clash/Mihomo YAML** 或直接返回该 YAML 的 HTTPS 订阅，选择内核，点「启动」。需要用到 Windows 代理时再点「开启系统代理」。

## TUN 模式

1. 先关掉旧的「神秘」或其它 VPN/代理客户端，再右键以管理员身份运行本程序。源码运行时，用管理员终端执行上面的 Python 命令。
2. 导入可信 Clash YAML 后勾选 **TUN（管理员）**，点「启动」。程序会等 Windows 注册本程序的 TUN 网卡再显示已启动。使用 Mihomo 的 mixed 栈、自动路由和出站接口检测；开启 TUN 时不再叠加 Windows 系统代理。若原配置未指定 DNS，上游默认用 Cloudflare 和 Google 的 DoH，可在自己的 YAML 指定 `dns.nameserver`。
3. 用「停止」或正常关窗口退出。程序优先通知内核正常退出，若内核无响应则结束进程。首次请验证「启动后能联网、停止后也能联网」；当前尚未做 Windows 真机上的路由、DNS 或应用流量验收。遇到问题先看本地 `core-runtime.log`，不要把含订阅信息的日志贴到公开仓库。

[Mihomo TUN 配置说明](https://wiki.metacubex.one/en/config/inbound/tun/)

## 开源面板（可选）

停止内核后，点「安装官方面板」。程序从 [MetaCubeXD 官方发行](https://github.com/MetaCubeX/metacubexd/releases/tag/v1.280.2) 下载固定版本并核验 SHA-256。安装后，面板静态文件由 Mihomo 在本机 `/ui/` 提供，不依赖外部托管页面。启动内核，再点「打开本机面板」。面板如要求填写后端与密钥，使用窗口中的 API 端口（默认 `http://127.0.0.1:9090`）并点「复制当前 API 密钥」。每次重新启动内核后，需在面板更新密钥；密钥不会拼在浏览器地址里。

[MetaCubeXD（MIT）](https://github.com/MetaCubeX/metacubexd) 由其上游维护，面板文件由使用者在本机下载，不随本仓库或客户端发行。窗口保留独立的基本控制，不安装面板也能运行。

## 当前范围

- 单配置导入。HTTPS 导入不保存 URL、不跟随跳转；不支持 sing-box JSON、节点链接列表或自动更新订阅。支持常见的 YAML 锚点与合并，拒绝递归或异常大的引用。
- 启动前用 `mihomo -t` 检查配置，检测端口冲突；默认代理端口 7890，控制端口 9090。两者只监听本机，控制 API 密钥每次随机生成。
- 规则／全局／直连模式切换，支持手动选择策略组中的节点。首版没有托盘、开机启动、自动安装内核或批量测速。
- 系统代理默认关闭，仅管理当前用户的 Windows Internet Settings，不修改 WinHTTP。正常停止、退出、内核意外退出时恢复之前接管的设置；应用被强制结束时，下次启动尝试恢复。组策略、VPN、PAC/WPAD 或其它代理管理器可能影响结果，不要同时使用；必要时在 Windows 设置里手工恢复。
- 配置、内核检查日志和代理恢复记录保存在 `%LOCALAPPDATA%\MihomoWinLite`，其中可能包含敏感信息。本程序不上传这些文件；请勿将它们发到公开 Issues。使用可信配置与官方内核，首版不把导入配置当作沙箱。

## 测试与打包

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

GitHub Actions 在 Windows x64 上运行测试并上传未签名的 `MihomoWinLite.exe` 构建产物。内核不随程序分发。Mihomo 是独立项目，遵循其 [GPL-3.0 许可证](https://github.com/MetaCubeX/mihomo/blob/Meta/LICENSE)。

Mihomo 接口参考：[配置与本地控制器](https://wiki.metacubex.one/en/config/general/)、[REST API](https://wiki.metacubex.one/en/api/)。
