"""NAND 页模型入口。

实现位于 :mod:`emulator.em10.hardware`，此处保持恢复契约的模块边界。
模型包含稀疏页、1→0 编程、整块擦除和坏块注入，不包含真实 ECC、BBM 或
Denali 手册级时序。
"""

from .hardware import NandSimulator

__all__ = ["NandSimulator"]
