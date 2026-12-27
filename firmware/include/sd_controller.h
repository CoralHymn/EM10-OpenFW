#ifndef EM10_SD_CONTROLLER_H
#define EM10_SD_CONTROLLER_H

#include "block_device.h"

typedef struct {
    block_device_status evidence;
} sd_controller_context;

/* No register transport is available: initialization never probes hardware. */
block_device_status sd_controller_init(block_device *device);
block_device_status sd_controller_evidence(const sd_controller_context *context);

#endif
