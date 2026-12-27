# 恢复候选包与软件恢复模型

本目录中的候选包只用于开发验证。**未实机验证，不建议刷写。**

## 边界

- 不连接相机，不访问 NAND 控制器，不执行刷写。
- NAND 几何参数、SECDED ECC、坏块和掉电均为确定性软件模型。
- 模型不声明真实 NAND 寄存器、命令时序、器件参数或电气行为。
- `hardware_verified=false`、`flash_ready=false`、`flashing_authorized=false` 是候选包的强制字段。

## 候选包

```text
build/candidate/
  candidate.json
  payload.efw
  simulation.json
  WARNING.txt
  SHA256SUMS
```

`candidate.json` 记录板卡、架构、EMFW 目标、恢复格式、目标槽、镜像长度、SHA-256、CRC32、入口和软件仿真结果。加载器检查文件集合、路径、摘要、EMFW 结构、兼容性和安全门；任一字段被提升为“可刷写”都会拒绝。

生成与复核：

```bash
python tools/build.py --profile selftest
python tools/candidate.py
python -c "from pathlib import Path; from protocol.candidate import load_package; load_package(Path('build/candidate'))"
```

## 恢复状态机

`recovery/nand.py` 提供稀疏页、1→0 编程、整块擦除、坏块、单位比特纠正、双比特检测和持久化边界掉电。ECC 由软件模型管理，不与真实控制器 ECC 兼容。

`recovery/engine.py` 保留两个 journal 块和 A/B 两个槽。安装依次写入 `prepared`、槽数据、双槽元数据、`staged`、读回验证、`verified` 和 `committed`。新 journal 写入另一个块，掉电或损坏时回退到上一个完整记录。

启动计数按槽持久化；活动槽计数超过上限或损坏时，状态机切换到已验证的回退槽。两个槽的启动尝试均耗尽，或两个 journal 都不可用时，状态机拒绝启动，不猜测活动槽。重开实例使用 journal 中的尝试上限。候选安装和启动计数均在软件 NAND 上执行，结果写入 `simulation.json`。

## 未解决阻塞

真实 NAND 控制器寄存器、命令时序、器件页/块参数、ECC 算法、坏块策略和受控实机恢复证据仍缺失。取得这些证据并完成受控实机验证前，候选包不可用于刷写。
