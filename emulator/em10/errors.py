"""模拟器统一错误类型。"""


class EmulationError(RuntimeError):
    """模拟器无法继续执行。"""


class MemoryFault(EmulationError):
    """内存访问非法。"""


class DeviceFault(EmulationError):
    """设备访问非法。"""


class CpuFault(EmulationError):
    """CPU 指令或状态非法。"""
