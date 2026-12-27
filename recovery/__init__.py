"""确定性 NAND 与恢复软件模型。

本包只用于开发验证，不包含 NAND 寄存器、命令时序或实机刷写能力。
"""

from .engine import BootDecision, RecoveryEngine, RecoveryError
from .nand import ECCError, NandModel, NandPowerLoss, ReadResult

__all__ = [
    "BootDecision",
    "ECCError",
    "NandModel",
    "NandPowerLoss",
    "ReadResult",
    "RecoveryEngine",
    "RecoveryError",
]
