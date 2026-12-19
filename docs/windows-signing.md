# Windows 可信代码签名

当前公开的便携测试包是**未签名版**。启用了 Windows 智能应用控制的用户，不应为它关闭防护。这里提供的是签名步骤，并不代表本项目已经持有可信发布者证书，也不代表已有签名版。

## 发布者准备

- 在签名电脑安装微软 Windows SDK 中的 SignTool。
- 使用受 Microsoft 信任的代码签名证书和其原生私钥提供器（例如硬件令牌或厂商提供的 Windows 证书存储集成）。证书应可在该账户的 `Cert:\CurrentUser\My` 中按指纹选中。不使用自签名证书，不在仓库或聊天里上传 PFX、PIN 或私钥。
- 从对应 GitHub Actions 构建取得便携 ZIP，并独立核对本次构建的 SHA-256；签名工具不会自动取信于任意下载。
- Azure Artifact Signing 公共信任可作为单独集成，当前个人身份只支持美国和加拿大。这里的本地证书流程不要求 Azure。

## 签名与验收

在 Windows PowerShell 中运行，替换证书指纹、ZIP 的构建摘要和 SDK 路径：

```powershell
.\scripts\sign_portable.ps1 `
  -InputZip .\MihomoWinLite-v0.1.0-win-x64.zip `
  -InputSha256 '<对应 Actions 构建的 SHA-256>' `
  -OutputZip .\MihomoWinLite-v0.1.0-win-x64-signed.zip `
  -CertificateThumbprint '<证书指纹>' `
  -SignTool '<Windows SDK 的 signtool.exe 路径>'
```

本次分发中的上游 Mihomo 内核也没有 Authenticode 签名。若仍采用该内核，签名发布者须明确承担签署上游二进制的责任，再使用 `-SignBundledCore`；包内会标识这是分发者签名，不是上游签名，并保留原始 SHA-256 和上游许可证。否则请选有可信上游签名的同等内核。脚本不会覆盖无效或非预期的既有签名，也不会把未验签的包输出为签名版。

脚本用 SignTool 验证信任策略和可信时间戳，双 EXE 都通过才生成独立 ZIP。随后还应在干净的 Windows 11 环境、保持智能应用控制开启，实际验证启动器、内核、TUN 和退出恢复。验签通过不等于已经在智能应用控制下运行成功。本流程不自动上传或发布。

官方文档：[SignTool](https://learn.microsoft.com/en-us/windows/win32/seccrypto/signtool) · [Smart App Control 签名要求](https://learn.microsoft.com/en-us/windows/apps/develop/smart-app-control/code-signing-for-smart-app-control) · [Azure Artifact Signing 的身份验证范围](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart)
