# 模拟器

本目录包含 MN103S 开发模拟器。

## 运行

```bash
python emulator/em10emu.py build/firmware.efw
python emulator/em10emu.py build/firmware.efw --json
```

常用参数：

| 参数 | 用途 |
|---|---|
| `--max-instructions` | 单次运行指令预算 |
| `--json` | 输出停机状态、指令数、PC 和 UART 文本 |

## 模块

| 文件 | 内容 |
|---|---|
| `em10emu.py` | 命令行入口 |
| `em10/cpu.py` | MN103S 基础整数指令子集 |
| `em10/memory.py` | 稀疏内存、地址别名和 MMIO 分发 |
| `em10/devices.py` | UART、轮询定时器和 CPUM |
| `em10/machine.py` | 镜像加载与运行循环 |
| `em10/errors.py` | 统一错误类型 |

遇到不支持的指令、未对齐访问、未映射内存或非法 MMIO 时立即失败。模拟器不执行原厂固件，也不包含原厂字节。
