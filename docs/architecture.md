# 架构

## 分层

```text
firmware 仅通过固定内存映射和 EMFW/1 入口运行
    ↓
emulator 负责指令执行、内存别名、MMIO 和停机
    ↓
protocol 负责镜像封装、边界检查和 CRC32
    ↓
tools 负责交叉编译、打包、测试和发布审计
```

## 模拟器边界

当前开发模拟器实现：

- MN103S 基础整数指令子集
- `mov`、`movbu`、算术、条件/无条件跳转、`call/ret` 和 `movm` 栈帧
- 32 位寄存器、栈和程序计数器
- 稀疏 DRAM 与 cached/uncached 别名
- UART 文本输出
- 轮询定时器
- CPUM halt 位停机
- IVAR、GxICR、IAGR、CPU0 中断路由和 PSW IE/LM
- Timer1 周期中断、ISR 现场保存和 `rti` 返回
- 未对齐访问和未映射 MMIO 错误
- DCON picture plane/OSD/vsync 开发子集
- FE VD、行计数和帧长度开发子集
- 确定性按键队列、合成传感器/ISP、对焦/拍摄/回放状态机
- RGB 帧哈希和 PNG 导出

当前开发模拟器不实现：

- 三核调度
- 异常陷阱、mailbox 和完整上下文切换
- 真实显示控制器和 GPU
- 尚未接入统一 profile 的 SD、NAND、USB、Wi-Fi 模型
- 真实传感器像素、CFA、RAW DMA、JPEG、AF 算法和镜头物理动作
- cache/DMA 一致性、真实时钟、色彩、曝光、AF 或热行为

## 固件边界

最小固件只使用开发子集：

- 启动时清零 BSS
- 设置栈
- 调用 C 入口
- 输出版本和自测结果
- 轮询定时器
- 写入 CPUM halt 位

## 中断模型边界

中断控制器和 Timer1 始终挂载，但只有固件配置路由、GxICR 和 PSW 后才会交付中断。运行循环每条指令推进一个虚拟周期；Timer1 周期和中断入口均可在 JSON 中复现。模型只实现 CPU0，不包含三核路由、mailbox、异常陷阱和真实延迟。

## 相机模型边界

相机 profile 使用 `0x9C000000` DCON、`0x9B000000` FE 和 `0x9F000000` 项目自定义控制块。前两者复用资料中已定位的地址与状态位；控制块只服务开放固件，不是原厂 ABI。

固件通过轮询按键和状态寄存器推进相机，不依赖原厂任务、HLE 或原厂资源。传感器画面、AF、JPEG 和镜头动作由主机侧确定性模型合成，验证的是状态机、显示链和固件交互，不是实机图像科学。

`emulator/em10/hardware.py` 提供独立的 hardware 驱动门禁和模拟后端，覆盖 SD、传感器 FE、ISP、AF、JPEG、镜头、USB、Wi-Fi 与 NAND。真实后端统一返回 `evidence-missing`，不会调用 MMIO；已定位寄存器只按证据表开放。该模块尚未接入统一 firmware profile，也不改变 L1/L2/L3 发布门。

## 协议边界

`EMFW/1` 是项目自定义加载协议，不是原厂更新格式。它用于开发模拟器和开放固件之间的可校验加载，不用于实机刷写。相机能力不改变 `EMFW/1` 格式，通过独立构建 profile 和场景配置启用。
