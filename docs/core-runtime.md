# Core 运行契约

本页描述 v0.1.0-dev 的 core 软件契约。模拟器实现和测试通过不代表 MN103S 实机行为已经验证。

## 启动与复位

- 所有固件 profile 共用 `firmware/src/start.S`。入口先设置 8 字节对齐栈，再复制 `.data`、清零 `.bss`，最后调用 `em10_boot_prepare`。
- 加载器通过 CPU D0 传入项目定义的复位原因：`0=unknown`、`1=cold`、`2=warm`、`3=watchdog`。这不是硅片复位状态寄存器。
- `em10_boot_prepare` 校验 data/BSS 探针、栈范围和固定测试区。boot profile 输出版本、profile、复位原因和各项结果；其他 profile 保持原有输出。
- `MemoryAccessFault` 可在普通 RAM 的一次读或写中注入位翻转，用于启动内存自检的负向测试。

## 异常与完整上下文

`ExceptionController` 使用项目自定义的 16 项软件向量表。向量基址默认是 `0x7D992100`，不是尚未证实的 MN103S 异常向量寄存器。

异常帧固定为 80 字节，包含 magic、帧大小、异常号、故障地址、PSW、PC、SP、MDR、LIR、LAR、D0-D3、A0-A3、校验和及保留字段。CPU 在指令边界保存帧、关闭中断并按异常优先级进入向量。`restore_exception` 按后进先出顺序恢复完整上下文。

非法指令和未对齐/非法内存访问可自动进入异常向量。异常处理函数重新使能中断后，高优先级中断可以嵌套；`rti` 返回时保留外层异常帧。

## Mailbox

`Mailbox` 是固定容量 FIFO，消息包含 32 位值、来源核和单调递增序号。发送和接收支持零等待与周期超时；满队列、空队列、关闭和非法参数具有独立状态码。等待通过 `idle_hook` 推进，外部时钟必须由该 hook 驱动，避免不可复现的忙等。

## 三核软件模型

`MulticoreSystem` 为 CPU0/1/2 提供独立 CPU 寄存器、栈、中断控制器、运行状态和心跳。释放、复位、停机、步进顺序和周期推进均由调用方显式指定，因此测试结果可重复。

- `CoreBarrier` 支持可重复屏障和缺核超时死锁检测。
- 跨核 mailbox 按目标核分队列，保持发送顺序。
- 共享内存更新通过确定性锁串行化，用于可重复压力测试。
- 心跳超时将核标记为 `faulted`，并保留超时周期和最后心跳。

## 硬件阻塞

次级核释放寄存器、缓存维护、真实 mailbox/IRQ 120 时序、MMU 和看门狗复位来源仍缺少受控实机证据。`multicore.hardware-release` 明确标记为 `blocked`。core 模型不访问这些寄存器，也不把模拟结果视为刷写许可。相关能力继续受 `capabilities.json` 的 L3 发布门阻塞。
