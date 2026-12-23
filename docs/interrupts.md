# 中断与定时器

`0.0.2-dev` 中断 profile 验证 MN103S 的 IVAR、GxICR、IAGR、PSW 中断屏蔽、Timer1 周期中断和 `rti` 返回路径。

## 运行

```bash
python tools/interrupt_demo.py
```

也可直接运行：

```bash
python tools/build.py --profile interrupt
python emulator/em10emu.py build/firmware-interrupt.efw --json --max-instructions 100000
```

输出目录为 `build/interrupt/`，包含 `simulation.json` 和构建清单。

## 已实现模型

| 区域 | 地址 | 行为 |
|---|---|---|
| IVAR0–6 | `0x8000 + 4*n` | 保存各级向量低 16 位 |
| vector base | `0x801C` | 保存向量高 16 位 |
| core ID | `0x8050` | 单核开发模型固定返回 0 |
| GxICR | `0x8900 + 4*g` | `LV[14:12]`、`IE[11:8]`、`IR[7:4]`、`ID[3:0]` |
| IAGR | `0x8A00` | 返回最高优先级 pending group 的 `group * 4` |
| CPU0 路由 | `0x99200000` | `+4*irq` 选择 `1 << level` |
| Timer1 | `0x98900000` | 10 通道 control/compare/countdown/IEN/IST |

Timer1 channel 1 使用 IRQ 58。默认固件设置 compare 99，每 100 个虚拟周期触发一次中断；ISR 清除 Timer1 IST 和 GxICR IR0，然后通过 `rti` 恢复 PSW、PC 和栈。

## CPU 行为

- 只有 PSW.IE 置位且 pending level 小于 PSW.LM 时才进入中断。
- 进入中断时栈中写入 PSW 和 PC，清除 IE/LM，并跳转到 `vector_base | IVAR[level]`。
- `rti` 从栈恢复 16 位 PSW、32 位 PC 和 SP。
- `movm [other,d2,d3,a2,a3]` 保存/恢复通用寄存器、MDR、LIR 和 LAR，供向量桩保护中断现场。
- 中断入口不计入固件指令数，但计入虚拟周期和指令预算。

## 默认场景验证

- 固件正常停机
- Timer1 IRQ 58 路由到 level 1
- 恰好进入 5 次中断
- 停机后没有 pending 中断
- UART 输出 `irq OK`

## 限制

当前是单核、确定性、轮询时钟模型，不实现三核路由、mailbox、异常陷阱、真实中断延迟、嵌套优先级证明或外设真实时序。Timer1 的周期以虚拟周期定义，不对应实机 192 MHz 时钟。
