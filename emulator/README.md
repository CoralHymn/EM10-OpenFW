# 模拟器

本目录包含 MN103S 开发模拟器、定时器中断模型和合成相机设备模型。

## 运行固件

```bash
python emulator/em10emu.py build/firmware.efw
python emulator/em10emu.py build/firmware.efw --json
```

## 运行相机

```bash
python tools/build.py --profile camera
python emulator/em10emu.py build/firmware-camera.efw --camera --frames-dir build/camera --json
```

一键构建、验证并导出预览、对焦、拍摄和回放帧：

```bash
python tools/camera_demo.py
```

验证 Timer1 周期中断：

```bash
python tools/interrupt_demo.py
```

常用参数：

| 参数 | 用途 |
|---|---|
| `--max-instructions` | 单次运行指令预算 |
| `--json` | 输出停机状态、指令数、PC、UART 和相机状态 |
| `--camera` | 启用 DCON、FE 和合成相机模型 |
| `--scenario` | 自定义相机场景 JSON |
| `--frames-dir` | 导出相机状态 PNG 帧 |

`--json` 输出包含 `firmware_result` 和 `stop_reason`。退出码 `0` 表示固件正常停机，`2` 表示指令预算耗尽，`3` 表示固件返回错误后停机。

## 模块

| 文件 | 内容 |
|---|---|
| `em10emu.py` | 命令行入口 |
| `em10/cpu.py` | MN103S 基础整数指令子集 |
| `em10/memory.py` | 稀疏内存、地址别名、块访问和 MMIO 分发 |
| `em10/devices.py` | UART 和 CPUM |
| `em10/interrupt.py` | IVAR、GxICR、IAGR、CPU0 路由和 Timer1 |
| `em10/reset.py` | 复位原因、启动内存自检和故障注入 |
| `em10/exception.py` | 软件异常向量、完整上下文帧和异常记录 |
| `em10/mailbox.py` | 固定容量 FIFO、超时和关闭语义 |
| `em10/multicore.py` | CPU0/1/2 独立状态、心跳、屏障和跨核同步 |
| `em10/camera.py` | DCON、FE、合成传感器/ISP/显示和拍摄状态机 |
| `em10/scenario.py` | 确定性场景与按键事件 |
| `em10/frame.py` | RGB 帧哈希和 PNG 输出 |
| `em10/machine.py` | 镜像加载、设备注入和运行循环 |
| `em10/errors.py` | 统一错误类型 |

遇到不支持的指令、未对齐访问、未映射内存或非法 MMIO 时立即失败。模拟器不执行原厂固件，也不包含原厂字节。相机寄存器地址与状态位来自开发资料，传感器像素、AF、JPEG 和镜头动作是合成模型。详见[相机运行模拟](../docs/camera-simulation.md)。
