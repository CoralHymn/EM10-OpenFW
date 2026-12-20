# 验证

## 单元测试

```bash
python tools/test.py
```

覆盖内容：

- EMFW/1 正常解析、CRC、截断、越界、重叠和错误入口
- ELF32 文件头、可加载段和错误目标
- 内存别名、未对齐访问、只读区域和 MMIO
- MN103S 立即数、内存、算术、条件跳转、调用返回和栈帧
- 模拟器 UART 输出、停机和指令预算

## 固件联调

```bash
python tools/build.py
python emulator/em10emu.py build/firmware.efw --max-instructions 200000
```

预期输出：

```text
EM10-OpenFW 0.0.1-dev
protocol EMFW/1
selftest OK
timer OK
halt
```

预期结果：

- 模拟器正常停机
- 输出以 `halt` 结束
- 指令数低于 200000
- 镜像通过 EMFW/1 全部校验

## 阴性对照

- 修改镜像任意字节必须触发 CRC32 失败
- 使用未对齐字访问必须触发内存错误
- 使用未知指令或 AM33 扩展寄存器必须触发 CPU 错误
- 超出指令预算必须返回未停机

## 发布门槛

```bash
python tools/verify.py
python tools/audit.py --tag v0.0.1-dev
python tools/release.py --tag v0.0.1-dev
```

- 联调输出必须与预期逐字节一致
- ISA 审计必须通过
- 仓库不得包含二进制产物、原厂镜像文件名或受限目录
- 构建摘要必须与镜像实际摘要一致
- 发布前工作区必须干净

## 限制

模拟器通过不证明实机启动、显示、存储或外设时序。0.0.1-dev 的验证范围仅为开发模拟器和开放固件之间的加载与执行协议。
