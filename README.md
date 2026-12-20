# EM10-OpenFW

面向 Olympus OM-D E-M10 Mark I（E113）的开放固件工程。

当前阶段为 `0.0.1-dev`，目标是构建可复现的 MN103S 固件模拟器，并运行通过 `EMFW/1` 协议加载的最小固件。该版本只在开发环境验证，不用于实机刷写。

## 目录

| 目录 | 内容 |
|---|---|
| `emulator/` | MN103S 模拟器、内存模型、设备模型和命令行入口 |
| `firmware/` | 最小固件源码、启动汇编、链接脚本和构建配置 |
| `protocol/` | `EMFW/1` 镜像协议读写实现 |
| `tools/` | 构建、测试、审计和发布工具 |
| `tests/` | 协议、模拟器和固件联调测试 |
| `docs/` | 架构、协议、构建、验证和路线文档 |

## 快速开始

环境要求：

- Python 3.10 或更高版本
- Windows 加 WSL2 Ubuntu，或原生 Linux
- MN103S 交叉工具链，默认路径为 `/mnt/d/EM10-firmware/em10-fw/xbin/bin`

常用命令：

```bash
python tools/build.py
python tools/test.py
python tools/verify.py
python emulator/em10emu.py build/firmware.efw
```

## 边界

- 原厂 BIN、解码分区、设备转储、原厂字体和资源不得进入仓库
- 模拟器通过不等于实机验证
- 0.0.1-dev 不包含拍摄、网络、USB、NAND 更新和恢复保证

## 许可

原创代码与文档采用 Apache-2.0，详见 `LICENSE`。
