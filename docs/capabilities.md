# 能力契约

`capabilities.json` 是 v0.1.0-dev 的统一能力矩阵，`schema/capabilities.schema.json` 定义其结构，`tools/capabilities.py` 提供不依赖第三方包的 Python 校验和发布门评估。启动、异常上下文、mailbox 和三核软件模型的接口边界见 [Core 运行契约](core-runtime.md)，存储、文本和拍摄文件链见 [存储、文本与拍摄文件](storage.md)，真实硬件驱动的证据边界见 [Hardware 驱动证据](hardware-evidence.md)。

```bash
python tools/capabilities.py
python tools/capabilities.py --json
python -m unittest tests.test_capabilities
```

## 能力记录

每项能力包含：

| 字段 | 用途 |
|---|---|
| `id` | 全局唯一、稳定的能力标识 |
| `status` | `implemented`、`simulated`、`partial`、`planned` 或 `blocked` |
| `profile` | 关联的固件或模拟器 profile |
| `modules` | `firmware`、`emulator`、`protocol` 三层模块边界 |
| `build_targets` | 关联构建、模拟或候选包 target |
| `tests` | 测试引用及 `present`/`planned` 状态 |
| `evidence` | 文档、源码、测试报告或硬件证据及存在状态 |
| `acceptance` | 该能力的验收标准 |
| `blocks_flash` | 未满足时是否阻止进入可刷写状态 |
| `depends_on` | 其他能力依赖，必须无环 |
| `blockers` | `blocked` 状态的阻塞原因 |

模块和测试引用必须使用仓库相对路径。已声明为 `present` 的引用必须存在；`planned` 引用用于尚未实现的边界，不能作为通过证据。

## 状态

| 状态 | 含义 |
|---|---|
| `implemented` | 实现存在且自动化测试通过，不代表实机验证 |
| `simulated` | 固件与确定性模拟后端联通且测试通过，不代表真实硬件行为 |
| `partial` | 仅部分实现或尚未统一 |
| `planned` | 已纳入契约，实现与测试尚未完成 |
| `blocked` | 缺少硬件证据或外部条件，只允许接口、模拟后端和阻塞行为 |

真实驱动在寄存器、时序、电气或受控实机证据缺失时保持 `blocked`，初始化必须返回 `evidence-missing` 或 `blocked`。不得用模拟结果替代实机证据，也不得臆造寄存器。

## 三层发布门

| 发布门 | 进入条件 | 产物 | 可刷写 |
|---|---|---|---|
| L1 可重复开发验证 | 契约有效、引用完整、单元测试通过、现有 profile 联调通过 | 开发镜像与模拟报告，`hardware_verified=false`、`flash_ready=false` | 否 |
| L2 恢复候选包 | 启动与三核契约完成；SD/FAT32、NAND、A/B、journal、回滚和掉电测试通过；候选包元数据与摘要完整 | 未验证恢复候选包，`hardware_verified=false`、`flash_ready=false` | 否 |
| L3 受控实机验证 | 所有 `blocks_flash=true` 能力完成实现；具备完整硬件验证证据；恢复和回滚已受控验证；获得负责人明确授权 | 完成实机验证的发布结论，`hardware_verified=true`、`flash_ready=true` | 仅在授权流程内 |

L1 和 L2 都不是刷写许可。当前契约只覆盖开发模拟器和静态证据，L2、L3 均为阻塞状态。

## 维护规则

- 新增能力必须先声明唯一 `id`、模块边界、target、测试、证据和验收标准。
- 状态从 `planned` 改为 `implemented` 或 `simulated` 前，必须有 `present` 测试和证据。
- 真实硬件能力即使完成模拟后端，也只有在受控实机证据齐全后才能进入 L3。
- `tools/build.py` 从已启用 firmware target 派生 profile 与产物名；`tools/verify_all.py` 按 target command 运行验证；`tools/audit.py` 审计全部已启用 target；`tools/release.py` 自动列出未验证能力并保留 candidate 包接口。本文件不改变 `EMFW/1` 协议，也不授权实机连接或刷写。
