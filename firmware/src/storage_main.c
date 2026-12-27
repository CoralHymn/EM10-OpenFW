#include "fat32.h"

#include <stddef.h>

static fat32_result count_entry(const fat32_entry *entry, void *context)
{
    uint32_t *count = (uint32_t *)context;

    if (entry == NULL || count == NULL) {
        return FAT32_INVALID;
    }
    ++*count;
    return FAT32_OK;
}

/* Thin storage-profile entry: the platform supplies a block-device backend. */
int storage_main(block_device *device)
{
    fat32_volume volume;
    uint32_t entries = 0u;
    fat32_result result;

    if (device == NULL) {
        return FAT32_NO_MEDIA;
    }
    result = fat32_mount(&volume, device);
    if (result != FAT32_OK) {
        return result;
    }
    result = fat32_enumerate(&volume, count_entry, &entries);
    if (result == FAT32_OK) {
        result = fat32_unmount(&volume);
    }
    (void)entries;
    return result;
}
