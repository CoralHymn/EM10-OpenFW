# 文档索引

| 文档 | 用途 |
|---|---|
| [架构](architecture.md) | 仓库分层、模拟器边界和固件边界 |
| [EMFW 协议](protocol-emfw.md) | 固件镜像格式、校验和错误处理 |
| [构建](build.md) | 工具链、构建产物和一键命令 |
| [验证](verification.md) | 单元测试、联调测试和发布门槛 |
| [能力契约](capabilities.md) | v0.1.0-dev 统一能力矩阵、状态和三层发布门 |
| [Core 运行契约](core-runtime.md) | 启动、复位、异常上下文、mailbox 和三核软件模型 |
| [相机运行模拟](camera-simulation.md) | 相机设备模型、场景、寄存器与输出 |
| [存储、文本与拍摄文件](storage.md) | 块设备、SD 模型、FAT32、项目字体和拍摄读回 |
| [Hardware 驱动证据](hardware-evidence.md) | SD、传感器、ISP、AF、JPEG、镜头、USB、Wi-Fi 和 NAND 的证据边界 |
| [恢复候选包](recovery-candidate.md) | NAND/ECC、A/B 槽、journal、回滚、掉电注入和未验证候选包 |
| [中断与定时器](interrupts.md) | IVAR、GxICR、Timer1、ISR 和 rti |
| [CI 检查与发布](ci-release.md) | GitHub 与 CNB 推送检查和标签发布流程 |
| [路线](roadmap.md) | 0.0.1-dev、0.0.2-dev、0.1.0-dev 及后续版本目标 |
| [0.0.1-dev 发布记录](release-0.0.1-dev.md) | 首个开发版的验证结果与限制 |
| [证据](evidence.md) | 地址、参考来源和未验证项 |

## 规则

- 事实、设计和未知项必须分开描述
- 社区记录不能写成本项目已实机验证
- 新地址和新结构必须标注来源
- 原厂字节和未授权资源不得进入仓库
