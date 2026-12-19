# Mihomo Win Lite

Windows 上的简洁中文 Mihomo（Clash Meta）客户端，带 TUN、系统代理和 MetaCubeXD 本地面板。

## 打开便携版

**当前便携测试包未做 Windows 代码签名。** 如果智能应用控制拦截，请保留防护，不要强行运行。发布者参见 [Windows 可信签名流程](docs/windows-signing.md)。

1. 在 [Windows build](https://github.com/0730aa/mihomo-win-lite/actions/workflows/windows.yml) 下载 `MihomoWinLite-v0.1.2-win-x64.zip`，把整个 ZIP 解压到同一个目录。
2. 打开 `MihomoWinLite.exe`。包内已带 **Mihomo v1.19.35** 和 **MetaCubeXD v1.280.2**，不用安装 Python，也不用另外下载内核和面板。启动器会自动选择同目录的 `mihomo.exe`，无需手选。不要单独移出 EXE。
3. 提供自己的 Clash/Mihomo YAML 或 HTTPS 订阅。包内的「直连测试.yaml」不含代理节点，只用于检查启动与面板。
4. 启动后点「打开本机面板」。如需设置后端，填窗口显示的 API 端口（默认 `http://127.0.0.1:9090`），再使用「复制当前 API 密钥」填入面板。密钥每次启动重新产生，不会拼进网址。

## BAT 启动内核和本地面板

便携包中的 `start-core.bat` 可直接启动原版 `mihomo.exe`，不调用窗口版启动器。

1. 将可信的 Clash/Mihomo YAML 存为 `config.yaml`，放在 BAT 同一目录。BAT 不导入订阅链接，也不会覆盖你的配置。
2. 要用 TUN，在自己的配置中启用 TUN，并以管理员身份运行 BAT。包里的 `config.tun.example.yaml` 只用于参考或直连测试，没有代理节点。请先退出其它代理或 VPN。
3. 内核的本地控制接口就绪后，BAT 打开 `http://127.0.0.1:9090/ui/`；面板密钥在 BAT 窗口中，每次启动重新生成。保持窗口打开，按 Ctrl+C 停止内核。不要公开截图里的密钥。

这个入口不修改 Windows 安全设置。如果 Windows 拦截 `mihomo.exe` 本身，BAT 仍不能运行它。从 BAT 进入时，端口、DNS 和 TUN 等网络设置由你自己的 YAML 决定。

## 启动 TUN

1. 退出其他 VPN 和代理软件，以管理员身份运行 `MihomoWinLite.exe`。
2. 导入可信配置，勾选「TUN（管理员）」再启动。程序确认 Windows 注册 TUN 网卡后才显示已启动。TUN 与系统代理分开，不叠加启用。
3. 使用「停止」或正常关闭窗口来退出。第一次请确认启动后的应用流量与 DNS 正常、停止后网络也能恢复。Windows CI 的 TUN 检查不改默认路由；实际接管仍取决于你的网卡和网络环境。

TUN 使用 Mihomo mixed 栈、自动路由和接口检测。YAML 未指定 DNS 时，默认用 Cloudflare 和 Google 的 DoH。可在配置中指定 `dns.nameserver`。[Mihomo TUN 文档](https://wiki.metacubex.one/en/config/inbound/tun/)

## 配置与排错

- 支持完整 YAML（包含常见锚点）和返回 YAML 的 HTTPS 订阅，使用 Clash.Meta 客户端标识请求 YAML，不存储输入的订阅 URL，不跟随跳转。默认直连下载，可在窗口内显式选择使用系统代理。订阅内的规则集和提供器可能按各自配置联网获取。
- 默认代理端口 7890、API 端口 9090，都仅在本机监听。系统代理只修改当前用户的 Windows Internet Settings；不修改 WinHTTP。
- 配置、代理恢复记录和日志在 `%LOCALAPPDATA%\MihomoWinLite`。校验错误看 `core.log`，运行问题看 `core-runtime.log`。这些文件可能含敏感内容，不要发到公开 Issues。
- 独立数据目录不等于不留数据。软件是免安装的；配置和内置面板按用户保存在上述目录。

## 从源码运行

源码包不含上游二进制。Windows 上用 Python 3.12（含 Tkinter）：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

从 [Mihomo 官方发行页](https://github.com/MetaCubeX/mihomo/releases/tag/v1.19.35) 下载的内核可通过「选择内核」指定；面板可从客户端选装。

## 测试与打包

`python -m unittest discover -s tests -v` 运行单测。Windows CI 打包一个 ZIP，随后验证包装内的核心、面板和 TUN 网卡。主程序未签名。上游版本及校验值固定，发行包的 `third-party` 提供来源、许可证及 Mihomo 的对应标签源码。
