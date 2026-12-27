#include "block_device.h"

static int valid_geometry(const block_device *device)
{
    return device != NULL && device->caps.sector_size != 0u &&
           (device->caps.sector_size & (device->caps.sector_size - 1u)) == 0u &&
           device->caps.sector_count != 0u;
}

block_device_result block_device_read(block_device *device, uint32_t sector,
                                      void *buffer, size_t size)
{
    uint64_t end;
    block_device_status state;

    if (device == NULL) {
        return BLOCK_DEVICE_INVALID;
    }
    state = block_device_get_status(device);
    if (state == BLOCK_DEVICE_EVIDENCE_MISSING ||
        state == BLOCK_DEVICE_BLOCKED) {
        return state == BLOCK_DEVICE_EVIDENCE_MISSING
            ? BLOCK_DEVICE_RESULT_EVIDENCE_MISSING : BLOCK_DEVICE_RESULT_BLOCKED;
    }
    if (!valid_geometry(device)) {
        return BLOCK_DEVICE_INVALID;
    }
    if (buffer == NULL || size == 0u || size % device->caps.sector_size != 0u) {
        return BLOCK_DEVICE_INVALID;
    }
    end = (uint64_t)sector + size / device->caps.sector_size;
    if (end > device->caps.sector_count) {
        return BLOCK_DEVICE_OUT_OF_RANGE;
    }
    if (state != BLOCK_DEVICE_READY) {
        return BLOCK_DEVICE_NOT_READY;
    }
    if (device->read == NULL) {
        return BLOCK_DEVICE_UNSUPPORTED;
    }
    return device->read(device->context, sector, buffer, size);
}

block_device_result block_device_write(block_device *device, uint32_t sector,
                                       const void *buffer, size_t size)
{
    uint64_t end;
    block_device_status state;

    if (device == NULL) {
        return BLOCK_DEVICE_INVALID;
    }
    state = block_device_get_status(device);
    if (state == BLOCK_DEVICE_EVIDENCE_MISSING ||
        state == BLOCK_DEVICE_BLOCKED) {
        return state == BLOCK_DEVICE_EVIDENCE_MISSING
            ? BLOCK_DEVICE_RESULT_EVIDENCE_MISSING : BLOCK_DEVICE_RESULT_BLOCKED;
    }
    if (!valid_geometry(device)) {
        return BLOCK_DEVICE_INVALID;
    }
    if (device->caps.read_only) {
        return BLOCK_DEVICE_READ_ONLY;
    }
    if (buffer == NULL || size == 0u || size % device->caps.sector_size != 0u) {
        return BLOCK_DEVICE_INVALID;
    }
    end = (uint64_t)sector + size / device->caps.sector_size;
    if (end > device->caps.sector_count) {
        return BLOCK_DEVICE_OUT_OF_RANGE;
    }
    if (state != BLOCK_DEVICE_READY) {
        return BLOCK_DEVICE_NOT_READY;
    }
    if (device->write == NULL) {
        return BLOCK_DEVICE_UNSUPPORTED;
    }
    return device->write(device->context, sector, buffer, size);
}

block_device_result block_device_erase(block_device *device, uint32_t sector,
                                       size_t sector_count)
{
    uint64_t end;
    block_device_status state;

    if (device == NULL) {
        return BLOCK_DEVICE_INVALID;
    }
    state = block_device_get_status(device);
    if (state == BLOCK_DEVICE_EVIDENCE_MISSING ||
        state == BLOCK_DEVICE_BLOCKED) {
        return state == BLOCK_DEVICE_EVIDENCE_MISSING
            ? BLOCK_DEVICE_RESULT_EVIDENCE_MISSING : BLOCK_DEVICE_RESULT_BLOCKED;
    }
    if (!valid_geometry(device)) {
        return BLOCK_DEVICE_INVALID;
    }
    if (device->caps.read_only) {
        return BLOCK_DEVICE_READ_ONLY;
    }
    if (sector_count == 0u) {
        return BLOCK_DEVICE_INVALID;
    }
    end = (uint64_t)sector + sector_count;
    if (end > device->caps.sector_count) {
        return BLOCK_DEVICE_OUT_OF_RANGE;
    }
    if (state != BLOCK_DEVICE_READY) {
        return BLOCK_DEVICE_NOT_READY;
    }
    if (device->erase == NULL) {
        return BLOCK_DEVICE_UNSUPPORTED;
    }
    return device->erase(device->context, sector, sector_count);
}

block_device_result block_device_flush(block_device *device)
{
    block_device_status state;

    if (device == NULL) {
        return BLOCK_DEVICE_INVALID;
    }
    state = block_device_get_status(device);
    if (state == BLOCK_DEVICE_EVIDENCE_MISSING ||
        state == BLOCK_DEVICE_BLOCKED) {
        return state == BLOCK_DEVICE_EVIDENCE_MISSING
            ? BLOCK_DEVICE_RESULT_EVIDENCE_MISSING : BLOCK_DEVICE_RESULT_BLOCKED;
    }
    if (!valid_geometry(device)) {
        return BLOCK_DEVICE_INVALID;
    }
    if (state != BLOCK_DEVICE_READY) {
        return BLOCK_DEVICE_NOT_READY;
    }
    if (device->flush == NULL) {
        return BLOCK_DEVICE_UNSUPPORTED;
    }
    return device->flush(device->context);
}

block_device_status block_device_get_status(const block_device *device)
{
    if (device == NULL) {
        return BLOCK_DEVICE_DISCONNECTED;
    }
    if (device->status != NULL) {
        return device->status(device->context);
    }
    return BLOCK_DEVICE_READY;
}
