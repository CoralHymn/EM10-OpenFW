#ifndef EM10_HARDWARE_H
#define EM10_HARDWARE_H

#include <stddef.h>
#include <stdint.h>

#define HW_API_VERSION 0x00010000u

/* 开放驱动状态。负值保留给统一 HAL 错误码。 */
typedef enum {
    HW_OK = 0,
    HW_ERR_UNSUPPORTED = -1,
    HW_ERR_INVAL = -2,
    HW_ERR_BUSY = -3,
    HW_ERR_TIMEOUT = -4,
    HW_ERR_IO = -5,
    HW_ERR_NOMEM = -6,
    HW_ERR_NOMEDIA = -7,
    HW_ERR_CRC = -8,
    HW_ERR_STATE = -9,
    HW_ERR_EVIDENCE_MISSING = -10,
    HW_ERR_BLOCKED = -11
} hw_status_t;

typedef enum {
    HW_DRIVER_SD = 0,
    HW_DRIVER_SENSOR,
    HW_DRIVER_ISP,
    HW_DRIVER_AF,
    HW_DRIVER_JPEG,
    HW_DRIVER_LENS,
    HW_DRIVER_USB,
    HW_DRIVER_WIFI,
    HW_DRIVER_NAND,
    HW_DRIVER_COUNT
} hw_driver_id_t;

#define HW_CAP_BLOCK_DEVICE 0x00000001u
#define HW_CAP_FRAME_INPUT 0x00000002u
#define HW_CAP_IMAGE_PIPELINE 0x00000004u
#define HW_CAP_AF_EVALUATOR 0x00000008u
#define HW_CAP_JPEG_STREAM 0x00000010u
#define HW_CAP_ACTUATOR 0x00000020u
#define HW_CAP_USB_DEVICE 0x00000040u
#define HW_CAP_WIFI_RADIO 0x00000080u
#define HW_CAP_NAND_RAW 0x00000100u

typedef struct {
    uint32_t api_version;
    uint32_t capabilities;
    uint32_t max_xfer;
    uint32_t alignment;
} hw_caps_t;

/* 地址为绝对地址。实现必须拒绝未登记寄存器，不得回退到直接 MMIO。 */
typedef struct {
    void *ctx;
    uint32_t (*read32)(void *ctx, uint32_t address);
    hw_status_t (*write32)(void *ctx, uint32_t address, uint32_t value);
} hw_register_io_t;

typedef enum {
    HW_FMT_RAW12_PACKED = 0x0107,
    HW_FMT_YUV422 = 0x0302,
    HW_FMT_Y8 = 0x0304,
    HW_FMT_JPEG = 0x0400
} hw_media_format_t;

typedef struct {
    void *addr;
    uint32_t phys;
    uint32_t size;
    uint32_t width;
    uint32_t height;
    uint32_t pitch;
    hw_media_format_t format;
    uint32_t frame_id;
    uint64_t timestamp_us;
} hw_buffer_t;

typedef struct {
    hw_buffer_t input;
    hw_buffer_t output;
    uint32_t operation;
    uint32_t quality;
    uint32_t generation;
} hw_media_job_t;

typedef struct {
    uint32_t state;
    uint32_t frame_id;
    uint32_t status0;
    uint32_t status1;
} hw_sensor_status_t;

typedef struct {
    uint32_t score;
    uint32_t state;
    uint32_t frame_id;
} hw_af_result_t;

typedef struct {
    uint32_t produced_bytes;
    uint32_t event;
    uint32_t state;
} hw_jpeg_result_t;

const char *hw_driver_name(hw_driver_id_t driver);
/* 当前真实驱动均返回 evidence-missing。传入的 IO 仅用于已证据化的诊断
 * 读取，必须比 driver 存活更久；真实写入始终被安全策略拒绝。 */
hw_status_t hw_driver_init(hw_driver_id_t driver, const hw_register_io_t *io);
hw_status_t hw_driver_get_caps(hw_driver_id_t driver, hw_caps_t *caps);
hw_status_t hw_driver_last_error(hw_driver_id_t driver, const char **detail);
hw_status_t hw_driver_read_reg(hw_driver_id_t driver, uint32_t address, uint32_t *value);
hw_status_t hw_driver_write_reg(hw_driver_id_t driver, uint32_t address, uint32_t value);

hw_status_t hw_sensor_read_status(hw_driver_id_t driver, hw_sensor_status_t *status);
hw_status_t hw_isp_submit(hw_driver_id_t driver, const hw_media_job_t *job);
hw_status_t hw_af_request(hw_driver_id_t driver, uint32_t frame_id);
hw_status_t hw_af_poll(hw_driver_id_t driver, hw_af_result_t *result);
hw_status_t hw_jpeg_submit(hw_driver_id_t driver, const hw_media_job_t *job);
hw_status_t hw_jpeg_poll(hw_driver_id_t driver, hw_jpeg_result_t *result);

/* 真实镜头输出默认禁用；即使是模拟调用也不得把 steps 解释为硬件脉冲。 */
hw_status_t hw_lens_move(hw_driver_id_t driver, int32_t steps);
hw_status_t hw_lens_stop(hw_driver_id_t driver);
hw_status_t hw_lens_position(hw_driver_id_t driver, int32_t *position);

#endif
