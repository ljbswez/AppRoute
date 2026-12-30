# 参与贡献

感谢你对 AppRoute 的兴趣！请先阅读 [行为准则](CODE_OF_CONDUCT.md) 与 [安全策略](SECURITY.md)。

## 反馈问题与提出建议

请使用仓库的 GitHub Issue 模板提交 Bug 报告或功能建议。提交问题时：

- 可在 AppRoute「诊断」页面点击 **复制脱敏诊断摘要** 附入 Issue。
- 请提供 Windows 版本、AppRoute 版本、客户端名称、代理协议及最小复现步骤。
- 示例配置请使用 `example.org` 或 `127.0.0.1`，**务必移除账号、订阅链接、节点凭据和浏览器个人资料**。

## 开发与提交流程

1. Fork 本仓库并从 `main` 创建功能分支。
2. 遵循仓库现有代码风格与架构边界：
   - 保持零额外运行时依赖，版本号统一在 `version.py`（并同步 `Setup.cs` 与 `extension/manifest.json`）。
   - Web 控制面板严格遵守 CSP，禁止内联脚本与内联样式。
   - 用户可见的异常提示不得泄露订阅 URL、本机路径或节点凭据。
3. 提交 Pull Request 前，请按 [README.md](README.md) 中的步骤构建并在 Windows 上运行完整单元测试：
   ```powershell
   .\.venv\Scripts\python -m unittest discover -s tests -v
   ```
4. 涉及前端界面、安装包或 Chrome 扩展分流行为的改动，请同步运行 `tests/desktop_smoke.py` 和 `tests/chrome_handoff.cjs`，并在 PR 描述中注明使用的 Chrome 版本与验证结果。

## 发布与自动打包

- 仓库不在 Git 历史中提交体积较大的 `.exe` 安装包，所有可执行安装文件通过 GitHub Actions 自动构建并发布到 **GitHub Releases**。
- 每次推送到 `main` 分支或推送 `v*` 版本标签时，`.github/workflows/windows.yml` 会自动校验版本号一致性、编译 Mihomo 核心、构建 `AppRoute-Setup-<VERSION>-x64.exe` 与 `SHA256.txt`、运行全部单元测试，并自动发布/更新对应版本的 GitHub Release，方便用户直接下载使用。

## 许可证

向本仓库提交的所有代码贡献均遵循项目使用的 `GPL-3.0-only` 许可证。
