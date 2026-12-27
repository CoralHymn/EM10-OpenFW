#include "capture.h"

#define CAPTURE_FNV_OFFSET 0x811C9DC5u
#define CAPTURE_FNV_PRIME 0x01000193u

static void clear_bytes(uint8_t *buffer, size_t size)
{
    size_t i;
    for (i = 0u; i < size; ++i) {
        buffer[i] = 0u;
    }
}

void capture_metadata_init(capture_metadata *metadata, capture_format format,
                           uint32_t width, uint32_t height, uint32_t stride)
{
    if (metadata == NULL) {
        return;
    }
    clear_bytes((uint8_t *)metadata, sizeof(*metadata));
    metadata->version = CAPTURE_METADATA_VERSION;
    metadata->format = format;
    metadata->width = width;
    metadata->height = height;
    metadata->stride = stride;
}

int capture_metadata_valid(const capture_metadata *metadata)
{
    uint64_t required;

    if (metadata == NULL || metadata->version != CAPTURE_METADATA_VERSION ||
        (uint32_t)metadata->format < (uint32_t)CAPTURE_FORMAT_NONE ||
        (uint32_t)metadata->format > (uint32_t)CAPTURE_FORMAT_RAW_UNPACKED) {
        return 0;
    }
    if (metadata->format == CAPTURE_FORMAT_NONE) {
        return 1;
    }
    if (metadata->width == 0u || metadata->height == 0u ||
        metadata->stride < metadata->width) {
        return 0;
    }
    required = (uint64_t)metadata->stride * metadata->height;
    return required <= UINT32_MAX && metadata->data_size <= required;
}

void capture_digest_init(capture_digest *digest)
{
    if (digest != NULL) {
        digest->hash = CAPTURE_FNV_OFFSET;
        digest->size = 0u;
    }
}

void capture_digest_update(capture_digest *digest, const void *data, size_t size)
{
    const uint8_t *bytes = (const uint8_t *)data;
    size_t i;

    if (digest == NULL || (data == NULL && size != 0u) ||
        digest->size > UINT32_MAX - size) {
        return;
    }
    for (i = 0u; i < size; ++i) {
        digest->hash ^= bytes[i];
        digest->hash *= CAPTURE_FNV_PRIME;
    }
    digest->size += (uint32_t)size;
}

uint32_t capture_digest_final(const capture_digest *digest)
{
    return digest != NULL ? digest->hash : 0u;
}
