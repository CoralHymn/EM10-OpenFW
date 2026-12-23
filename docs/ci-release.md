# CI 检查与自动发布

## Push 检查

GitHub 与 CNB 在分支 `push` 时运行检查流程：

- 构建或复用 MN103S 工具链
- 运行单元测试
- 交叉编译并验证固件
- 构建并验证相机场景
- 构建并验证 Timer1 中断
- 审计仓库与构建产物

Push 检查不创建 Release。

## 发布触发

GitHub 与 CNB 都在推送 `v*` 标签时触发发布流程。

两个平台独立创建 Release，互不同步，均设置为 Pre-release。

## 发布流程

1. 安装构建依赖
2. 从 GNU 官方源码构建 MN103S 工具链
3. 运行单元测试
4. 交叉编译并验证固件
5. 审计标签版本、ISA 和仓库内容
6. 生成本地发布包
7. 创建 Pre-release 并上传附件

## 工具链

CI 固定构建：

- GNU Binutils 2.45
- MN10300 GCC 14.3.0

源码下载使用 HTTPS，下载后校验 SHA-256。工具链不提交到仓库，GitHub 使用 Actions Cache，CNB 使用 `docker.volumes` 节点缓存。缓存命中时直接复用工具链，缓存缺失时自动重新构建。

工具链目录带有构建签名。脚本、Binutils 或 GCC 版本变化时，缓存自动失效并重新构建。

CNB 节点缓存不保证跨节点命中。如果需要所有节点共享同一份工具链，可以后续改为 `docker:cache` 缓存镜像。

## 发布附件

- `firmware.efw`
- `firmware.elf`
- `firmware.map`
- `manifest.json`
- `verification.json`
- `audit.json`
- `release-manifest.json`
- `RELEASE_NOTES.md`
- `SHA256SUMS`
- 源码 ZIP
- `LICENSE`
- `NOTICE`

## 权限

GitHub 工作流需要 `contents: write`，用于创建 Release 和上传附件。

CNB 使用内置 `git:release` 和 `cnbcool/attachments`，需要当前账号具有目标仓库的标签与发布权限。

## 本地复现

```bash
python tools/test.py
python tools/verify.py
python tools/camera_demo.py
python tools/interrupt_demo.py
python tools/audit.py --tag v0.0.1-dev
python tools/release.py --tag v0.0.1-dev
```

标签必须去掉前缀 `v` 后与 `build/manifest.json` 的版本一致。
