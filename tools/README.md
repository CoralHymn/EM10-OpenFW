# 工具

| 工具 | 用途 |
|---|---|
| `build.py` | 编译固件并生成 EMFW 镜像 |
| `test.py` | 运行全部单元测试和联调测试 |
| `verify.py` | 构建并验证真实固件输出 |
| `audit.py` | 检查仓库泄漏、版本和构建摘要 |
| `release.py` | 生成与标签匹配的发布清单 |
| `ci/install-toolchain.sh` | 从 GNU 官方源码构建固定版本 MN103S 工具链 |

工具只使用 Python 标准库和固定版本 MN103S 交叉工具链。
