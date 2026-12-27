# 相机运行模拟

`0.0.2-dev` 相机 profile 在 MN103S 固件与开发相机设备之间建立一条可重复的运行链：按键事件进入固件，固件配置预览和拍摄，设备模型推进对焦、曝光、采集与回放，DCON 合成可见帧并导出 PNG。

该能力只面向开发模拟器，不用于实机刷写，也不声称复现原厂图像科学或外设时序。

## 运行

```bash
python tools/camera_demo.py
```

该命令会交叉编译相机固件、运行默认场景、验证状态转换，并生成：

```text
build/camera/preview.png
build/camera/focus.png
build/camera/capture.png
build/camera/playback.png
build/camera/simulation.json
build/camera/manifest.json
```

也可以直接运行模拟器：

```bash
python tools/build.py --profile camera
python emulator/em10emu.py build/firmware-camera.efw --camera --frames-dir build/camera-cli --json
```

## 设备模型

| 区域 | 地址 | 模型 |
|---|---|---|
| DCON | `0x9C000000` | picture plane、OSD0、frame/vsync 状态 |
| Sensor FE | `0x9B000000` | VD 状态、行计数、帧长度 |
| 相机控制块 | `0x9F000000` | 项目自定义开发 ABI，不是原厂寄存器兼容接口 |

相机控制块的主要寄存器：

| 偏移 | 名称 | 用途 |
|---|---|---|
| `0x00` | `CONTROL` | `ENABLE`、`PREVIEW`、`CAPTURE`、`PLAYBACK`、`STOP` |
| `0x04` | `STATUS` | ready、preview、focusing、capturing、playback、error |
| `0x08/0x0C` | `KEY_STATUS/KEY_CODE` | 按键队列状态和键码 |
| `0x10/0x14` | `FRAME_COUNT/CAPTURE_COUNT` | 显示帧和拍摄计数 |
| `0x20/0x24` | `EXPOSURE/FOCUS` | 合成曝光与对比度/焦点参数 |
| `0x28` | `SCENE` | 三个确定性合成场景 |
| `0x2C/0x30` | `FRAME_HASH/LAST_CAPTURE_HASH` | 当前帧和最近拍摄 CRC32 |
| `0x48/0x4C` | `FOCUS_STATUS/CAPTURE_STATUS` | 对焦与拍摄状态 |
| `0x70` | `DEBUG` | 固件完成 OSD 绘制后置 1 |

键码：`1` 快门、`2` 回放、`3` OK、`4` 电源。按键按周期进入 FIFO，不会覆盖尚未处理的事件。

## 默认场景

| 周期 | 事件 | 预期行为 |
|---:|---|---|
| 700000 | 快门 | 进入对焦、采集、回放 |
| 1000000 | 回放 | 返回实时预览 |
| 1300000 | 快门 | 第二次拍摄 |
| 1600000 | 电源 | 关闭相机并停机 |

自定义场景示例：

```json
{
  "name": "night-scene",
  "scene": 3,
  "exposure": 70,
  "focus": 80,
  "frame_interval": 50000,
  "focus_cycles": 60000,
  "capture_cycles": 120000,
  "events": [
    {"cycle": 800000, "key": "shutter"},
    {"cycle": 1400000, "key": "power"}
  ]
}
```

```bash
python tools/camera_demo.py --scenario camera-scenario.json
```

仓库内置默认场景：[`emulator/scenarios/camera-demo.json`](../emulator/scenarios/camera-demo.json)。

## 图像与状态

- 显示输出为 `720×480` RGB24 PNG。
- picture plane 使用 `Y0 Cb Y1 Cr`，pitch 1600 字节。
- OSD 使用 8-bit indexed 格式，stride 896 字节，有效索引 7 位。
- 合成场景包含天空、地面、山体、太阳和移动主体。
- 曝光改变亮度；焦点参数改变对比度，用于演示 AF 收敛前后的可观察差异。
- 拍摄帧不包含 OSD，回放帧保留当前 OSD。

## 屏幕文本与拍摄文件

相机控制块保留原有的预览、对焦、拍摄和回放状态机。主机侧可通过 `CameraDevice.draw_text()` 使用项目自制 5×7 字体绘制 OSD；预览和回放帧包含文本，拍摄帧不包含 OSD。

挂接 `CaptureStorage` 后，每次成功拍摄会生成 `IMG_0001.EMC` 等 `EMCP/1` 文件，写入 FAT32 并立即读回验证 SHA-256。空间不足或写入失败时，相机进入错误状态且不增加拍摄计数。默认场景不挂接存储，行为与原有相机测试一致。

存储链和控制器证据边界见[存储、文本与拍摄文件](storage.md)。

## 证据边界

DCON、FE、Timer/GPIO 的地址和状态语义来自项目逆向资料，证据强度为中。传感器像素、CFA、RAW DMA、AF 指标、JPEG 编码、镜头马达和机械快门均为合成模型。SD/FAT32、项目字体和 `EMCP/1` 是开放软件模型，不代表原厂文件格式或真实控制器行为。当前模型不证明实机时钟、cache/DMA 一致性、色彩、曝光、AF、热行为或镜头物理动作。
