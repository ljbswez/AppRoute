# 更新日志 (Changelog)

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 规范，版本号遵循 [语义化版本 (SemVer)](https://semver.org/lang/zh-CN/)。

## [1.2.0] - 2026-12-30

### 新增 (Added)
- **图形化自定义安装向导**：安装程序升级为原生 Windows 图形向导，支持自定义任意本机安装位置（含非系统盘如 `D:\Tools\AppRoute`）、实时磁盘空间提示、开始菜单快捷方式开关、桌面快捷方式开关、开机自动在托盘启动开关以及实时安装进度条。
- **跨盘升级与目录迁移**：升级安装时自动识别现有安装位置并支持原地升级或无缝迁移至新目录，卸载程序同步自动定位并完整清理自定义目录与快捷方式。
- **完整静默/命令行安装参数**：新增 `/dir=<目录>`（或 `/D=<目录>`）、`/desktop`、`/nodesktop`、`/nostartmenu`、`/autostart`、`/noautostart`、`/nolaunch`、`/?` 参数，并继续兼容 `/silent`、`/extract=<目录>` 与 `/uninstall`。
- **跨环境 Windows 兼容性加固**：
  - 为 `AppRoute.exe`、`AppRouteBridge.exe`、`Uninstall.exe` 与安装包嵌入 Win32 应用清单 (`assets/app.manifest`)，声明 `asInvoker`（免管理员权限）、`PerMonitorV2` 高 DPI 清晰渲染、`longPathAware` 长路径支持及 Windows 7–11 `supportedOS` 兼容标识。
  - 浏览器检测与原生消息主机注册在 Google Chrome 基础上增加 **Microsoft Edge** 自动回退支持；PowerShell 启动增加多路径与 `pwsh` 回退；数据目录支持 `APPROUTE_DATA_DIR` 环境变量并安全回退 `LOCALAPPDATA`。
  - 启动时自动同步 Windows 开机自启注册表状态与面板设置开关。
- **自动构建与发版流水线**：每次推送至 `main` 或发布 `v*` 标签由 GitHub Actions 自动编译、测试并发布 `AppRoute-Setup-<版本>-x64.exe` 与 `SHA256.txt` 到 GitHub Releases，用户可直接下载安装。

## [1.1.0] - 2026-12-30

### 新增 (Added)
- **新手引导与概览增强**：零节点状态展示三步快速上手指引；概览卡片新增实测延迟显示、本机回环地址一键复制、以及自定义分组/固定节点状态标识。
- **一键同组换节点**：当应用处于组内自动切换模式且同组存在其他候选节点时，可在概览卡片直接切换至同组下一个通过验证的健康节点。
- **CLI 最近工作目录**：自动记忆 Gemini CLI / Antigravity CLI 最近使用的工作目录（最多 5 个），支持在卡片上点击目录快捷启动，并作为目录选择器的默认初始路径。
- **节点精细化管理**：节点表新增按延迟/已实测/名称/协议排序、「仅已实测」筛选、「重置筛选」、单节点即时测速、批量删除节点，以及弹窗式标签编辑。
- **导入预览筛选**：导入预览新增搜索框与「全选 / 仅选新增 / 全不选」快捷操作，明确区分新增节点、已存在节点与同批重复数。
- **交互式链路自检与脱敏报告**：诊断页新增应用级一键链路自检（核验本机入口、实测出口国家/延迟、Google `userinfo` 401 连通性与匿名地区），支持一键复制 `curl` 命令与脱敏诊断摘要（便于提交 GitHub Issue）。
- **外观主题与托盘增强**：设置页新增「跟随系统 / 浅色 / 深色」主题切换、客户端手动重新扫描与版本/开源链接信息；系统托盘新增全局代理启停切换与节点重检菜单。
- **统一版本源与开源规范**：新增 `version.py` 统一管理版本号，补充 `CHANGELOG.md`、`SECURITY.md`、`CODE_OF_CONDUCT.md`、`pyproject.toml` 与 GitHub Issue / PR 模板。

### 修复 (Fixed)
- 修复删除来源、刷新订阅或删除单个节点后，应用固定节点 (`pin`) 或手动分组残留无效节点引用导致路由不可用的问题。
- 修复 `Panel.do_POST` 过滤规则屏蔽以数字开头的提示信息（例如 `17890 已被占用`）的问题。
- 修复设置弹窗在更改客户端路径重新渲染后，「启用旧 17890 端口」开关事件监听丢失的问题。
- 修复节点删除后前端勾选集合 (`chosen`) 残留失效 ID 以及后端 `mark` 遇到失效 ID 报错的问题。
- 扩充并去重 `catalog.py` 国家/城市名称推测词典，提升常见地区自动识别准确度。

## [1.0.3] - 2026-12-04

### 变更 (Changed)
- 仅扫描并调用本机已安装的 Gemini CLI、Antigravity CLI 与 IDE，不再安装 PATH 包装脚本。
- 自动清理旧版本曾登记的 CLI PATH 条目及旧代理路径配置。

## [1.0.2] - 2026-12-04

### 新增 (Added)
- 在交互式 Windows PowerShell 中启动 Gemini CLI 与 Antigravity CLI，完整保留用户 Profile、工作目录与退出后的终端会话。
- 支持为 CLI 会话选择工作目录。

## [1.0.1] - 2026-12-04

### 新增 (Added)
- 为 Antigravity CLI / IDE 及浏览器分流增加 Google 用户信息接口与匿名地区核验。
- Gemini 网页改用当前浏览器配置的新标签页打开，并通过浏览器扩展 PAC 分流保留原有登录状态。

## [1.0.0] - 2026-12-03

### 新增 (Added)
- 首个 Windows x64 正式版本：每应用独立回环端口、DPAPI 加密本地存储、Mihomo 核心集成、订阅/YAML/链接导入预览、自动与手动分组及 Windows 原生安装卸载程序。
