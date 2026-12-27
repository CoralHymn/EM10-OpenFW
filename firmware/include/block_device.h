#ifndef EM10_BLOCK_DEVICE_H
#define EM10_BLOCK_DEVICE_H

#include <stdint.h>
#include <stddef.h>

typedef enum {
    BLOCK_DEVICE_DISCONNECTED = 0,
    BLOCK_DEVICE_READY,
    BLOCK_DEVICE_BUSY,
    BLOCK_DEVICE_ERROR,
    BLOCK_DEVICE_EVIDENCE_MISSING,
    BLOCK_DEVICE_BLOCKED
} block_device_status;

typedef enum {
    BLOCK_DEVICE_OK = 0,
    BLOCK_DEVICE_INVALID,
    BLOCK_DEVICE_UNSUPPORTED,
    BLOCK_DEVICE_IO_ERROR,
    BLOCK_DEVICE_READ_ONLY,
    BLOCK_DEVICE_OUT_OF_RANGE,
    BLOCK_DEVICE_NO_MEDIA,
    BLOCK_DEVICE_TIMEOUT,
    BLOCK_DEVICE_NOT_READY,
    BLOCK_DEVICE_RESULT_EVIDENCE_MISSING,
    BLOCK_DEVICE_RESULT_BLOCKED
} block_device_result;

typedef struct {
    uint32_t sector_size;
    uint32_t sector_count;
    uint8_t read_only;
    uint8_t removable;
} block_device_caps;

typedef struct block_device block_device;

struct block_device {
    block_device_caps caps;
    void *context;
    block_device_result (*read)(void *context, uint32_t sector,
                                void *buffer, size_t size);
    block_device_result (*write)(void *context, uint32_t sector,
                                 const void *buffer, size_t size);
    block_device_result (*erase)(void *context, uint32_t sector,
                                 size_t sector_count);
    block_device_result (*flush)(void *context);
    block_device_status (*status)(void *context);
};

/* Validate geometry and dispatch byte-counted sector requests without hardware I/O. */
block_device_result block_device_read(block_device *device, uint32_t sector,
                                      void *buffer, size_t size);
block_device_result block_device_write(block_device *device, uint32_t sector,
                                       const void *buffer, size_t size);
block_device_result block_device_erase(block_device *device, uint32_t sector,
                                       size_t sector_count);
block_device_result block_device_flush(block_device *device);
block_device_status block_device_get_status(const block_device *device);

#endif
