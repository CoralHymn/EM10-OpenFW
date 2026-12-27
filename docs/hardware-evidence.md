# Hardware 驱动证据映射

资料根目录：`E:\code\CNB\EM10固件逆向`。本仓库只引用路径和结论，不复制原厂固件、转储、反汇编字节或受限资源。

证据强度沿用来源台账：`OBS-BIN` 表示固定镜像的静态观察，`RE-COMM` 表示社区记录，`DERIVED` 表示由记录推导，`EMU` 表示模拟器观察。没有本项目受控实机记录的能力保持 `blocked`。

## 盘点

| 驱动 | 主要来源 | 已有证据 | 证据强度 | 本仓库实现边界 | 仍缺证据 |
|---|---|---|---|---|---|
| SD 控制器 | `docs/01-hardware-baseline.md`、`docs/07-storage-usb-network.md`、`docs/90-open-questions.md` | SD/SDHC/SDXC、FAT32、文件操作串行化 | 公开规格 / RE-COMM | 统一块设备接口、确定性 SD 扇区模型；真实初始化返回 `evidence-missing`，无 MMIO 地址 | 控制器寄存器、时钟、DMA、热插拔、电气和受控读写 |
| 传感器 | `docs/31-lens-sensor-mechanics.md`、`docs/22-isp-engine-registers.md` | Sensor FE `0x9B000000`，IRQ 4–7，VD bit25，W1C 状态、mask、行计数和帧长 | RE-COMM / OBS-BIN | 已定位 FE 寄存器的 32 位只读访问及 status W1C/mask 写入；合成 Bayer 帧；真实初始化阻塞 | 传感器型号、寄存器、时钟、CFA、黑电平、供电和真实帧输出 |
| ISP / IPU | `docs/22-isp-engine-registers.md`、`docs/08-imaging-pipeline.md` | IPU `0x9E000000` 顶层状态、start mask、DMA 寄存器和格式码；RAW12 打包 | RE-COMM / OBS-BIN | 已定位寄存器的访问表和原始状态读取；确定性 RAW12→YUV422 模型；真实作业提交阻塞 | 完整 module MMIO、DMA descriptor、pipeline、颜色、同步和实机结果 |
| AF | `docs/31-lens-sensor-mechanics.md` | AF evaluator `0x9B401000`，request/status/enable，IRQ 13 | RE-COMM / OBS-BIN | 已定位状态/mask 访问；合成对比度指标和完成状态；真实 AF 请求阻塞 | 指标语义、阈值、采样时序、算法契约和实机对焦记录 |
| JPEG | `docs/22-isp-engine-registers.md`、`docs/08-imaging-pipeline.md` | stream codec `0x99900000`，IRQ 97，event、字节计数、pointer/pitch 寄存器 | RE-COMM / OBS-BIN | 已定位 codec 寄存器和 event/字节计数访问；确定性合成载荷；真实编码阻塞 | 编码器完整配置、量化/Huffman 表、DMA、错误恢复和实机位流 |
| 镜头 | `docs/31-lens-sensor-mechanics.md`、`docs/08-imaging-pipeline.md` | lens MMIO `0x9BB00000` 的 TX packer 字段；focus request/reply 结构 | RE-COMM / OBS-BIN | 已定位寄存器只读访问；有界抽象位置模型；所有真实移动、光圈和回零阻塞 | lens bus 电气、命令时序、脉冲单位/符号、限位、校准和安全停止 |
| USB | `docs/32-usb-ptp-mtp.md`、`docs/07-storage-usb-network.md` | VID/PID、MTP endpoint、12-byte PTP header、控制器范围 `0x98F01000–0x98F010C0` | RE-COMM / OBS-BIN | PTP container 协议模型和端点队列模拟；真实初始化/传输阻塞，不臆造控制器寄存器 | 控制器寄存器、descriptor 字节、PHY、枚举/复位时序和实机传输 |
| Wi-Fi | `docs/27-wifi-olnet-http.md`、`docs/07-storage-usb-network.md` | BCM43362、固件标识、ioctl/iovar 入口、502-byte scan block、52-byte join params | RE-COMM / OBS-BIN | scan/join 协议模型、AP/scan/station 状态模拟；真实射频初始化阻塞 | SDIO CMD52/53、固件加载、校准、电源、WPA/WPS、DHCP 和稳定控制路径 |
| NAND | `docs/29-nand-storage-update.md`、`docs/90-open-questions.md` | page/spare/block 几何、Denali 窗口、物理 read/write/erase 入口、初始化寄存器序列 | RE-COMM / OBS-BIN | 稀疏 NAND 模型、1→0 编程、整块擦除、坏块注入；Denali 已定位寄存器只读访问；真实读写阻塞 | NAND 型号、Denali 手册语义、ECC、STL/BML 元数据、BBM 实机和掉电恢复 |

## 访问策略

- 真实后端没有寄存器证据时返回 `HAL_ERR_EVIDENCE_MISSING`，不调用 MMIO。
- 低层寄存器访问只接受资料中明确出现的偏移和 32 位宽度；未知偏移、宽度和地址一律拒绝。
- 真实后端只开放已证据化的诊断读取；status 的 W1C、IRQ mask 和 JPEG event/ack 仅在模拟后端按记录实现。镜头写入、NAND 写入和所有高层动作在真实后端保持禁用。
- 模拟后端与真实后端使用同一驱动状态机，但模拟结果永远不升级为实机证据。
- 合成帧、AF 分数、JPEG 载荷、USB 端点、Wi-Fi 扫描和 SD/NAND 内容只用于确定性测试。

## 证据冲突与限制

- 传感器只有前端证据，不能把 FE 寄存器当作传感器寄存器。
- JPEG 资料同时包含解码 DMA 和 stream codec；当前访问层只覆盖已定位的 stream codec，不声称完整编码器。
- AF result words 和 lens focus pulse 的物理语义未知，原始值不得解释为距离或方向。
- USB controller 只有范围，没有寄存器表，因此真实 USB 驱动没有 MMIO 访问层。
- Wi-Fi 的 20 秒等待是社区实现记录，不是本仓库的硬件安全限值。
- NAND 的 `0x98D01800/04` 与 serial-flash 记录存在 bus mux 冲突；当前只读访问不触发命令。

## 验证

```bash
python -m unittest tests.test_hardware_drivers tests.test_hardware_protocols -v
python tools/capabilities.py
```

C 接口测试优先使用主机 `cc/gcc`，Windows 无主机编译器时使用 WSL GCC。测试覆盖真实后端门禁、未知寄存器拒绝、W1C、镜头/NAND 写保护、合成影像链、SD/NAND 故障注入、USB PTP 容器和 BCM scan/join 布局。
