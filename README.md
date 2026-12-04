# AppRoute

适用于 Windows 10/11 x64 的个人应用代理。安装包内置 Python 运行时、代理核心和 CLI 启动器。使用者各自安装、导入订阅并登录自己的 Google 账号。应用需要由使用者自行安装。Google 账号登录与订阅权益由对应客户端处理。

[下载最新版本](https://github.com/ljbswez/AppRoute/releases/latest) · [报告问题](https://github.com/ljbswez/AppRoute/issues)

## 开始使用

1. 从项目的 GitHub Releases 下载 `AppRoute-Setup-1.0.2-x64.exe` 和 `SHA256.txt`。用 PowerShell 运行 `Get-FileHash .\AppRoute-Setup-1.0.2-x64.exe -Algorithm SHA256`，核对后双击安装包。从开始菜单或托盘打开 AppRoute。
2. 在「概览 → 导入节点」选择订阅链接、本地 YAML 或分享链接。核对预览，勾选要保留的节点。外部 provider 需要再次确认。已有 Clash Verge 配置及旧 8765 的节点和分组也有独立入口。
3. 默认组为日本。开启一个应用后，等待状态变为「已验证 · JP」，点击「打开」。最近连接可在「诊断」看到。节点名称中的国家标记仅供筛选，实际放行取决于通过节点发出的 HTTPS 国家检测。
4. 在「节点与分组」可以创建手选组，或通过国家、标签、来源、协议、收藏条件自动筛选。在「出口设置」可覆盖单个应用的分组或指定一个节点。组内没有通过验证的出口时，应用入口返回不可用。网络接口地址变化后重新检测，后台也会定期复查。
5. 点击 CLI 卡片的「在 PowerShell 打开」会启动当前用户的交互式 Windows PowerShell，加载正常的 PowerShell 配置并运行 `gemini` 或 `agy`。点击「选择工作目录…」可以从项目目录启动。CLI 和它启动的本机工具使用当前用户的权限与该目录，退出 CLI 后仍可在同一窗口输入命令。已在面板设置中指定客户端路径时优先使用该路径。也可以直接在现有 PowerShell 中进入项目目录并输入 CLI 命令。
6. Antigravity IDE 需先完全退出，再从面板或受管理的桌面快捷方式打开。已启动的进程无法重新注入参数。从其他启动器、系统任务栏固定图标或不读取代理配置的插件启动的流量需要单独验证。
7. Gemini 网页从面板所在浏览器打开新标签页，沿用这个浏览器配置的 Google 登录与网络。要让该配置中的 Gemini 和相关 Google 域名使用网页卡片选定的代理，请在「设置」开启浏览器分流，在当前 Chrome 的扩展页启用开发者模式并加载安装目录中的 `_internal/extension`。面板确认扩展就绪后才开放代理链接。支持原有直连和简单的 Windows 手动代理；遇到其他代理扩展、自动发现或自定义 PAC 时，保留原配置并显示提示。关闭分流后恢复浏览器原网络。
8. 如 Gemini CLI 在 CC Switch 中选择了内网 API 网关，请求仍会去那个网关，Google 侧出口由网关决定。需要 Google 个人订阅时，请先在客户端切回 Google 官方登录。AppRoute 不修改提供商、凭据或套餐。使用代理仍取决于节点可达、客户端支持和 Google 服务可用性。

## Antigravity CLI 提示 Eligibility Check / EOF

如果错误明确写着 `This service has been disabled in this account for violation of Terms of Service`，请用收到提示的账号通过 Antigravity 的申诉入口提交错误编号和出现时间。账号停用由 Google 处理。[Antigravity 官方 FAQ](https://antigravity.google/docs/faq)

Antigravity CLI 和 IDE 除检验出口地区外，还会通过同一节点请求 Google 用户信息接口并查看 YouTube 匿名页面返回的地区。当组指定国家时，两项地区结果都匹配才选用该节点。匿名地区是筛选依据，账号和模型的使用资格仍由 Google 决定。

先在概览确认总开关已恢复，Antigravity CLI 卡片显示「已验证 · JP」。点击该卡片的「打开」，或在 PowerShell 直接运行托管启动器。旧 Windows Terminal 进程中的新标签页也可能继承旧 PATH。

```powershell
# 查看输入 agy 时会启动哪个程序
Get-Command agy -All | Select-Object CommandType, Source

# 使用 AppRoute 的启动器，保留当前工作目录
& "$env:LOCALAPPDATA\Programs\AppRoute\bin\agy.exe"
```

若首项仍是原版 `agy.exe`，请退出所有 Windows Terminal 窗口后从开始菜单重新打开。若托管启动器也报告 EOF，在「诊断」找到 Antigravity CLI 的入口端口，用下列命令检查报错中的地址。将 `<端口>` 替换为实际值。

```powershell
curl.exe --noproxy "-" --proxy "http://127.0.0.1:<端口>" --max-time 15 -sS -o NUL -w "%{http_code}" "https://www.googleapis.com/oauth2/v2/userinfo"
```

此请求没有携带登录凭据。收到 401 表示通过该入口连到了 Google。若出现 EOF 或超时，可在应用的「出口设置」中换用同组其他已验证节点重试。地区检测、Google 用户信息接口和登录后的模型调用是三个独立的检查。

## 安装、迁移与卸载

节点和订阅通过当前 Windows 用户的 DPAPI 加密保存在 %LOCALAPPDATA%\AppRoute\Data。各应用拥有自己的回环端口。升级复用节点库和端口，端口被占用时重新分配，可在诊断查看。界面仅监听本机，托盘打开界面时传入会话令牌。诊断记录不保存订阅地址或节点密码。Core 使用当前用户数据目录内的临时运行配置，启动后移除。

可以与 8765 共存。导入旧配置不会关闭旧服务。只有手动释放旧 17890 端口后才可在设置中启用兼容入口，它使用当前默认组。普通使用无需迁移固定端口。

在 Windows「已安装的应用」中卸载 AppRoute。卸载清理本产品登记的 CLI 路径、原生消息主机、登录启动和受管理快捷方式，并保留节点库与专用 Chrome 配置。要清除个人数据，请在卸载后自行删除上述 Data 目录，并在 Chrome 扩展页移除扩展。

## 从源码构建

在 Windows x64 上准备 Python 3.14、Go 和 .NET Framework 4.x 自带的 64 位 C# 编译器。1.0.2 使用 Python 3.14.3 与 Go 1.26.10 构建。在仓库根目录运行以下 PowerShell 命令。

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-build.txt
.\.venv\Scripts\python build.py
.\.venv\Scripts\python -m unittest discover -s tests -v
```

首次构建会校验仓库内 Mihomo v1.19.29 的源码归档，然后用 Go 编译 Windows x64 核心。构建机需要能下载 Python 包和 Go 模块。再次运行 `build_core.py` 可强制重新编译核心。安装包和校验文件输出在 `release/`。安装包支持 `/silent` 静默安装和 `/extract=新目录` 单独解包。1.0.2 未作 Authenticode 签名。

在已安装 Chrome 的测试机上，可关闭当前用户正在运行的 AppRoute，在独立配置中检查安装包的面板、导入和启动器。

```powershell
.\.venv\Scripts\python -m pip install websockets==17.3
.\.venv\Scripts\python tests/desktop_smoke.py release/AppRoute-Setup-1.0.2-x64.exe
node tests/chrome_handoff.cjs
```

## 许可证与贡献

AppRoute 自有代码按 GNU GPL v3（SPDX 标识 `GPL-3.0-only`）发布。Mihomo、Python 运行时和随附依赖保留各自的许可与声明。[许可证](LICENSE) · [第三方组件](THIRD_PARTY.md) · [参与贡献](CONTRIBUTING.md)
