"""MN103S 基础整数指令子集。"""

from __future__ import annotations

from .errors import CpuFault, MemoryFault
from .exception import (
    EXC_ILLEGAL_INSTRUCTION,
    EXC_MEMORY_FAULT,
    EXC_MISALIGNED_ACCESS,
    EXCEPTION_FRAME_SIZE,
    EXCEPTION_PRIORITY,
    ContextFrame,
    ExceptionController,
    ExceptionRequest,
)
from .interrupt import InterruptController
from .memory import Memory

MASK32 = 0xFFFFFFFF
SIGN32 = 0x80000000

PSW_Z = 0x01
PSW_N = 0x02
PSW_C = 0x04
PSW_V = 0x08
PSW_LM = 0x0700
PSW_IE = 0x0800


def _signed(value: int, bits: int) -> int:
    sign = 1 << (bits - 1)
    return value - (1 << bits) if value & sign else value


class CPU:
    """MN103S 开发模拟器 CPU。"""

    def __init__(
        self,
        memory: Memory,
        entry: int,
        interrupts: InterruptController | None = None,
        exceptions: ExceptionController | None = None,
        *,
        core_id: int = 0,
        initial_d0: int = 0,
    ) -> None:
        if not isinstance(core_id, int) or isinstance(core_id, bool) or not 0 <= core_id <= 0xFF:
            raise ValueError("core_id 必须在 0..255 之间")
        if not isinstance(initial_d0, int) or isinstance(initial_d0, bool) or not 0 <= initial_d0 <= MASK32:
            raise ValueError("initial_d0 必须是 32 位整数")
        self.memory = memory
        self.interrupts = interrupts
        self.exceptions = exceptions
        self.core_id = core_id
        self.d = [initial_d0, 0, 0, 0]
        self.a = [0, 0, 0, 0]
        self.sp = 0
        self.pc = entry & MASK32
        self.psw = 0
        self.mdr = 0
        self.lir = 0
        self.lar = 0
        self.instructions = 0
        self.interrupt_count = 0
        self.exception_count = 0
        self._exception_frames: list[int] = []
        self._ip = self.pc
        self._branch_taken = False

    def step(self) -> None:
        if self.exceptions is not None:
            request = self.exceptions.take()
            if request is not None:
                self._take_exception(request)
                return
        if self.interrupts is not None:
            pending = self.interrupts.best_pending()
            if (
                pending is not None
                and self.psw & PSW_IE
                and pending[0] < ((self.psw & PSW_LM) >> 8)
            ):
                self._take_interrupt(*pending)
                return
        self.instructions += 1
        start = self.pc
        self._ip = start
        self._branch_taken = False
        try:
            opcode = self._fetch8()
            self._execute(opcode, start)
        except MemoryFault as error:
            if self.exceptions is None:
                raise
            self.pc = start
            cause = EXC_MISALIGNED_ACCESS if "未对齐" in str(error) else EXC_MEMORY_FAULT
            self._take_exception(ExceptionRequest(cause, start))
            return
        except CpuFault:
            if self.exceptions is None:
                raise
            self.pc = start
            self._take_exception(ExceptionRequest(EXC_ILLEGAL_INSTRUCTION, start))
            return
        if not self._branch_taken:
            self.pc = self._ip & MASK32

    def _take_interrupt(self, level: int, group: int) -> None:
        if self.interrupts is None:
            raise CpuFault("没有中断控制器")
        vector = self.interrupts.vector(level)
        stack = (self.sp - 8) & MASK32
        self.memory.write(stack, 4, self.psw)
        self.memory.write((stack + 4) & MASK32, 4, self.pc)
        self.sp = stack
        self.psw = (self.psw & ~(PSW_IE | PSW_LM)) | (level << 8)
        self.pc = vector
        self.interrupt_count += 1
        self.interrupts.record_take(level, group, vector, self.instructions)

    @property
    def exception_frames(self) -> tuple[int, ...]:
        return tuple(self._exception_frames)

    def _take_exception(self, request: ExceptionRequest) -> None:
        if self.exceptions is None:
            raise CpuFault("没有异常控制器")
        vector = self.exceptions.vector(request.cause)
        if vector is None:
            raise CpuFault(f"异常 {request.cause} 未配置向量")
        if self.sp & 7:
            raise CpuFault("异常栈未按 8 字节对齐")
        frame_address = (self.sp - EXCEPTION_FRAME_SIZE) & MASK32
        frame = ContextFrame(
            cause=request.cause,
            fault_address=request.fault_address,
            psw=self.psw,
            pc=self.pc,
            sp=self.sp,
            mdr=self.mdr,
            lir=self.lir,
            lar=self.lar,
            d=tuple(self.d),
            a=tuple(self.a),
        )
        self.memory.write_block(frame_address, frame.encode())
        self._exception_frames.append(frame_address)
        self.sp = frame_address
        self.psw = (self.psw & ~(PSW_IE | PSW_LM)) | (EXCEPTION_PRIORITY << 8)
        self.pc = vector
        self.exception_count += 1
        self.exceptions.record_take(request, vector, frame_address, self.instructions)

    def restore_exception(self, frame_address: int) -> ContextFrame:
        """恢复异常入口保存的完整上下文，仅允许按后进先出顺序返回。"""

        if not self._exception_frames or frame_address != self._exception_frames[-1]:
            raise CpuFault("异常帧不是当前栈顶")
        frame = ContextFrame.decode(self.memory.read_block(frame_address, EXCEPTION_FRAME_SIZE))
        self.d[:] = frame.d
        self.a[:] = frame.a
        self.sp = frame.sp
        self.pc = frame.pc
        self.psw = frame.psw
        self.mdr = frame.mdr
        self.lir = frame.lir
        self.lar = frame.lar
        self._exception_frames.pop()
        return frame

    def _fetch8(self) -> int:
        value = self.memory.read(self._ip, 1)
        self._ip = (self._ip + 1) & MASK32
        return value

    def _fetch16(self) -> int:
        low = self._fetch8()
        return low | (self._fetch8() << 8)

    def _fetch32(self) -> int:
        value = self._fetch16()
        return value | (self._fetch16() << 16)

    def _reg(self, code: int) -> int:
        if 0 <= code < 4:
            return self.d[code]
        if 4 <= code < 8:
            return self.a[code - 4]
        raise CpuFault(f"非法寄存器编号 {code}")

    def _set_reg(self, code: int, value: int) -> None:
        value &= MASK32
        if 0 <= code < 4:
            self.d[code] = value
        elif 4 <= code < 8:
            self.a[code - 4] = value
        else:
            raise CpuFault(f"非法寄存器编号 {code}")

    def _set_flags(self, value: int, *, carry: bool = False, overflow: bool = False) -> None:
        value &= MASK32
        self.psw &= ~(PSW_Z | PSW_N | PSW_C | PSW_V)
        if value == 0:
            self.psw |= PSW_Z
        if value & SIGN32:
            self.psw |= PSW_N
        if carry:
            self.psw |= PSW_C
        if overflow:
            self.psw |= PSW_V

    def _add_flags(self, left: int, right: int, result: int) -> None:
        carry = result < left
        overflow = bool(~(left ^ right) & (left ^ result) & SIGN32)
        self._set_flags(result, carry=carry, overflow=overflow)

    def _sub_flags(self, left: int, right: int, result: int) -> None:
        carry = left < right
        overflow = bool((left ^ right) & (left ^ result) & SIGN32)
        self._set_flags(result, carry=carry, overflow=overflow)

    def _condition(self, opcode: int) -> bool:
        z = bool(self.psw & PSW_Z)
        n = bool(self.psw & PSW_N)
        c = bool(self.psw & PSW_C)
        v = bool(self.psw & PSW_V)
        conditions = {
            0xC0: n != v,
            0xC1: not z and n == v,
            0xC2: n == v,
            0xC3: z or n != v,
            0xC4: c,
            0xC5: not c and not z,
            0xC6: not c,
            0xC7: c or z,
            0xC8: z,
            0xC9: not z,
        }
        if opcode == 0xCA:
            return True
        return conditions.get(opcode, False)

    def _execute(self, opcode: int, start: int) -> None:
        if 0xC0 <= opcode <= 0xCA:
            displacement = _signed(self._fetch8(), 8)
            if self._condition(opcode):
                self.pc = (start + displacement) & MASK32
                self._branch_taken = True
            return

        if opcode == 0xCB:
            return
        if opcode == 0xCC:
            displacement = _signed(self._fetch16(), 16)
            self.pc = (start + displacement) & MASK32
            self._branch_taken = True
            return
        if opcode in (0xCE, 0xCF):
            self._movm(opcode)
            return
        if opcode == 0xCD:
            self._call16(start)
            return
        if opcode == 0xDD:
            self._call32(start)
            return
        if opcode == 0xDF:
            self._ret()
            return

        if opcode == 0xF8:
            self._prefix_f8()
            return
        if opcode == 0xFA:
            self._prefix_fa()
            return
        if opcode == 0xFC:
            self._prefix_fc()
            return
        if opcode == 0xF1:
            self._prefix_f1()
            return
        if opcode == 0xF2:
            self._prefix_f2()
            return
        if opcode == 0xF0:
            self._prefix_f0()
            return

        if 0x80 <= opcode <= 0x8F:
            pair = opcode & 0x0F
            source = (pair >> 2) & 3
            target = pair & 3
            if source == target:
                self.d[target] = _signed(self._fetch8(), 8) & MASK32
            else:
                self.d[target] = self.d[source]
            return

        if 0x90 <= opcode <= 0x9F:
            pair = opcode & 0x0F
            source = (pair >> 2) & 3
            target = pair & 3
            if source == target:
                self.a[target] = self._fetch8()
            else:
                self.a[target] = self.a[source]
            return

        if 0xA0 <= opcode <= 0xAF:
            pair = opcode & 0x0F
            source = (pair >> 2) & 3
            target = pair & 3
            right = _signed(self._fetch8(), 8) & MASK32 if source == target else self.d[source]
            self._compare(self.d[target], right)
            return

        if 0xB0 <= opcode <= 0xBF:
            pair = opcode & 0x0F
            source = (pair >> 2) & 3
            target = pair & 3
            right = _signed(self._fetch8(), 8) & MASK32 if source == target else self.a[source]
            self._compare(self.a[target], right)
            return

        if 0xE0 <= opcode <= 0xEF:
            pair = opcode & 0x0F
            source = (pair >> 2) & 3
            target = pair & 3
            left = self.d[target]
            right = self.d[source]
            result = (left + right) & MASK32
            self.d[target] = result
            self._add_flags(left, right, result)
            return

        if opcode in (0x00, 0x04, 0x08, 0x0C):
            self.d[(opcode >> 2) & 3] = 0
            self._set_flags(0)
            return
        if opcode in (0x40, 0x44, 0x48, 0x4C):
            index = (opcode >> 2) & 3
            result = (self.d[index] + 1) & MASK32
            self.d[index] = result
            self._set_flags(result, carry=bool(self.psw & PSW_C))
            return
        if 0x50 <= opcode <= 0x53:
            self.a[opcode & 3] = (self.a[opcode & 3] + 4) & MASK32
            return
        if 0x54 <= opcode <= 0x57:
            index = opcode & 3
            value = self.d[index] & MASK32
            result = (value << 2) & MASK32
            self.d[index] = result
            carry = bool(value & (SIGN32 >> 1))
            self._set_flags(result, carry=carry)
            return
        if 0x14 <= opcode <= 0x17:
            index = opcode & 3
            self.d[index] &= 0xFF
            self._set_flags(self.d[index])
            return
        if 0x18 <= opcode <= 0x1B:
            index = opcode & 3
            self.d[index] = _signed(self.d[index] & 0xFFFF, 16) & MASK32
            self._set_flags(self.d[index])
            return
        if 0x1C <= opcode <= 0x1F:
            index = opcode & 3
            self.d[index] &= 0xFFFF
            self._set_flags(self.d[index])
            return
        if 0x3C <= opcode <= 0x3F:
            self.a[opcode & 3] = self.sp
            return
        if 0x24 <= opcode <= 0x27:
            self.a[opcode & 3] = self._fetch16()
            return
        if 0x2C <= opcode <= 0x2F:
            self.d[opcode & 3] = _signed(self._fetch16(), 16) & MASK32
            return
        if 0x28 <= opcode <= 0x2B:
            index = opcode & 3
            left = self.d[index]
            right = _signed(self._fetch8(), 8) & MASK32
            result = (left + right) & MASK32
            self.d[index] = result
            self._add_flags(left, right, result)
            return
        if 0x20 <= opcode <= 0x23:
            index = opcode & 3
            left = self.a[index]
            right = _signed(self._fetch8(), 8) & MASK32
            self.a[index] = (left + right) & MASK32
            return
        if 0x60 <= opcode <= 0x7F:
            pair = opcode & 0x3F
            target = (pair >> 2) & 3
            address_reg = pair & 3
            address = self.a[address_reg]
            if opcode < 0x70:
                self.memory.write(address, 4, self.d[target])
            else:
                self.d[target] = self.memory.read(address, 4)
            return

        raise CpuFault(f"不支持的指令 0x{opcode:02X}，PC=0x{start:08X}")

    def _compare(self, left: int, right: int) -> None:
        self._sub_flags(left, right, (left - right) & MASK32)

    def _prefix_f0(self) -> None:
        subopcode = self._fetch8()
        if subopcode == 0xFD:
            self._rti()
            return
        pair = subopcode & 0x3F
        data_reg = (pair >> 2) & 3
        address_reg = pair & 3
        address = self.a[address_reg]
        if subopcode & 0xF0 == 0x40:
            self.d[data_reg] = self.memory.read(address, 1)
        elif subopcode & 0xF0 == 0x50:
            self.memory.write(address, 1, self.d[data_reg])
        else:
            raise CpuFault(f"不支持的 F0 指令 0x{subopcode:02X}")

    def _prefix_f8(self) -> None:
        subopcode = self._fetch8()
        if subopcode == 0xFE:
            self.sp = (self.sp + _signed(self._fetch8(), 8)) & MASK32
            return
        if subopcode & 0xF0 in (0x00, 0x10, 0x20, 0x30, 0x40, 0x50):
            pair = subopcode & 0x3F
            data_reg = (pair >> 2) & 3
            address_reg = pair & 3
            address = (self.a[address_reg] + _signed(self._fetch8(), 8)) & MASK32
            operation = subopcode & 0xF0
            if operation == 0x00:
                self.d[data_reg] = self.memory.read(address, 4)
            elif operation == 0x10:
                self.memory.write(address, 4, self.d[data_reg])
            elif operation == 0x20:
                self.a[data_reg] = self.memory.read(address, 4)
            elif operation == 0x30:
                self.memory.write(address, 4, self.a[data_reg])
            elif operation == 0x40:
                self.d[data_reg] = self.memory.read(address, 1)
            else:
                self.memory.write(address, 1, self.d[data_reg])
            return
        if subopcode & 0xFC in (0xE0, 0xE4):
            index = subopcode & 3
            immediate = self._fetch8()
            operation = subopcode & 0xFC
            if operation == 0xE0:
                self.d[index] &= immediate
            else:
                self.d[index] |= immediate
            self._set_flags(self.d[index])
            return
        if subopcode & 0xFC == 0xC8:
            index = subopcode & 3
            shift = self._fetch8()
            value = self.d[index] & MASK32
            if shift == 0:
                result = value
                carry = bool(value & 1)
            elif shift < 32:
                result = (value >> shift) | ((MASK32 << (32 - shift)) & MASK32 if value & SIGN32 else 0)
                carry = bool((value >> (shift - 1)) & 1)
            else:
                result = MASK32 if value & SIGN32 else 0
                carry = bool(value & SIGN32)
            self.d[index] = result & MASK32
            self._set_flags(result, carry=carry)
            return
        raise CpuFault(f"不支持的 F8 指令 0x{subopcode:02X}")

    def _prefix_fa(self) -> None:
        subopcode = self._fetch8()
        if subopcode == 0xFC:
            self.psw &= self._fetch16()
            return
        if subopcode == 0xFD:
            self.psw |= self._fetch16()
            return
        self._prefix_memory_or_immediate(subopcode, 16)

    def _prefix_fc(self) -> None:
        subopcode = self._fetch8()
        self._prefix_memory_or_immediate(subopcode, 32)

    def _prefix_memory_or_immediate(self, subopcode: int, width: int) -> None:
        fetch = self._fetch16 if width == 16 else self._fetch32
        if 0xCC <= subopcode <= 0xCF:
            self.d[subopcode & 3] = fetch()
            return
        if 0xDC <= subopcode <= 0xDF:
            self.a[subopcode & 3] = fetch()
            return
        if subopcode & 0xFC in (0xC0, 0xC4, 0xC8, 0xD0, 0xD4, 0xD8):
            index = subopcode & 3
            immediate = fetch()
            operation = subopcode & 0xFC
            target_is_address = operation >= 0xD0
            left = self.a[index] if target_is_address else self.d[index]
            if operation in (0xC0, 0xD0):
                result = (left + immediate) & MASK32
                self._set_reg(4 + index if target_is_address else index, result)
                self._add_flags(left, immediate, result)
            elif operation in (0xC4, 0xD4):
                result = (left - immediate) & MASK32
                self._set_reg(4 + index if target_is_address else index, result)
                self._sub_flags(left, immediate, result)
            else:
                self._compare(left, immediate)
            return
        if subopcode & 0xFC in (0xE0, 0xE4, 0xE8):
            index = subopcode & 3
            immediate = fetch()
            operation = subopcode & 0xFC
            if operation == 0xE0:
                self.d[index] &= immediate
            elif operation == 0xE4:
                self.d[index] |= immediate
            else:
                self.d[index] ^= immediate
            self._set_flags(self.d[index])
            return
        if 0xA4 <= subopcode <= 0xA7:
            self.d[subopcode & 3] = self.memory.read(fetch(), 4)
            return
        if subopcode in (0x81, 0x85, 0x89, 0x8D):
            index = (subopcode - 0x81) // 4
            self.memory.write(fetch(), 4, self.d[index])
            return
        if 0xAC <= subopcode <= 0xAF:
            self.d[subopcode & 3] = self.memory.read(fetch(), 2)
            return
        if subopcode in (0x83, 0x87, 0x8B, 0x8F):
            index = (subopcode - 0x83) // 4
            self.memory.write(fetch(), 2, self.d[index])
            return
        if 0xA8 <= subopcode <= 0xAB:
            self.d[subopcode & 3] = self.memory.read(fetch(), 1)
            return
        if subopcode in (0x82, 0x86, 0x8A, 0x8E):
            index = (subopcode - 0x82) // 4
            self.memory.write(fetch(), 1, self.d[index])
            return
        if subopcode & 0xF0 in (0x00, 0x10, 0x20, 0x30, 0x40, 0x50):
            pair = subopcode & 0x3F
            data_reg = (pair >> 2) & 3
            address_reg = pair & 3
            displacement = _signed(fetch(), width)
            address = (self.a[address_reg] + displacement) & MASK32
            operation = subopcode & 0xF0
            if operation == 0x00:
                self.d[data_reg] = self.memory.read(address, 4)
            elif operation == 0x10:
                self.memory.write(address, 4, self.d[data_reg])
            elif operation == 0x20:
                self.a[data_reg] = self.memory.read(address, 4)
            elif operation == 0x30:
                self.memory.write(address, 4, self.a[data_reg])
            elif operation == 0x40:
                self.d[data_reg] = self.memory.read(address, 1)
            else:
                self.memory.write(address, 1, self.d[data_reg])
            return
        raise CpuFault(f"不支持的立即数或内存指令 0x{subopcode:02X}")

    def _prefix_f1(self) -> None:
        subopcode = self._fetch8()
        pair = subopcode & 0x3F
        source = (pair >> 2) & 7
        target = pair & 3
        operation = subopcode & 0xF0
        if operation == 0x00:
            self._sub(self._reg(source), target)
        elif operation == 0x10:
            self._sub(self._reg(source), target)
        elif operation == 0x20:
            address_reg = (pair >> 2) & 3
            self.a[address_reg] = (self.a[address_reg] - self.d[target]) & MASK32
        elif operation in (0x50, 0x60, 0x70):
            if operation == 0x50:
                left = self.d[target]
                right = self._reg(source)
                result = (left + right) & MASK32
                self.d[target] = result
                self._add_flags(left, right, result)
            elif operation == 0x60:
                left = self.a[target]
                right = self._reg(source)
                result = (left + right) & MASK32
                self.a[target] = result
                self._add_flags(left, right, result)
            else:
                self.a[target] = (self.a[target] + self._reg(source)) & MASK32
        elif operation == 0x90:
            self._compare(self._reg(source), self.d[target])
        elif operation == 0xA0:
            self._compare(self.d[target], self._reg(source))
        elif operation == 0xD0:
            self.d[target] = self._reg(source)
        elif operation == 0xE0:
            self.a[target] = self._reg(source)
        else:
            raise CpuFault(f"不支持的 F1 指令 0x{subopcode:02X}")

    def _prefix_f2(self) -> None:
        subopcode = self._fetch8()
        if subopcode in (0xF0, 0xF4, 0xF8, 0xFC):
            self.sp = self.a[(subopcode >> 2) & 3]
            return
        operation = subopcode & 0xF0
        if operation in (0x00, 0x10, 0x20, 0x40):
            pair = subopcode & 0x3F
            source = (pair >> 2) & 3
            target = pair & 3
            left = self.d[target]
            right = self.d[source]
            if operation == 0x00:
                result = left & right
            elif operation == 0x10:
                result = left | right
            elif operation == 0x20:
                result = left ^ right
            elif operation == 0x40:
                result = (left * right) & MASK32
            else:
                raise CpuFault(f"不支持的 F2 指令 0x{subopcode:02X}")
            self.d[target] = result
            self._set_flags(result)
            return
        raise CpuFault(f"不支持的 F2 指令 0x{subopcode:02X}")

    def _sub(self, right: int, target: int) -> None:
        left = self.d[target]
        result = (left - right) & MASK32
        self.d[target] = result
        self._sub_flags(left, right, result)

    def _call16(self, start: int) -> None:
        displacement = _signed(self._fetch16(), 16)
        self._call(displacement)

    def _call32(self, start: int) -> None:
        displacement = _signed(self._fetch32(), 32)
        self._call(displacement)

    def _call(self, displacement: int) -> None:
        start = self.pc
        mask = self._fetch8()
        self._check_movm_mask(mask)
        immediate = self._fetch8()
        next_pc = self._ip & MASK32
        original_sp = self.sp
        self.memory.write(original_sp, 4, next_pc)
        local_sp = original_sp
        for code in self._save_order(mask):
            local_sp = (local_sp - 4) & MASK32
            self.memory.write(local_sp, 4, self._reg(code))
        self.sp = (original_sp - immediate) & MASK32
        self.mdr = next_pc
        self.pc = (start + displacement) & MASK32
        self._branch_taken = True

    def _ret(self) -> None:
        mask = self._fetch8()
        self._check_movm_mask(mask)
        immediate = self._fetch8()
        self.sp = (self.sp + immediate) & MASK32
        offset = -4
        for code in self._save_order(mask):
            self._set_reg(code, self.memory.read((self.sp + offset) & MASK32, 4))
            offset -= 4
        self.pc = self.memory.read(self.sp, 4)
        self._branch_taken = True

    def _rti(self) -> None:
        self.psw = self.memory.read(self.sp, 2) & 0xFFFF
        self.pc = self.memory.read((self.sp + 4) & MASK32, 4)
        self.sp = (self.sp + 8) & MASK32
        self._branch_taken = True

    def _movm(self, opcode: int) -> None:
        mask = self._fetch8()
        self._check_movm_mask(mask)
        if opcode == 0xCF:
            for code in self._save_order(mask):
                self.sp = (self.sp - 4) & MASK32
                self.memory.write(self.sp, 4, self._reg(code))
            if mask & 0x08:
                for value in (
                    self.d[0],
                    self.d[1],
                    self.a[0],
                    self.a[1],
                    self.mdr,
                    self.lir,
                    self.lar,
                ):
                    self.sp = (self.sp - 4) & MASK32
                    self.memory.write(self.sp, 4, value)
                self.sp = (self.sp - 4) & MASK32
        else:
            if mask & 0x08:
                self.sp = (self.sp + 4) & MASK32
                self.lar = self.memory.read(self.sp, 4)
                self.sp = (self.sp + 4) & MASK32
                self.lir = self.memory.read(self.sp, 4)
                self.sp = (self.sp + 4) & MASK32
                self.mdr = self.memory.read(self.sp, 4)
                self.sp = (self.sp + 4) & MASK32
                self.a[1] = self.memory.read(self.sp, 4)
                self.sp = (self.sp + 4) & MASK32
                self.a[0] = self.memory.read(self.sp, 4)
                self.sp = (self.sp + 4) & MASK32
                self.d[1] = self.memory.read(self.sp, 4)
                self.sp = (self.sp + 4) & MASK32
                self.d[0] = self.memory.read(self.sp, 4)
                self.sp = (self.sp + 4) & MASK32
            for code in self._restore_order(mask):
                self._set_reg(code, self.memory.read(self.sp, 4))
                self.sp = (self.sp + 4) & MASK32

    def _check_movm_mask(self, mask: int) -> None:
        if mask & 0x07:
            raise CpuFault("movm 使用了 AM33 扩展寄存器")

    def _save_order(self, mask: int) -> list[int]:
        order: list[int] = []
        if mask & 0x80:
            order.append(2)
        if mask & 0x40:
            order.append(3)
        if mask & 0x20:
            order.append(6)
        if mask & 0x10:
            order.append(7)
        return order

    def _restore_order(self, mask: int) -> list[int]:
        order: list[int] = []
        if mask & 0x10:
            order.append(7)
        if mask & 0x20:
            order.append(6)
        if mask & 0x40:
            order.append(3)
        if mask & 0x80:
            order.append(2)
        return order
