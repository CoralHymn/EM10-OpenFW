# 存储、文本与拍摄文件

`0.1.0-dev` 的存储链分为抽象块设备、确定性 SD 模型、FAT32、拍摄容器和相机 OSD 文本。所有实现只面向开发模拟器，不包含真实 SD 控制器时序或电气行为。

## 存储链

```text
CameraDevice
  → CaptureStorage / EMCP/1
  → Fat32Volume
  → BlockDevice
  → SDCard 或 InMemoryBlockDevice
```

- `protocol/block_device.py` 定义扇区几何、读写、擦除、flush、状态和故障注入。
- `emulator/em10/sd.py` 增加初始化、写保护、坏卡、坏块、热插拔和掉电状态。
- `protocol/fat32.py` 提供镜像格式化、挂载、目录、短/长文件名、文件读写、重命名、删除和读回。
- `protocol/capture.py` 定义 `EMCP/1` 拍摄容器，包含版本、尺寸、像素格式、元数据、载荷和 SHA-256。
- `emulator/em10/storage.py` 在 FAT32 上保存拍摄，并在返回成功前重新读取、解析和比较摘要。

文件操作通过 `Fat32Volume` 的同一锁串行化。空间不足、只读、损坏和写失败会返回明确异常；拍摄存储失败时相机进入错误状态，不增加拍摄计数。

## 屏幕文本

`emulator/em10/text.py` 和 `firmware/src/text.c` 使用项目自制的 5×7 ASCII 字体。文本渲染为 indexed-8 像素，支持缩放、换行、裁剪和不支持字符的 replacement 字形。相机通过 `CameraDevice.draw_text()` 把文本写入 OSD；预览和回放包含 OSD，拍摄载荷不包含 OSD。

## 控制器边界

真实 SD 控制器缺少寄存器映射、时钟、时序、电气和受控实机证据。`firmware/src/sd_controller.c` 只提供接口，初始化返回 `BLOCK_DEVICE_EVIDENCE_MISSING`，不访问任何真实寄存器。该能力保持 `blocked`，模拟器测试不能替代实机验证。

## 验证

```bash
python -m unittest tests.test_block_device tests.test_sd tests.test_fat32
python -m unittest tests.test_text tests.test_capture tests.test_camera_storage
python tools/test.py
```

测试覆盖读写与摘要、只读、越界、坏块、掉电、满盘、FAT32 损坏、长短文件名、拍摄容器损坏、文本确定性以及相机拍摄落盘读回。
