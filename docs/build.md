# 构建

## 环境

- Python 3.10 或更高版本
- MN10300 GCC 14.3.0
- GNU Binutils 2.45
- Windows 使用 WSL2 Ubuntu，Linux 可直接执行

默认交叉工具链前缀：

```text
/mnt/d/EM10-firmware/em10-fw/xbin/bin/mn10300-elf-
```

可通过 `--prefix` 或环境变量 `MN10300_PREFIX` 指定其他路径。命令行参数优先于环境变量。

CI 使用 `tools/ci/install-toolchain.sh` 从 GNU 官方源码构建固定版本工具链，不依赖本机路径。

本地也可以独立构建工具链：

```bash
bash tools/ci/install-toolchain.sh /opt/mn10300
export MN10300_PREFIX=/opt/mn10300/bin/mn10300-elf-
```

## 命令

```bash
python tools/build.py
python tools/build.py --profile camera
python tools/build.py --profile interrupt
python tools/build.py --profile boot
python tools/build.py --profile storage
python tools/build.py --profile hardware
python tools/test.py
python tools/verify.py
python tools/camera_demo.py
python tools/interrupt_demo.py
python tools/boot_demo.py
python tools/multicore_demo.py
python tools/storage_demo.py
python tools/hardware_demo.py
python tools/verify_all.py
```

构建流程：

1. 检查交叉工具链目标、GCC 14.3.0 和 Binutils 2.45
2. 调用 `firmware/Makefile`
3. 解析 MN10300 ELF32 可加载段
4. 生成 `EMFW/1` 镜像
5. 审计 MN10300 与 AM33 反汇编差异，拒绝扩展指令
6. 输出 SHA-256 和构建清单

## 产物

| 文件 | 内容 |
|---|---|
| `build/firmware.elf` | 带符号的交叉编译产物 |
| `build/firmware.map` | 链接映射 |
| `build/firmware.efw` | 模拟器加载镜像 |
| `build/manifest.json` | 自检 profile 版本、入口、大小和摘要 |
| `build/firmware-camera.elf` | 相机 profile 交叉编译产物 |
| `build/firmware-camera.map` | 相机 profile 链接映射 |
| `build/firmware-camera.efw` | 相机 profile 模拟器加载镜像 |
| `build/manifest-camera.json` | 相机 profile 构建清单 |
| `build/firmware-interrupt.elf` | 中断 profile 交叉编译产物 |
| `build/firmware-interrupt.map` | 中断 profile 链接映射 |
| `build/firmware-interrupt.efw` | 中断 profile 模拟器加载镜像 |
| `build/manifest-interrupt.json` | 中断 profile 构建清单 |
| `build/camera/` | 相机场景 PNG、状态报告和清单 |
| `build/interrupt/` | 中断场景状态报告和清单 |
| `build/boot/` | boot profile 启动与内存自检报告 |
| `build/multicore/` | 三核启动、同步和 mailbox 报告 |
| `build/storage/` | SD/FAT32/拍摄文件链报告 |
| `build/hardware/` | 真实后端 blocked 与模拟后端报告 |
| `build/verification-all.json` | 单元测试、能力矩阵 target 和审计摘要 |
| `build/audit.json` | HEAD、受控文件数、工具链、能力状态和 target 摘要审计 |

已启用 profile 的版本均为 `0.1.0-dev`。构建目录不入库。
