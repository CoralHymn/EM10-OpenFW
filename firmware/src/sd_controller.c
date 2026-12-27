#include "hardware_internal.h"
#include "sd_controller.h"

static block_device_result sd_read(void *context, uint32_t sector,
                                   void *buffer, size_t size)
{
    (void)context;
    (void)sector;
    (void)buffer;
    (void)size;
    return BLOCK_DEVICE_RESULT_EVIDENCE_MISSING;
}

static block_device_result sd_write(void *context, uint32_t sector,
                                    const void *buffer, size_t size)
{
    (void)context;
    (void)sector;
    (void)buffer;
    (void)size;
    return BLOCK_DEVICE_RESULT_EVIDENCE_MISSING;
}

static block_device_result sd_erase(void *context, uint32_t sector,
                                   size_t sector_count)
{
    (void)context;
    (void)sector;
    (void)sector_count;
    return BLOCK_DEVICE_RESULT_EVIDENCE_MISSING;
}

static block_device_result sd_flush(void *context)
{
    (void)context;
    return BLOCK_DEVICE_RESULT_EVIDENCE_MISSING;
}

static block_device_status sd_status(void *context)
{
    return ((const sd_controller_context *)context)->evidence;
}

block_device_status sd_controller_evidence(const sd_controller_context *context)
{
    return context != NULL ? context->evidence : BLOCK_DEVICE_EVIDENCE_MISSING;
}

block_device_status sd_controller_init(block_device *device)
{
    static sd_controller_context context = { BLOCK_DEVICE_EVIDENCE_MISSING };

    if (device == NULL) {
        return BLOCK_DEVICE_EVIDENCE_MISSING;
    }
    device->caps.sector_size = 0u;
    device->caps.sector_count = 0u;
    device->caps.read_only = 1u;
    device->caps.removable = 1u;
    device->context = &context;
    device->read = sd_read;
    device->write = sd_write;
    device->erase = sd_erase;
    device->flush = sd_flush;
    device->status = sd_status;
    return BLOCK_DEVICE_EVIDENCE_MISSING;
}

static const char *blocker(void)
{
    return "SD controller registers, timing and electrical evidence are missing";
}

hw_status_t hw_sd_open(hw_block_caps_t *caps)
{
    if (caps == NULL) {
        return HW_ERR_INVAL;
    }
    return hw_blocked(HW_DRIVER_SD, blocker());
}

hw_status_t hw_sd_read(uint64_t lba, void *buffer, uint32_t sectors)
{
    if (buffer == NULL || sectors == 0u) {
        return HW_ERR_INVAL;
    }
    (void)lba;
    return hw_blocked(HW_DRIVER_SD, blocker());
}

hw_status_t hw_sd_write(uint64_t lba, const void *buffer, uint32_t sectors)
{
    if (buffer == NULL || sectors == 0u) {
        return HW_ERR_INVAL;
    }
    (void)lba;
    return hw_blocked(HW_DRIVER_SD, blocker());
}

hw_status_t hw_sd_flush(void)
{
    return hw_blocked(HW_DRIVER_SD, blocker());
}
