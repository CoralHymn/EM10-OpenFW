#ifndef EM10_CAPTURE_H
#define EM10_CAPTURE_H

#include <stddef.h>
#include <stdint.h>

#define CAPTURE_METADATA_VERSION 1u
#define CAPTURE_METADATA_SIZE 56u
#define CAPTURE_DIGEST_SIZE 8u

typedef enum {
    CAPTURE_FORMAT_NONE = 0,
    CAPTURE_FORMAT_JPEG,
    CAPTURE_FORMAT_RAW_PACKED,
    CAPTURE_FORMAT_RAW_UNPACKED
} capture_format;

typedef struct {
    uint32_t version;
    uint32_t width;
    uint32_t height;
    uint32_t stride;
    uint32_t data_size;
    uint32_t frame_index;
    uint32_t timestamp;
    capture_format format;
    uint32_t digest;
    uint32_t flags;
    uint32_t reserved[4];
} capture_metadata;

typedef struct {
    uint32_t hash;
    uint32_t size;
} capture_digest;

typedef char capture_metadata_size_check[
    sizeof(capture_metadata) == CAPTURE_METADATA_SIZE ? 1 : -1];
typedef char capture_digest_size_check[
    sizeof(capture_digest) == CAPTURE_DIGEST_SIZE ? 1 : -1];

void capture_metadata_init(capture_metadata *metadata, capture_format format,
                           uint32_t width, uint32_t height, uint32_t stride);
int capture_metadata_valid(const capture_metadata *metadata);
void capture_digest_init(capture_digest *digest);
void capture_digest_update(capture_digest *digest, const void *data, size_t size);
uint32_t capture_digest_final(const capture_digest *digest);

#endif
