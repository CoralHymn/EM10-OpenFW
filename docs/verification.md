# 验证

## 总验证入口

```bash
python tools/verify_all.py
```

该入口依次运行：

1. 全部单元测试。
2. selftest 固件构建、加载和精确输出验证。
3. camera 固件构建、默认场景和 PNG 导出验证。
4. interrupt 固件构建、Timer1 IRQ 58 和 5 次中断验证。
5. 三 profile 发布审计。

发布标签验证使用：

```bash
python tools/verify_all.py --tag v0.0.2-dev
```

报告写入：

- `build/verification.json`：selftest 联调。
- `build/camera/simulation.json`：相机场景。
- `build/interrupt/simulation.json`：中断场景。
- `build/audit.json`：三 profile 审计。
- `build/verification-all.json`：总验证摘要。

## 单元测试

```bash
python tools/test.py
```

覆盖内容：

- EMFW/1 正常解析、CRC、截断、越界、重叠和错误入口。
- ELF32 文件头、可加载段和错误目标。
- 内存别名、未对齐访问、只读区域和 MMIO。
- MN103S 立即数、内存、算术、条件跳转、调用返回和栈帧。
- 固件错误返回、正常停机、错误停机和指令预算。
- 相机按键 FIFO、DCON W1C、FE VD、对焦/拍摄状态转换、未知 MMIO 和 PNG 签名。
- 块设备读写/擦除、SD 初始化与故障、FAT32 长短文件名和满盘/只读/损坏、项目字体和拍摄落盘读回。
- IVAR/GxICR/IAGR、Timer1 周期中断、PSW 屏蔽、rti、movm other 和未知 CPU0 寄存器。
- 内存块访问、MMIO 别名和共享设备单次时钟推进。

## selftest 联调

```bash
python tools/build.py --profile selftest
python emulator/em10emu.py build/firmware.efw --max-instructions 200000
```

预期输出：

```text
EM10-OpenFW 0.0.2-dev
protocol EMFW/1
selftest OK
timer OK
halt
```

预期结果：

- 固件返回 `0` 并正常停机。
- 输出与上述文本逐字节一致。
- 指令数低于 200000。
- 镜像通过 EMFW/1 全部校验。

## 中断联调

```bash
python tools/interrupt_demo.py
```

验证 Timer1 channel 1 的 IRQ 58 路由到 level 1，固件恰好处理 5 次中断并正常停机。`build/interrupt/simulation.json` 记录指令数、虚拟周期、中断次数和最后中断向量。

## 相机场景联调

```bash
python tools/camera_demo.py
```

默认场景验证：

- 相机固件从预览进入两次对焦、采集、回放。
- 显示帧数至少为 4，默认场景为 32 帧。
- 按键 FIFO 保留全部 4 个默认事件。
- 生成 preview、focus、capture、playback 四张 PNG。
- 拍摄帧不包含 OSD，回放帧保留 OSD。
- 最终相机状态为 `off`，固件返回 `0` 并正常停机。
- `build/camera/simulation.json` 记录指令数、状态转换、键码和帧哈希。

## 阴性对照

- 修改镜像任意字节必须触发 CRC32 失败。
- 使用未对齐字访问必须触发内存错误。
- 使用未知指令或 AM33 扩展寄存器必须触发 CPU 错误。
- 超出指令预算必须返回未停机。
- 固件写入非零结果寄存器后停机，必须返回 `firmware-error` 和非零退出码。
- 未实现的存储状态不得报告就绪。
- FAT32 只读、越界、坏簇、满盘和损坏必须返回明确错误。
- 拍摄容器损坏、截断或读回摘要不一致必须拒绝；满盘和写失败不得增加拍摄计数。
- 未识别的 DCON、FE 或 CPU0 中断寄存器访问必须失败。

## 发布审计

```bash
python tools/audit.py --tag v0.0.2-dev
python tools/release.py --tag v0.0.2-dev
```

`release.py` 会自行运行总验证入口。CI 中可先运行总验证入口，再复用报告打包：

```bash
python tools/verify_all.py --tag v0.0.2-dev
python tools/release.py --tag v0.0.2-dev --verification build/verification-all.json
```

审计要求：

- 三个 profile 的版本均为 `0.0.2-dev`。
- 三套镜像、ELF、manifest 和验证报告齐全。
- 镜像与 ELF 摘要和 manifest 一致，报告镜像摘要和 manifest 一致。
- 固件均返回 `0`、正常停机且场景报告通过。
- GCC 为 14.3.0，Binutils 为 2.45，三 profile 工具链信息一致。
- 记录当前 HEAD、受控文件数和标签。
- 仓库不得包含二进制产物、原厂镜像文件名或受限目录。
- 生成发布包前工作区必须干净。

## 限制

模拟器通过不证明实机启动、显示、存储或外设时序。相机场景验证的是开放固件与合成设备模型之间的交互，不证明真实传感器、ISP、AF、镜头、显示或存储行为。
