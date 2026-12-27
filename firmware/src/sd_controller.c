#include "hardware_internal.h"
#include "sd_controller.h"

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
