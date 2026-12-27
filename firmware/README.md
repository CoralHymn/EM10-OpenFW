# 固件源码

本目录包含开放固件源码。

- `src/start.S`：所有 profile 共用的复位入口、data 复制和 BSS 初始化
- `src/main.c`：profile 入口分派
- `src/boot.c`：复位原因、内存自检和启动日志
- `src/camera_main.c`：相机预览、按键、拍摄和回放固件逻辑
- `src/interrupt_main.c`：Timer1 周期中断固件逻辑
- `src/interrupt_vectors.S`：level 1 向量、ISR 现场保存和 PSW 开关
- `src/storage_main.c`：块设备、FAT32、文本和拍摄模块的 storage profile 边界
- `src/hardware_main.c`：真实驱动后端 blocked 行为验证
- `src/link.ld`：最小固件 profile 段布局
- `src/link-camera.ld`：camera profile 段布局
- `src/link-storage.ld`：storage 和 hardware profile 段布局
- `src/link-interrupt.ld`：中断 profile 段布局和固定向量地址
- `Makefile`：交叉编译与 profile 选择

```bash
python tools/build.py
python tools/build.py --profile camera
python tools/build.py --profile interrupt
python tools/build.py --profile boot
python tools/build.py --profile storage
python tools/build.py --profile hardware
```

已启用 profile 的版本均为 `0.1.0-dev`。固件通过 `EMFW/1` 协议加载，不包含原厂字节或资源。启动代码将 `firmware_main` 的返回值写入项目自定义结果寄存器 `0x8044`，模拟器据此区分正常停机与固件错误停机。相机控制块是项目自定义开发 ABI，不是原厂寄存器接口。真实硬件驱动在缺少证据时返回 `evidence-missing` 或 `blocked`。
