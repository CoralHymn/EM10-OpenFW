#ifndef EM10_SD_CONTROLLER_H
#define EM10_SD_CONTROLLER_H

#include <stdint.h>

#include "hardware.h"

typedef struct {
    uint32_t sector_size;
    uint64_t sector_count;
    uint8_t read_only;
    uint8_t removable;
} hw_block_caps_t;

hw_status_t hw_sd_open(hw_block_caps_t *caps);
hw_status_t hw_sd_read(uint64_t lba, void *buffer, uint32_t sectors);
hw_status_t hw_sd_write(uint64_t lba, const void *buffer, uint32_t sectors);
hw_status_t hw_sd_flush(void);

#endif
