"""SD 扇区模型入口。

实现位于 :mod:`emulator.em10.hardware`，此处保持存储契约的模块边界。
模型只验证确定性扇区行为，不包含真实 SD 控制器时序或电气参数。
"""

from .hardware import SdSimulator

__all__ = ["SdSimulator"]
