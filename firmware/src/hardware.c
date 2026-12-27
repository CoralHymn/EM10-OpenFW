#include "hardware_internal.h"

#define HW_REG_READ 0x01u
#define HW_REG_WRITE 0x02u
#define HW_REG_W1C 0x04u

#define HW_SENSOR_BASE 0x9B000000u
#define HW_ISP_BASE 0x9E000000u
#define HW_AF_BASE 0x9B401000u
#define HW_JPEG_BASE 0x99900000u
#define HW_LENS_BASE 0x9BB00000u
#define HW_NAND_BASE 0x98D00000u

typedef struct {
    uint32_t offset;
    uint8_t access;
    const char *source;
} hw_register_spec_t;

typedef struct {
    hw_driver_id_t driver;
    uint32_t base;
    uint32_t region_size;
    uint32_t capabilities;
    const hw_register_spec_t *registers;
    size_t register_count;
    const char *blocker;
} hw_driver_spec_t;

static const hw_register_spec_t sensor_registers[] = {
    {0x004u, HW_REG_READ | HW_REG_W1C, "31-lens-sensor-mechanics.md 31.2"},
    {0x060u, HW_REG_READ | HW_REG_W1C, "31-lens-sensor-mechanics.md 31.2"},
    {0x008u, HW_REG_READ | HW_REG_WRITE, "31-lens-sensor-mechanics.md 31.2"},
    {0x00Cu, HW_REG_READ | HW_REG_WRITE, "31-lens-sensor-mechanics.md 31.2"},
    {0x010u, HW_REG_READ | HW_REG_WRITE, "31-lens-sensor-mechanics.md 31.2"},
    {0x014u, HW_REG_READ | HW_REG_WRITE, "31-lens-sensor-mechanics.md 31.2"},
    {0x064u, HW_REG_READ | HW_REG_WRITE, "31-lens-sensor-mechanics.md 31.2"},
    {0x068u, HW_REG_READ | HW_REG_WRITE, "31-lens-sensor-mechanics.md 31.2"},
    {0x06Cu, HW_REG_READ | HW_REG_WRITE, "31-lens-sensor-mechanics.md 31.2"},
    {0x070u, HW_REG_READ | HW_REG_WRITE, "31-lens-sensor-mechanics.md 31.2"},
    {0x600u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x604u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x3C8u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x0E0u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x0E4u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x0ECu, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x0F0u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x468u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x46Cu, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x2C8u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x2C4u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x5A0u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x0C4u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x13Cu, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x158u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x15Cu, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x160u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x164u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x168u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x16Cu, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x140u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x144u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x148u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x14Cu, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x150u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x154u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x298u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x29Cu, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x2A0u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"},
    {0x2A4u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.2"}
};

static const hw_register_spec_t isp_registers[] = {
    {0x000u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x004u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x008u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x00Cu, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x010u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x014u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x018u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x01Cu, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x048u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x050u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x058u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x05Cu, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x068u, HW_REG_READ | HW_REG_W1C, "22-isp-engine-registers.md 22.2"},
    {0x06Cu, HW_REG_READ | HW_REG_W1C, "22-isp-engine-registers.md 22.2"},
    {0x070u, HW_REG_READ | HW_REG_W1C, "22-isp-engine-registers.md 22.2"},
    {0x074u, HW_REG_READ | HW_REG_W1C, "22-isp-engine-registers.md 22.2"},
    {0x078u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x07Cu, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x090u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x094u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x098u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x09Cu, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x0A8u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x0ACu, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x0B8u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x0BCu, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x0C8u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x0CCu, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x0D8u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x0DCu, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x0E8u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x0ECu, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x9C20u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0x9C24u, HW_REG_READ | HW_REG_W1C, "22-isp-engine-registers.md 22.2"},
    {0xA020u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.2"},
    {0xA024u, HW_REG_READ | HW_REG_W1C, "22-isp-engine-registers.md 22.2"},
    {0x2700u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.3"},
    {0x2704u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.3"},
    {0x2710u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.3"},
    {0x2580u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.3"},
    {0x258Cu, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.3"},
    {0x2590u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.3"},
    {0x2598u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.3"},
    {0x2540u, HW_REG_READ, "22-isp-engine-registers.md 22.3"}
};

static const hw_register_spec_t af_registers[] = {
    {0x010u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.6"},
    {0x018u, HW_REG_READ | HW_REG_W1C, "31-lens-sensor-mechanics.md 31.6"},
    {0x414u, HW_REG_READ | HW_REG_WRITE, "31-lens-sensor-mechanics.md 31.6"},
    {0x0C0u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.6"},
    {0x0C4u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.6"},
    {0x0C8u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.6"},
    {0x0CCu, HW_REG_READ, "31-lens-sensor-mechanics.md 31.6"},
    {0x0D0u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.6"},
    {0x0D4u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.6"},
    {0x0D8u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.6"},
    {0x0DCu, HW_REG_READ, "31-lens-sensor-mechanics.md 31.6"},
    {0x0E0u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.6"}
};

static const hw_register_spec_t jpeg_registers[] = {
    {0x000u, HW_REG_WRITE, "22-isp-engine-registers.md 22.4"},
    {0x004u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.4"},
    {0x008u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.4"},
    {0x1000u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.4"},
    {0x1004u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.4"},
    {0x1008u, HW_REG_READ | HW_REG_W1C, "22-isp-engine-registers.md 22.4"},
    {0x100Cu, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.4"},
    {0x1014u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.4"},
    {0x1020u, HW_REG_READ, "22-isp-engine-registers.md 22.4"},
    {0x1024u, HW_REG_READ, "22-isp-engine-registers.md 22.4"},
    {0x1028u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.4"},
    {0x102Cu, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.4"},
    {0x1058u, HW_REG_READ, "22-isp-engine-registers.md 22.4"},
    {0x105Cu, HW_REG_READ, "22-isp-engine-registers.md 22.4"},
    {0x1060u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.4"},
    {0x1064u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.4"},
    {0x1068u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.4"},
    {0x1070u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.4"},
    {0x1074u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.4"},
    {0x1078u, HW_REG_READ | HW_REG_WRITE, "22-isp-engine-registers.md 22.4"}
};

static const hw_register_spec_t lens_registers[] = {
    {0x00Cu, HW_REG_READ, "31-lens-sensor-mechanics.md 31.5"},
    {0x038u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.5"},
    {0x044u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.5"},
    {0x050u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.5"},
    {0x158u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.5"},
    {0x168u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.5"},
    {0x16Cu, HW_REG_READ, "31-lens-sensor-mechanics.md 31.5"},
    {0x180u, HW_REG_READ, "31-lens-sensor-mechanics.md 31.5"}
};

static const hw_register_spec_t nand_registers[] = {
    {0x0018u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x0038u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x003Cu, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x004Cu, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x0054u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x0058u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x005Cu, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x0060u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x0064u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x006Cu, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x007Cu, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x0080u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x0084u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x0088u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x008Cu, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x0094u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x00A8u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x0104u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x0108u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x1104u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x1114u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x1124u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x1134u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x1800u, HW_REG_READ, "29-nand-storage-update.md 29.3"},
    {0x1804u, HW_REG_READ, "29-nand-storage-update.md 29.3"}
};

static const hw_driver_spec_t driver_specs[HW_DRIVER_COUNT] = {
    {HW_DRIVER_SD, 0u, 0u, HW_CAP_BLOCK_DEVICE, NULL, 0u,
     "SD controller registers, timing and electrical evidence are missing"},
    {HW_DRIVER_SENSOR, HW_SENSOR_BASE, 0x1000u, HW_CAP_FRAME_INPUT,
     sensor_registers, sizeof(sensor_registers) / sizeof(sensor_registers[0]),
     "sensor model, sensor registers, CFA and frame timing are missing"},
    {HW_DRIVER_ISP, HW_ISP_BASE, 0x10000u, HW_CAP_IMAGE_PIPELINE,
     isp_registers, sizeof(isp_registers) / sizeof(isp_registers[0]),
     "complete ISP pipeline, DMA descriptors and hardware results are missing"},
    {HW_DRIVER_AF, HW_AF_BASE, 0x1000u, HW_CAP_AF_EVALUATOR,
     af_registers, sizeof(af_registers) / sizeof(af_registers[0]),
     "AF metric semantics, thresholds and timing are missing"},
    {HW_DRIVER_JPEG, HW_JPEG_BASE, 0x2000u, HW_CAP_JPEG_STREAM,
     jpeg_registers, sizeof(jpeg_registers) / sizeof(jpeg_registers[0]),
     "complete encoder configuration, DMA and bitstream evidence are missing"},
    {HW_DRIVER_LENS, HW_LENS_BASE, 0x1000u, HW_CAP_ACTUATOR,
     lens_registers, sizeof(lens_registers) / sizeof(lens_registers[0]),
     "lens protocol, pulse units, limits and electrical safety are missing"},
    {HW_DRIVER_USB, 0u, 0u, HW_CAP_USB_DEVICE, NULL, 0u,
     "USB controller registers, descriptors, PHY and timing are missing"},
    {HW_DRIVER_WIFI, 0u, 0u, HW_CAP_WIFI_RADIO, NULL, 0u,
     "Wi-Fi SDIO, firmware loading, calibration and RF evidence are missing"},
    {HW_DRIVER_NAND, HW_NAND_BASE, 0x1800u, HW_CAP_NAND_RAW,
     nand_registers, sizeof(nand_registers) / sizeof(nand_registers[0]),
     "NAND model, Denali manual semantics, ECC and recovery evidence are missing"}
};

static const char *last_error[HW_DRIVER_COUNT];
static hw_register_io_t register_io[HW_DRIVER_COUNT];
static int register_io_bound[HW_DRIVER_COUNT];

static int valid_driver(hw_driver_id_t driver)
{
    return (int)driver >= 0 && (int)driver < (int)HW_DRIVER_COUNT;
}

static const hw_register_spec_t *find_register(const hw_driver_spec_t *spec,
                                               uint32_t offset)
{
    size_t index;

    for (index = 0u; index < spec->register_count; ++index) {
        if (spec->registers[index].offset == offset) {
            return &spec->registers[index];
        }
    }
    return NULL;
}

const char *hw_driver_name(hw_driver_id_t driver)
{
    static const char *const names[HW_DRIVER_COUNT] = {
        "sd", "sensor", "isp", "af", "jpeg", "lens", "usb", "wifi", "nand"
    };

    if (!valid_driver(driver)) {
        return "invalid";
    }
    return names[(int)driver];
}

hw_status_t hw_blocked(hw_driver_id_t driver, const char *detail)
{
    if (valid_driver(driver)) {
        last_error[(int)driver] = detail;
    }
    return HW_ERR_BLOCKED;
}

hw_status_t hw_invalid(const char *detail)
{
    (void)detail;
    return HW_ERR_INVAL;
}

hw_status_t hw_driver_init(hw_driver_id_t driver, const hw_register_io_t *io)
{
    if (!valid_driver(driver)) {
        return HW_ERR_INVAL;
    }
    register_io_bound[(int)driver] = 0;
    if (io != NULL && io->read32 != NULL && io->write32 != NULL) {
        register_io[(int)driver] = *io;
        register_io_bound[(int)driver] = 1;
    }
    last_error[(int)driver] = driver_specs[(int)driver].blocker;
    return HW_ERR_EVIDENCE_MISSING;
}

hw_status_t hw_driver_get_caps(hw_driver_id_t driver, hw_caps_t *caps)
{
    const hw_driver_spec_t *spec;

    if (!valid_driver(driver) || caps == NULL) {
        return HW_ERR_INVAL;
    }
    spec = &driver_specs[(int)driver];
    caps->api_version = HW_API_VERSION;
    caps->capabilities = spec->capabilities;
    caps->max_xfer = 0u;
    caps->alignment = 4u;
    return HW_OK;
}

hw_status_t hw_driver_last_error(hw_driver_id_t driver, const char **detail)
{
    if (!valid_driver(driver) || detail == NULL) {
        return HW_ERR_INVAL;
    }
    *detail = last_error[(int)driver];
    return *detail == NULL ? HW_ERR_STATE : HW_OK;
}

hw_status_t hw_driver_read_reg(hw_driver_id_t driver, uint32_t address,
                               uint32_t *value)
{
    const hw_driver_spec_t *spec;
    const hw_register_spec_t *reg;
    uint32_t offset;
    if (!valid_driver(driver) || value == NULL) {
        return HW_ERR_INVAL;
    }
    spec = &driver_specs[(int)driver];
    if (spec->region_size == 0u || address < spec->base ||
        address >= spec->base + spec->region_size) {
        return hw_blocked(driver, "no evidenced register map for this driver");
    }
    offset = address - spec->base;
    if ((offset & 3u) != 0u) {
        return HW_ERR_INVAL;
    }
    reg = find_register(spec, offset);
    if (reg == NULL || (reg->access & HW_REG_READ) == 0u) {
        return hw_blocked(driver, reg == NULL ? "unknown register offset" :
                                                  "register is write-only in the evidence map");
    }
    if (!register_io_bound[(int)driver]) {
        return hw_blocked(driver, "register IO is not bound");
    }
    *value = register_io[(int)driver].read32(register_io[(int)driver].ctx, address);
    return HW_OK;
}

hw_status_t hw_driver_write_reg(hw_driver_id_t driver, uint32_t address,
                                uint32_t value)
{
    const hw_driver_spec_t *spec;
    const hw_register_spec_t *reg;
    uint32_t offset;

    if (!valid_driver(driver)) {
        return HW_ERR_INVAL;
    }
    spec = &driver_specs[(int)driver];
    if (spec->region_size == 0u || address < spec->base ||
        address >= spec->base + spec->region_size) {
        return hw_blocked(driver, "no evidenced register map for this driver");
    }
    offset = address - spec->base;
    if ((offset & 3u) != 0u) {
        return HW_ERR_INVAL;
    }
    reg = find_register(spec, offset);
    if (reg == NULL || (reg->access & (HW_REG_WRITE | HW_REG_W1C)) == 0u) {
        return hw_blocked(driver, reg == NULL ? "unknown register offset" :
                                                  "register writes are disabled by the safety policy");
    }
    /* 当前没有 drivers 具备 hardware-ready 证据。真实后端只开放已证据化的
     * 诊断读取；所有写入（包括 W1C、mask 和 start）在 L3 前保持禁用。 */
    (void)value;
    return hw_blocked(driver,
                      "real register writes require complete hardware-ready evidence");
}

hw_status_t hw_sensor_read_status(hw_driver_id_t driver,
                                  hw_sensor_status_t *status)
{
    if (driver != HW_DRIVER_SENSOR || status == NULL) {
        return HW_ERR_INVAL;
    }
    return hw_blocked(driver, driver_specs[HW_DRIVER_SENSOR].blocker);
}

hw_status_t hw_isp_submit(hw_driver_id_t driver, const hw_media_job_t *job)
{
    if (driver != HW_DRIVER_ISP || job == NULL) {
        return HW_ERR_INVAL;
    }
    return hw_blocked(driver, driver_specs[HW_DRIVER_ISP].blocker);
}

hw_status_t hw_af_request(hw_driver_id_t driver, uint32_t frame_id)
{
    if (driver != HW_DRIVER_AF) {
        return HW_ERR_INVAL;
    }
    (void)frame_id;
    return hw_blocked(driver, driver_specs[HW_DRIVER_AF].blocker);
}

hw_status_t hw_af_poll(hw_driver_id_t driver, hw_af_result_t *result)
{
    if (driver != HW_DRIVER_AF || result == NULL) {
        return HW_ERR_INVAL;
    }
    return hw_blocked(driver, driver_specs[HW_DRIVER_AF].blocker);
}

hw_status_t hw_jpeg_submit(hw_driver_id_t driver, const hw_media_job_t *job)
{
    if (driver != HW_DRIVER_JPEG || job == NULL) {
        return HW_ERR_INVAL;
    }
    return hw_blocked(driver, driver_specs[HW_DRIVER_JPEG].blocker);
}

hw_status_t hw_jpeg_poll(hw_driver_id_t driver, hw_jpeg_result_t *result)
{
    if (driver != HW_DRIVER_JPEG || result == NULL) {
        return HW_ERR_INVAL;
    }
    return hw_blocked(driver, driver_specs[HW_DRIVER_JPEG].blocker);
}

hw_status_t hw_lens_move(hw_driver_id_t driver, int32_t steps)
{
    if (driver != HW_DRIVER_LENS) {
        return HW_ERR_INVAL;
    }
    (void)steps;
    return hw_blocked(driver, driver_specs[HW_DRIVER_LENS].blocker);
}

hw_status_t hw_lens_stop(hw_driver_id_t driver)
{
    if (driver != HW_DRIVER_LENS) {
        return HW_ERR_INVAL;
    }
    return hw_blocked(driver, driver_specs[HW_DRIVER_LENS].blocker);
}

hw_status_t hw_lens_position(hw_driver_id_t driver, int32_t *position)
{
    if (driver != HW_DRIVER_LENS || position == NULL) {
        return HW_ERR_INVAL;
    }
    return hw_blocked(driver, driver_specs[HW_DRIVER_LENS].blocker);
}
