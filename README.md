# EM10-OpenFW

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![Version](https://img.shields.io/badge/version-0.1.0--dev-orange.svg)](docs/roadmap.md)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](#快速开始)

面向 Olympus OM-D E-M10 Mark I（机身代码 E113）的开放固件研究与开发工程。

> **重要提示**：当前版本仅用于开发模拟器，不用于实机刷写。模拟器通过不代表设备可以安全启动或运行，实机刷写可能导致设备损坏。

## 目录

- [项目状态](#项目状态)
- [功能特性](#功能特性)
- [项目结构](#项目结构)
- [快速开始](#快速开始)
- [文档](#文档)
- [参与贡献](#参与贡献)
- [许可](#许可)
- [免责声明](#免责声明)

## 项目状态

已发布 `0.0.1-dev`。当前 HEAD 为 `0.1.0-dev`，包含 MN103S 开发模拟器、`EMFW/1` 镜像协议，以及 selftest、camera、interrupt、boot、storage 和 hardware 固件 profile，另有 multicore 确定性验证入口。相机 profile 可运行预览、对焦、拍摄和回放场景，中断 profile 可验证 Timer1 IRQ 58 与 `rti` 返回。

后续开发计划见[路线图](docs/roadmap.md)。在恢复路径、NAND 更新和存储规范完成验证之前，本项目不提供实机刷写支持。

## 功能特性

- **MN103S 模拟器**：支持基础整数指令、稀疏内存、UART、Timer1 中断、IVAR/GxICR、`rti` 和 CPUM 停机。
- **相机运行模拟**：提供 DCON/FE 开发子集、按键队列、合成传感器/ISP、对焦、拍摄、回放和 PNG 帧导出。
- **存储与拍摄文件**：提供块设备故障模型、合成 SD/FAT32、项目最小字体和带 SHA-256 的拍摄落盘读回。
- **EMFW/1 协议**：提供镜像封装、解析、边界检查和 CRC32 校验。
- **开放固件**：提供 selftest、camera、interrupt、boot、storage 和 hardware profile，真实硬件驱动继续保持 blocked。
- **开发工具**：支持交叉编译、指令集审计、自动化测试、场景验证、构建摘要和发布审计。

## 项目结构

| 目录 | 内容 |
|---|---|
| [`emulator/`](emulator/) | MN103S 模拟器、内存模型、设备模型和命令行入口 |
| [`firmware/`](firmware/) | 最小固件源码、启动汇编、链接脚本和构建配置 |
| [`protocol/`](protocol/) | `EMFW/1` 镜像协议读写实现 |
| [`tools/`](tools/) | 构建、测试、审计和发布工具 |
| [`tests/`](tests/) | 协议、模拟器和固件联调测试 |
| [`docs/`](docs/) | 架构、协议、构建、验证和路线文档 |
| `build/` | 本地构建产物，不入库 |
| `release/` | 本地发布目录，不入库 |

## 快速开始

### 环境要求

- Python 3.10 或更高版本
- Git
- MN10300 GCC 14.3.0
- GNU Binutils 2.45
- Windows 配合 WSL2 Ubuntu，或原生 Linux

默认交叉工具链前缀：

```text
/mnt/d/EM10-firmware/em10-fw/xbin/bin/mn10300-elf-
```

工具链配置与构建细节见[构建文档](docs/build.md)。

### 获取源码

```bash
git clone https://github.com/CoralHymn/EM10-OpenFW.git
cd EM10-OpenFW
```

### 构建与测试

在仓库根目录执行：

```bash
python tools/verify_all.py
```

总验证入口按 `capabilities.json` 运行单元测试和全部已启用 target，构建并验证 selftest、camera、interrupt、boot、storage、hardware 固件 profile 与 multicore 软件模型，然后审计镜像、manifest、验证报告、摘要、能力状态和工具链版本。

### 运行模拟器

```bash
python emulator/em10emu.py build/firmware.efw
```

预期输出：

```text
EM10-OpenFW 0.1.0-dev
protocol EMFW/1
selftest OK
timer OK
halt
```

更多运行参数见[模拟器说明](emulator/README.md)。

### 运行相机场景

```bash
python tools/camera_demo.py
```

预期生成 `build/camera/` 下的预览、对焦、拍摄和回放 PNG，以及 `simulation.json`。相机 profile 使用独立镜像 `build/firmware-camera.efw`，不改变默认固件和发布协议。详见[相机运行模拟](docs/camera-simulation.md)。

### 验证定时器中断

```bash
python tools/interrupt_demo.py
```

该命令交叉编译 `build/firmware-interrupt.efw`，验证 Timer1 IRQ 58、5 次中断和 `rti` 返回。详见[中断与定时器](docs/interrupts.md)。

### 验证 v0.1.0 集成入口

```bash
python tools/boot_demo.py
python tools/multicore_demo.py
python tools/storage_demo.py
python tools/hardware_demo.py
```

这些入口分别验证启动日志与内存自检、三核启动/同步/mailbox、SD/FAT32/拍摄文件链，以及真实驱动后端持续 blocked。所有入口都写入 `build/<profile>/simulation.json`。

## 文档

| 文档 | 内容 |
|---|---|
| [架构](docs/architecture.md) | 仓库分层、模拟器边界和固件边界 |
| [EMFW/1 协议](docs/protocol-emfw.md) | 固件镜像格式、校验和与错误处理 |
| [构建](docs/build.md) | 工具链、构建流程和构建产物 |
| [验证](docs/verification.md) | 单元测试、固件联调、相机场景和发布门槛 |
| [相机运行模拟](docs/camera-simulation.md) | 相机设备模型、场景、寄存器与输出 |
| [中断与定时器](docs/interrupts.md) | IVAR、GxICR、Timer1、ISR 和 rti |
| [路线图](docs/roadmap.md) | 当前版本目标与后续开发计划 |
| [完整文档索引](docs/README.md) | 全部项目文档 |

## 参与贡献

欢迎在[项目仓库](https://github.com/CoralHymn/EM10-OpenFW)提交 Issue 和 Pull Request，报告问题或提交代码、测试与文档改进。

提交前请运行：

```bash
python tools/verify_all.py
```

请确保变更包含必要的测试并同步更新相关文档。仓库不接受原厂固件、Mask ROM、stage1、stage2、设备转储、原厂字体和资源，也不接受二进制构建产物。

## 许可

本项目原创代码与文档采用 [Apache License 2.0](LICENSE) 许可。相关权利与材料边界见 [NOTICE](NOTICE)。

## 免责声明

本项目是独立的研究与开发项目，**Olympus 与 OM Digital Solutions 均与本项目无任何关联**，本项目亦未获得二者的授权、赞助或认可。相关产品名称、标识和商标归其各自所有者所有，仅用于指明目标设备。

本软件按“原样”提供，不附带任何明示或暗示的保证。因安装、使用或无法使用本软件而造成的任何设备损坏、数据损失或其他损失，本项目不承担责任。
