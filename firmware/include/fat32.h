#ifndef EM10_FAT32_H
#define EM10_FAT32_H

#include <stdint.h>
#include <stddef.h>

#include "block_device.h"

#define FAT32_SHORT_NAME_LENGTH 11u
#define FAT32_DIRECTORY_END 0x00u
#define FAT32_DELETED 0xE5u

typedef enum {
    FAT32_OK = 0,
    FAT32_INVALID,
    FAT32_UNSUPPORTED,
    FAT32_IO_ERROR,
    FAT32_READ_ONLY,
    FAT32_OUT_OF_RANGE,
    FAT32_NO_MEDIA,
    FAT32_BUSY,
    FAT32_NO_ENTRY,
    FAT32_NAME_INVALID,
    FAT32_NO_SPACE,
    FAT32_BAD_CLUSTER,
    FAT32_EVIDENCE_MISSING,
    FAT32_BLOCKED
} fat32_result;

typedef struct {
    uint16_t bytes_per_sector;
    uint8_t sectors_per_cluster;
    uint16_t reserved_sectors;
    uint8_t fat_count;
    uint32_t sectors_per_fat;
    uint32_t root_cluster;
    uint32_t total_sectors;
    uint32_t total_clusters;
    uint32_t data_sector;
} fat32_geometry;

typedef struct {
    block_device *device;
    fat32_geometry geometry;
    uint8_t mounted;
} fat32_volume;

typedef struct {
    char name[FAT32_SHORT_NAME_LENGTH + 1u];
    uint8_t attributes;
    uint32_t first_cluster;
    uint32_t size;
} fat32_entry;

typedef struct {
    fat32_volume *volume;
    char name[FAT32_SHORT_NAME_LENGTH + 1u];
    uint32_t first_cluster;
    uint32_t size;
    uint32_t position;
    uint32_t directory_sector;
    uint16_t directory_offset;
    uint8_t readable;
    uint8_t writable;
    uint8_t created;
    uint32_t old_cluster;
} fat32_file;

typedef fat32_result (*fat32_visit_fn)(const fat32_entry *entry, void *context);

/* Mount validates the BPB and FAT32 geometry; it performs no write operations. */
fat32_result fat32_mount(fat32_volume *volume, block_device *device);
fat32_result fat32_unmount(fat32_volume *volume);
int fat32_is_mounted(const fat32_volume *volume);

fat32_result fat32_read_cluster(fat32_volume *volume, uint32_t cluster,
                                void *buffer, size_t size);
fat32_result fat32_write_cluster(fat32_volume *volume, uint32_t cluster,
                                 const void *buffer, size_t size);
fat32_result fat32_chain_length(const fat32_volume *volume, uint32_t cluster,
                                uint32_t *length);

/* Names are 8.3 short names, space padded to eleven bytes. No long-name parser. */
fat32_result fat32_open(fat32_volume *volume, const char *name,
                        fat32_file *file, uint8_t create);
size_t fat32_read(fat32_file *file, void *buffer, size_t size);
size_t fat32_write(fat32_file *file, const void *buffer, size_t size);
fat32_result fat32_close(fat32_file *file);

/* Visits root-directory short-name entries, including volume labels. */
fat32_result fat32_enumerate(fat32_volume *volume, fat32_visit_fn visit,
                             void *context);

#endif
