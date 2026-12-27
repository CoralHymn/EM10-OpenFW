# 工具

| 工具 | 用途 |
|---|---|
| `verify_all.py` | 运行单元测试、三 profile 联调、恢复候选包和发布审计 |
| `build.py` | 编译指定 profile 并生成 EMFW 镜像 |
| `test.py` | 运行全部单元测试 |
| `verify.py` | 构建并验证 selftest 固件输出 |
| `camera_demo.py` | 构建并验证合成相机场景 |
| `interrupt_demo.py` | 构建并验证 Timer1 中断场景 |
| `candidate.py` | 生成并复核未实机验证、不可刷写的恢复候选包 |
| `audit.py` | 检查仓库泄漏、三 profile 摘要、报告和工具链版本 |
| `release.py` | 生成包含三 profile 的发布清单与发布包 |
| `ci/install-toolchain.sh` | 从 GNU 官方源码构建固定版本 MN103S 工具链 |

工具只使用 Python 标准库和固定版本 MN103S 交叉工具链。提交前运行 `python tools/verify_all.py`。
