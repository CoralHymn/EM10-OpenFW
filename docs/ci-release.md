# CI 检查与自动发布

## Push 检查

GitHub 与 CNB 在分支 `push` 时运行同一总验证入口：

```bash
python tools/verify_all.py
```

流程覆盖：

- 构建或复用 MN103S 工具链。
- 运行单元测试。
- 按能力矩阵交叉编译并验证全部已启用 firmware profile，并运行 multicore 入口。
- 审计全部已启用 target 的镜像、ELF、manifest、场景报告、摘要、能力状态和工具链。
- 记录当前 HEAD 和受控文件数。

Push 检查不创建 Release。

## 发布触发

GitHub 与 CNB 都在推送 `v*` 标签时触发发布流程。两个平台独立创建 Release，互不同步，均设置为 Pre-release。

## 发布流程

1. 安装构建依赖。
2. 从 GNU 官方源码构建 MN103S 工具链。
3. 运行总验证入口并校验标签版本。
4. 复用总验证报告生成发布包。
5. 创建 Pre-release 并上传附件。

GitHub 与 CNB 使用相同命令：

```bash
python tools/verify_all.py --tag "$RELEASE_TAG"
python tools/release.py --tag "$RELEASE_TAG" --verification build/verification-all.json
```

## 工具链

CI 固定构建：

- GNU Binutils 2.45。
- MN10300 GCC 14.3.0。

源码下载使用 HTTPS，下载后校验 SHA-256。工具链不提交到仓库，GitHub 使用 Actions Cache，CNB 使用 `docker.volumes` 节点缓存。构建入口再次检查 GCC 与 Binutils 版本，并把两者写入全部 firmware profile 的 manifest。

工具链目录带有构建签名。脚本、Binutils 或 GCC 版本变化时，缓存自动失效并重新构建。CNB 节点缓存不保证跨节点命中。

## 发布附件

能力矩阵中全部已启用 target 的镜像、清单和报告，包括：

- `firmware.efw`、`firmware.elf`、`firmware.map`、`manifest.json`。
- `firmware-camera.efw`、`firmware-camera.elf`、`firmware-camera.map`、`manifest-camera.json`。
- `firmware-interrupt.efw`、`firmware-interrupt.elf`、`firmware-interrupt.map`、`manifest-interrupt.json`。
- `firmware-boot.efw`、`firmware-storage.efw`、`firmware-hardware.efw` 及对应 ELF、map、manifest。
- `boot/simulation.json`、`multicore/simulation.json`、`storage/simulation.json`、`hardware/simulation.json`。

验证与发布元数据：

- `verification.json`。
- `verification-all.json`。
- `camera/simulation.json`。
- `interrupt/simulation.json`。
- `audit.json`。
- `release-manifest.json`。
- `RELEASE_NOTES.md`。
- `SHA256SUMS`。
- 源码 ZIP。
- `LICENSE`。
- `NOTICE`。

## 权限

GitHub 工作流需要 `contents: write`，用于创建 Release 和上传附件。CNB 使用内置 `git:release` 和 `cnbcool/attachments`，需要当前账号具有目标仓库的标签与发布权限。

## 本地复现

```bash
python tools/verify_all.py --tag v0.1.0-dev
python tools/release.py --tag v0.1.0-dev --verification build/verification-all.json
```

`release.py` 在工作区干净时才会生成发布包。标签去掉前缀 `v` 后必须与能力矩阵版本一致。
