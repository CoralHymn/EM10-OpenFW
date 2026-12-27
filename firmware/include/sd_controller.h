#ifndef EM10_SD_CONTROLLER_H
#define EM10_SD_CONTROLLER_H

#include <stdint.h>

#include "block_device.h"
#include "hardware.h"

typedef struct {
    block_device_status evidence;
} sd_controller_context;

typedef struct {
    uint32_t sector_size;
    uint64_t sector_count;
    uint8_t read_only;
    uint8_t removable;
} hw_block_caps_t;

/* No register transport is available: initialization never probes hardware. */
block_device_status sd_controller_init(block_device *device);
block_device_status sd_controller_evidence(const sd_controller_context *context);

hw_status_t hw_sd_open(hw_block_caps_t *caps);
hw_status_t hw_sd_read(uint64_t lba, void *buffer, uint32_t sectors);
hw_status_t hw_sd_write(uint64_t lba, const void *buffer, uint32_t sectors);
hw_status_t hw_sd_flush(void);

#endif
