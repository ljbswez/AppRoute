# AppRoute

[![Windows CI](https://github.com/ljbswez/AppRoute/actions/workflows/windows.yml/badge.svg)](https://github.com/ljbswez/AppRoute/actions/workflows/windows.yml)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
[![Platform: Windows 10/11 x64 & ARM64](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64%20%26%20ARM64-086653.svg)](#开始使用)

适用于 Windows 10/11（x64 与 ARM64 兼容运行）的本地优先、每应用独立端口代理管理器，专为 **Gemini CLI**、**Antigravity CLI**、**Antigravity IDE** 与 **Gemini 网页** 设计。

安装包内置专供 AppRoute 使用的独立 Python 运行时、VC++ 运行库与基准指令集（`GOAMD64=v1`）Mihomo 代理核心，无需本机预装 Python、Go 或额外运行库，下载后双击即可完成安装并自定义安装目录。AppRoute 自动扫描本机已安装的客户端（支持 Chrome 与 Microsoft Edge 浏览器），不会篡改系统全局代理或写入 PATH 包装脚本；Google 账号登录与订阅权益完全由对应客户端处理。

[下载最新版本](https://github.com/ljbswez/AppRoute/releases/latest) · [更新日志](CHANGELOG.md) · [报告问题](https://github.com/ljbswez/AppRoute/issues) · [安全策略](SECURITY.md)

## 核心特性

- **每应用独立回环端口与进程级隔离**：每个应用分配独立 `127.0.0.1` 端口并校验连接进程 Windows SID；无已验证出口时默认返回 `503`（Fail-Closed），避免意外直连。
- **实测出口与 Google 链路核验**：节点不仅按名称推测地区，更通过独立 HTTPS 请求核验真实出口国家与延迟；Antigravity CLI / IDE 与浏览器分流额外核验 Google `userinfo` 接口与匿名地区。
- **高效的日常操作体验**：
  - 概览页提供三步新手引导、实测延迟、本机端口一键复制、同组一键换节点，以及 CLI 最近工作目录快捷启动。
  - 节点页支持多维筛选、延迟排序、单节点测速、批量收藏/标签/删除，以及导入预览内搜索与「仅选新增」。
  - 诊断页内置应用级**一键链路自检**、诊断 `curl` 命令复制与**脱敏诊断摘要**复制，便于快速排错与提交 Issue。
- **本地加密与隐私保护**：节点与订阅通过当前 Windows 用户 DPAPI 加密存储在 `%LOCALAPPDATA%\AppRoute\Data`，外部 provider 引用需显式预览授权，日志与诊断绝不记录凭据或订阅地址。

## 开始使用

1. 从项目的 [GitHub Releases](https://github.com/ljbswez/AppRoute/releases/latest) 直接下载 `AppRoute-Setup-1.2.0-x64.exe` 和 `SHA256.txt`（每次推送至 `main` 或发布 `v*` 标签都会由 GitHub Actions 自动编译打包并发布到 Releases，无需自行编译）。用 PowerShell 运行 `Get-FileHash .\AppRoute-Setup-1.2.0-x64.exe -Algorithm SHA256` 核对校验和后双击打开**图形化安装向导**，可自由选择自定义安装位置（支持非系统盘）、开始菜单/桌面快捷方式与开机托盘自启。
2. 在「概览 → 导入节点」选择订阅链接、本地 YAML、粘贴分享链接，或从已有 Clash Verge / 旧 8765 配置导入。预览阶段可搜索并按需勾选节点（含「全选 / 仅选新增 / 全不选」）；外部 provider 引用需再次确认。
3. 默认出口分组为日本（`JP`）。开启应用卡片右上角的「代理」开关，等待状态变为「已验证 · JP」并显示延迟后，点击卡片启动按钮。如遇当前节点慢或异常，可直接点击「换节点」切换同组其他健康出口。
4. 在「节点与分组」可按延迟/实测状态排序、单节点测速、批量打标签或删除节点，也可创建手动或自动筛选分组。在「出口设置」可按所选分组智能筛选并固定单个节点，或保持推荐的「组内自动切换」。
5. 点击 CLI 卡片的「在 PowerShell 打开」或「选择工作目录…」会启动当前用户的交互式 Windows PowerShell，保留原有 PowerShell 配置与目录权限，并记住最近使用的项目目录以便下次一键打开；退出 CLI 后仍可在同一终端继续输入命令。在普通终端直接输入 `gemini` 或 `agy` 则沿用该终端原有网络设置。
6. Antigravity IDE 需先完全退出，再从面板或受管理的桌面快捷方式启动（已运行进程无法重新注入代理参数）。
7. Gemini 网页从面板所在浏览器打开新标签页，沿用当前浏览器的 Google 登录与网络。如需仅对 Gemini 及相关 Google 域名启用代理，请在「设置」开启浏览器分流，并在当前 Chrome 扩展页开启开发者模式，加载安装目录中的 `_internal/extension`。支持原有直连与简单 Windows 手动代理；若检测到其他代理扩展或自定义 PAC，将保留原配置并给出提示。关闭分流后恢复原网络。
8. 如 Gemini CLI 在 CC Switch 中选择了内网 API 网关，请求仍会去往该网关；需使用 Google 个人订阅时请在客户端切回 Google 官方登录。

## Antigravity CLI 提示 Eligibility Check / EOF

如果错误明确提示 `This service has been disabled in this account for violation of Terms of Service`，请使用对应账号通过 Google Antigravity 官方申诉入口提交错误编号和出现时间。[Antigravity 官方 FAQ](https://antigravity.google/docs/faq)

Antigravity CLI 和 IDE 除检验出口地区外，还会通过同一节点请求 Google 用户信息接口并核对 YouTube 匿名页面返回的地区。当分组指定国家时，两项地区结果匹配才选用该节点（匿名地区仅用于节点筛选，账号与模型资格由 Google 决定）。

排查步骤：
1. 在「概览」确认总开关已开启，且 Antigravity CLI 状态为「已验证 · JP」。
2. 前往「诊断」页点击对应应用的 **自检** 按钮，查看本机端口、实测出口、延迟及 Google `userinfo` 返回状态（未携带凭据时返回 `HTTP 401` 表示链路连通）。
3. 若出现超时、EOF 或地区不一致，可回到概览点击 **换节点** 切换同组其他节点，或在终端执行从诊断页复制的 `curl` 命令进一步验证：

```powershell
& "$env:LOCALAPPDATA\Programs\AppRoute\AppRoute.exe" --launch agy
```

```powershell
curl.exe --noproxy "-" --proxy "http://127.0.0.1:<端口>" --max-time 15 -sS -o NUL -w "%{http_code}" "https://www.googleapis.com/oauth2/v2/userinfo"
```

## 安装、自定义选项、迁移与卸载

- **自定义安装与命令行参数**：双击安装包即可通过图形向导选择任意安装位置（含非系统盘如 `D:\Tools\AppRoute`）、快捷方式与开机自启；也支持批量/静默命令行参数：
  ```powershell
  .\AppRoute-Setup-1.2.0-x64.exe /silent /dir="D:\Tools\AppRoute" /desktop /autostart
  .\AppRoute-Setup-1.2.0-x64.exe /extract="D:\Portable\AppRoute"   # 仅解包便携版
  ```
  完整参数列表可运行 `.\AppRoute-Setup-1.2.0-x64.exe /?` 查看（支持 `/dir=`、`/D=`、`/desktop`、`/nodesktop`、`/nostartmenu`、`/autostart`、`/nolaunch`、`/silent`、`/extract=`、`/uninstall`）。
- **跨环境兼容**：安装包内置完整运行库与 `GOAMD64=v1` 代理核心，嵌入高 DPI (`PerMonitorV2`)、长路径及 Windows 兼容性清单，支持标准用户无管理员权限安装，兼容 Windows 10/11 x64 及 ARM64，兼容 Chrome 与 Microsoft Edge。
- **数据保留与迁移**：节点与订阅使用当前 Windows 用户 DPAPI 加密保存在 `%LOCALAPPDATA%\AppRoute\Data`（也可通过环境变量 `APPROUTE_DATA_DIR` 指定）。原地升级或迁移至新安装目录均自动保留节点库与端口分配。
- 可与旧 8765 工具共存；手动释放旧 `17890` 端口后可在「设置」开启兼容入口（跟随默认组）。
- 在 Windows「已安装的应用」中卸载 AppRoute 会自动定位实际安装目录，清理原生消息主机、开机自启、开始菜单/桌面快捷方式及受管理 IDE 快捷方式，同时保留个人节点库与浏览器配置。如需彻底清除个人数据，请在卸载后手动删除上述 `Data` 目录并在浏览器中移除扩展。

## 从源码构建与测试

在 Windows x64 上准备 Python 3.14、Go（首次编译 Mihomo 核心时需要）和 .NET Framework 4.x 自带的 64 位 C# 编译器（`csc.exe`）。在仓库根目录运行：

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-build.txt
.\.venv\Scripts\python build.py
.\.venv\Scripts\python -m unittest discover -s tests -v
```

首次构建会校验 `vendor/` 内 Mihomo `v1.19.29` 的源码归档并用 Go 编译 `vendor/mihomo.exe`。重新编译核心可运行 `build_core.py`。安装包与校验文件输出在 `release/`，支持 `/silent` 静默安装与 `/extract=新目录` 独立解包。

端到端桌面与 Chrome 扩展验证（使用隔离临时配置，不影响当前运行环境）：

```powershell
.\.venv\Scripts\python -m pip install websockets==17.3
.\.venv\Scripts\python tests/desktop_smoke.py release/AppRoute-Setup-1.2.0-x64.exe
node tests/chrome_handoff.cjs
```

## 许可证与贡献

AppRoute 自有源码遵循 GNU GPL v3（SPDX 标识 `GPL-3.0-only`）。内置 Mihomo、Python 运行时及第三方依赖保留各自原始许可与声明。

[许可证](LICENSE) · [第三方组件](THIRD_PARTY.md) · [参与贡献](CONTRIBUTING.md) · [行为准则](CODE_OF_CONDUCT.md)
