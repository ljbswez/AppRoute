## 变更概述

<!-- 简要说明本次 PR 解决的问题或新增的产品功能 -->

## 变更类型

- [ ] Bug 修复
- [ ] 新功能 / 产品体验优化
- [ ] 文档 / 开源规范完善
- [ ] 构建 / CI / 测试改进

## 验证清单

- [ ] 已在 Windows 环境运行 `python -m unittest discover -s tests -v` 并全部通过
- [ ] 涉及前端或打包改动时已验证 `build.py` 与 `tests/desktop_smoke.py`
- [ ] 涉及浏览器扩展改动时已验证 `node tests/chrome_handoff.cjs`（Chrome 版本：____）
- [ ] 已确认未引入任何订阅链接、节点凭据或个人隐私数据
- [ ] 遵循仓库 `GPL-3.0-only` 许可证与安全边界（CSP / DPAPI / Fail-Closed）
