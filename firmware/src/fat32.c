#include "fat32.h"

#include <stddef.h>
#include <stdint.h>

#define FAT32_EOC 0x0FFFFFF8u
#define FAT32_BAD 0x0FFFFFF7u
#define FAT32_MAX_CLUSTERS 0x0FFFFFF5u
#define FAT32_ATTR_VOLUME 0x08u
#define FAT32_ATTR_DIRECTORY 0x10u
#define FAT32_ATTR_LONG_NAME 0x0Fu

static uint16_t read_u16(const uint8_t *p)
{
    return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8));
}

static uint32_t read_u32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void write_u16(uint8_t *p, uint16_t value)
{
    p[0] = (uint8_t)value;
    p[1] = (uint8_t)(value >> 8);
}

static void write_u32(uint8_t *p, uint32_t value)
{
    p[0] = (uint8_t)value;
    p[1] = (uint8_t)(value >> 8);
    p[2] = (uint8_t)(value >> 16);
    p[3] = (uint8_t)(value >> 24);
}

static void copy_bytes(uint8_t *to, const uint8_t *from, size_t size)
{
    size_t i;
    for (i = 0u; i < size; ++i) {
        to[i] = from[i];
    }
}

static uint32_t cluster_size(const fat32_volume *volume)
{
    return (uint32_t)volume->geometry.bytes_per_sector *
           volume->geometry.sectors_per_cluster;
}

static int valid_cluster(const fat32_volume *volume, uint32_t cluster)
{
    return cluster >= 2u && cluster < volume->geometry.total_clusters + 2u;
}

static fat32_result translate(block_device_result result)
{
    switch (result) {
    case BLOCK_DEVICE_OK: return FAT32_OK;
    case BLOCK_DEVICE_INVALID: return FAT32_INVALID;
    case BLOCK_DEVICE_UNSUPPORTED: return FAT32_UNSUPPORTED;
    case BLOCK_DEVICE_READ_ONLY: return FAT32_READ_ONLY;
    case BLOCK_DEVICE_OUT_OF_RANGE: return FAT32_OUT_OF_RANGE;
    case BLOCK_DEVICE_NO_MEDIA: return FAT32_NO_MEDIA;
    case BLOCK_DEVICE_RESULT_EVIDENCE_MISSING: return FAT32_EVIDENCE_MISSING;
    case BLOCK_DEVICE_RESULT_BLOCKED: return FAT32_BLOCKED;
    default: return FAT32_IO_ERROR;
    }
}

static fat32_result read_sectors(fat32_volume *volume, uint32_t sector,
                                 uint32_t count, uint8_t *buffer)
{
    return translate(block_device_read(volume->device, sector, buffer,
        (size_t)count * volume->geometry.bytes_per_sector));
}

static fat32_result fat_entry(fat32_volume *volume, uint32_t cluster,
                              uint32_t *value, uint8_t write);

static fat32_result media_result(block_device *device)
{
    block_device_status state = block_device_get_status(device);
    if (state == BLOCK_DEVICE_EVIDENCE_MISSING) {
        return FAT32_EVIDENCE_MISSING;
    }
    if (state == BLOCK_DEVICE_BLOCKED) {
        return FAT32_BLOCKED;
    }
    return FAT32_OK;
}

fat32_result fat32_mount(fat32_volume *volume, block_device *device)
{
    uint8_t boot[4096];
    uint16_t total16;
    uint16_t flags;
    uint32_t total;
    uint32_t reserved;
    uint32_t fat_count;
    uint32_t fat_size;
    uint32_t overhead;
    uint32_t clusters;
    fat32_result result;

    if (volume == NULL || device == NULL) {
        return FAT32_INVALID;
    }
    volume->device = NULL;
    volume->mounted = 0u;
    result = media_result(device);
    if (result != FAT32_OK) {
        return result;
    }
    if (device->caps.sector_size < 512u || device->caps.sector_size > 4096u ||
        (device->caps.sector_size & (device->caps.sector_size - 1u)) != 0u ||
        device->caps.sector_count == 0u) {
        return FAT32_UNSUPPORTED;
    }
    result = translate(block_device_read(device, 0u, boot,
                                          device->caps.sector_size));
    if (result != FAT32_OK) {
        return result;
    }
    if ((boot[0] != 0xEBu && boot[0] != 0xE9u) ||
        read_u16(boot + 11u) != device->caps.sector_size ||
        boot[13u] == 0u || (boot[13u] & (boot[13u] - 1u)) != 0u ||
        boot[13u] > 128u || read_u16(boot + 14u) == 0u ||
        boot[16u] == 0u || read_u16(boot + 17u) != 0u ||
        read_u16(boot + 22u) != 0u || read_u32(boot + 36u) == 0u ||
        read_u32(boot + 44u) < 2u) {
        return FAT32_INVALID;
    }
    flags = read_u16(boot + 40u);
    if ((flags & 0x0080u) != 0u || (flags & 0x0081u) != 0u ||
        boot[510u] != 0x55u || boot[511u] != 0xAAu) {
        return FAT32_INVALID;
    }
    total16 = read_u16(boot + 19u);
    total = total16 != 0u ? total16 : read_u32(boot + 32u);
    reserved = read_u16(boot + 14u);
    fat_count = boot[16u];
    fat_size = read_u32(boot + 36u);
    if (total <= reserved || total > device->caps.sector_count ||
        fat_size > total || fat_count > (total - reserved) / fat_size) {
        return FAT32_OUT_OF_RANGE;
    }
    overhead = reserved + fat_count * fat_size;
    if (overhead >= total) {
        return FAT32_INVALID;
    }
    clusters = (total - overhead) / boot[13u];
    if (clusters <= 65524u || clusters > FAT32_MAX_CLUSTERS) {
        return FAT32_INVALID;
    }
    volume->geometry.bytes_per_sector = read_u16(boot + 11u);
    volume->geometry.sectors_per_cluster = boot[13u];
    volume->geometry.reserved_sectors = read_u16(boot + 14u);
    volume->geometry.fat_count = boot[16u];
    volume->geometry.sectors_per_fat = fat_size;
    volume->geometry.root_cluster = read_u32(boot + 44u);
    volume->geometry.total_sectors = total;
    volume->geometry.total_clusters = clusters;
    volume->geometry.data_sector = overhead;
    if (!valid_cluster(volume, volume->geometry.root_cluster)) {
        return FAT32_INVALID;
    }
    volume->device = device;
    volume->mounted = 1u;
    {
        uint32_t first;
        uint32_t media;
        uint32_t root_length;
        result = fat_entry(volume, 0u, &first, 0u);
        if (result != FAT32_OK) {
            volume->device = NULL;
            volume->mounted = 0u;
            return result;
        }
        result = fat_entry(volume, 1u, &media, 0u);
        if (result != FAT32_OK ||
            (first & 0x0FFFFF00u) != 0x0FFFFF00u ||
            (media & 0x0FFFFF00u) != 0x0FFFFF00u) {
            volume->device = NULL;
            volume->mounted = 0u;
            return result != FAT32_OK ? result : FAT32_INVALID;
        }
        result = fat32_chain_length(volume, volume->geometry.root_cluster,
                                    &root_length);
        if (result != FAT32_OK || root_length == 0u) {
            volume->device = NULL;
            volume->mounted = 0u;
            return result != FAT32_OK ? result : FAT32_BAD_CLUSTER;
        }
    }
    return FAT32_OK;
}

fat32_result fat32_unmount(fat32_volume *volume)
{
    fat32_result result;

    if (volume == NULL) {
        return FAT32_INVALID;
    }
    if (volume->mounted) {
        result = translate(block_device_flush(volume->device));
        if (result != FAT32_OK) {
            return result;
        }
    }
    volume->device = NULL;
    volume->mounted = 0u;
    return FAT32_OK;
}

int fat32_is_mounted(const fat32_volume *volume)
{
    return volume != NULL && volume->mounted != 0u;
}

fat32_result fat32_read_cluster(fat32_volume *volume, uint32_t cluster,
                                void *buffer, size_t size)
{
    uint32_t sector;

    if (!fat32_is_mounted(volume) || buffer == NULL ||
        !valid_cluster(volume, cluster) || size != cluster_size(volume)) {
        return FAT32_INVALID;
    }
    sector = volume->geometry.data_sector +
             (cluster - 2u) * volume->geometry.sectors_per_cluster;
    return read_sectors(volume, sector, volume->geometry.sectors_per_cluster,
                        (uint8_t *)buffer);
}

fat32_result fat32_write_cluster(fat32_volume *volume, uint32_t cluster,
                                 const void *buffer, size_t size)
{
    uint32_t sector;

    if (!fat32_is_mounted(volume) || buffer == NULL ||
        !valid_cluster(volume, cluster) || size != cluster_size(volume)) {
        return FAT32_INVALID;
    }
    if (volume->device->caps.read_only) {
        return FAT32_READ_ONLY;
    }
    sector = volume->geometry.data_sector +
             (cluster - 2u) * volume->geometry.sectors_per_cluster;
    return translate(block_device_write(volume->device, sector, buffer, size));
}

static fat32_result fat_entry(fat32_volume *volume, uint32_t cluster,
                              uint32_t *value, uint8_t write)
{
    uint32_t offset;
    uint32_t sector;
    uint32_t within;
    uint8_t sector_buffer[4096];
    uint32_t value_in_sector;
    uint32_t copy;
    fat32_result result;

    if (!fat32_is_mounted(volume) || cluster >= volume->geometry.total_clusters + 2u ||
        value == NULL) {
        return FAT32_INVALID;
    }
    offset = cluster * 4u;
    sector = volume->geometry.reserved_sectors +
             offset / volume->geometry.bytes_per_sector;
    within = offset % volume->geometry.bytes_per_sector;
    if (offset / volume->geometry.bytes_per_sector >=
        volume->geometry.sectors_per_fat) {
        return FAT32_OUT_OF_RANGE;
    }
    if (within + 4u > volume->geometry.bytes_per_sector) {
        return FAT32_UNSUPPORTED;
    }
    if (write && volume->device->caps.read_only) {
        return FAT32_READ_ONLY;
    }
    result = read_sectors(volume, sector, 1u, sector_buffer);
    if (result != FAT32_OK) {
        return result;
    }
    if (write) {
        for (copy = 0u; copy < volume->geometry.fat_count; ++copy) {
            uint32_t copy_sector = sector + copy * volume->geometry.sectors_per_fat;
            result = read_sectors(volume, copy_sector, 1u, sector_buffer);
            if (result != FAT32_OK) {
                return result;
            }
            write_u32(sector_buffer + within,
                      (read_u32(sector_buffer + within) & 0xF0000000u) |
                      (*value & 0x0FFFFFFFu));
            result = translate(block_device_write(volume->device, copy_sector,
                                                  sector_buffer,
                                                  volume->geometry.bytes_per_sector));
            if (result != FAT32_OK) {
                return result;
            }
        }
        return FAT32_OK;
    }
    value_in_sector = read_u32(sector_buffer + within) & 0x0FFFFFFFu;
    *value = value_in_sector;
    return FAT32_OK;
}

fat32_result fat32_chain_length(const fat32_volume *volume, uint32_t cluster,
                                uint32_t *length)
{
    uint32_t count = 0u;
    fat32_result result;

    if (!fat32_is_mounted(volume) || length == NULL) {
        return FAT32_INVALID;
    }
    *length = 0u;
    while (valid_cluster(volume, cluster)) {
        uint32_t value;
        if (++count > volume->geometry.total_clusters) {
            return FAT32_BAD_CLUSTER;
        }
        result = fat_entry((fat32_volume *)volume, cluster, &value, 0u);
        if (result != FAT32_OK) {
            return result;
        }
        if (value >= FAT32_EOC) {
            *length = count;
            return FAT32_OK;
        }
        if (!valid_cluster(volume, value) || value == FAT32_BAD) {
            return FAT32_BAD_CLUSTER;
        }
        cluster = value;
    }
    return FAT32_BAD_CLUSTER;
}

static fat32_result allocate_cluster(fat32_volume *volume, uint32_t *cluster)
{
    uint8_t zero[4096];
    uint32_t candidate;
    uint32_t sector;
    uint32_t i;

    for (i = 0u; i < sizeof(zero); ++i) {
        zero[i] = 0u;
    }

    for (candidate = 2u; candidate < volume->geometry.total_clusters + 2u;
         ++candidate) {
        uint32_t value = 0u;
        fat32_result result = fat_entry(volume, candidate, &value, 0u);
        if (result != FAT32_OK) {
            return result;
        }
        if (value == 0u) {
            sector = volume->geometry.data_sector +
                     (candidate - 2u) * volume->geometry.sectors_per_cluster;
            for (i = 0u; i < volume->geometry.sectors_per_cluster; ++i) {
                result = translate(block_device_write(volume->device, sector + i,
                                                      zero, volume->geometry.bytes_per_sector));
                if (result != FAT32_OK) {
                    return result;
                }
            }
            value = FAT32_EOC;
            result = fat_entry(volume, candidate, &value, 1u);
            if (result != FAT32_OK) {
                return result;
            }
            *cluster = candidate;
            return FAT32_OK;
        }
    }
    return FAT32_NO_SPACE;
}

static fat32_result release_chain(fat32_volume *volume, uint32_t cluster)
{
    uint32_t visited = 0u;

    while (valid_cluster(volume, cluster)) {
        uint32_t next;
        uint32_t value = 0u;
        fat32_result result;
        if (++visited > volume->geometry.total_clusters) {
            return FAT32_BAD_CLUSTER;
        }
        result = fat_entry(volume, cluster, &next, 0u);
        if (result != FAT32_OK) {
            return result;
        }
        if (next >= FAT32_EOC) {
            next = 0u;
        } else if (!valid_cluster(volume, next) || next == FAT32_BAD ||
                   next == cluster) {
            return FAT32_BAD_CLUSTER;
        }
        result = fat_entry(volume, cluster, &value, 1u);
        if (result != FAT32_OK) {
            return result;
        }
        cluster = next;
    }
    return FAT32_OK;
}

static int name_char_valid(char value)
{
    uint8_t c = (uint8_t)value;
    return c >= 0x20u && c != 0x7Fu && c != '"' && c != '*' && c != '+' &&
           c != ',' && c != '/' && c != ':' && c != ';' && c != '<' &&
           c != '=' && c != '>' && c != '?' && c != '[' && c != '\\' &&
           c != ']' && c != '|';
}

static char upper_ascii(char value)
{
    return value >= 'a' && value <= 'z' ? (char)(value - 'a' + 'A') : value;
}

static int normalize_name(const char *source, char name[FAT32_SHORT_NAME_LENGTH])
{
    uint32_t length = 0u;
    uint32_t dot = 0u;
    uint32_t i;
    uint32_t base_length;
    uint32_t extension_length;

    while (source[length] != '\0' && length < 12u) {
        if (!name_char_valid(source[length]) || source[length] == ' ') {
            return 0;
        }
        if (source[length] == '.') {
            if (dot != 0u) {
                return 0;
            }
            dot = length + 1u;
        }
        ++length;
    }
    if (length == 0u || length > FAT32_SHORT_NAME_LENGTH ||
        source[length] != '\0') {
        return 0;
    }
    if (dot == 0u) {
        if (length > 8u) {
            return 0;
        }
        for (i = 0u; i < FAT32_SHORT_NAME_LENGTH; ++i) {
            name[i] = i < length ? upper_ascii(source[i]) : ' ';
        }
        return 1;
    }
    base_length = dot - 1u;
    extension_length = length - dot;
    if (base_length == 0u || base_length > 8u || extension_length == 0u ||
        extension_length > 3u) {
        return 0;
    }
    for (i = 0u; i < FAT32_SHORT_NAME_LENGTH; ++i) {
        name[i] = ' ';
    }
    for (i = 0u; i < base_length; ++i) {
        name[i] = upper_ascii(source[i]);
    }
    for (i = 0u; i < extension_length; ++i) {
        name[8u + i] = upper_ascii(source[dot + i]);
    }
    return 1;
}

static int short_name_equal(const char *entry, const char *name)
{
    uint32_t i;
    for (i = 0u; i < FAT32_SHORT_NAME_LENGTH; ++i) {
        if (entry[i] != name[i]) {
            return 0;
        }
    }
    return 1;
}

typedef struct {
    char name[FAT32_SHORT_NAME_LENGTH];
    uint32_t sector;
    uint32_t offset;
    uint8_t found;
} directory_slot;

static fat32_result find_slot(fat32_volume *volume, const char *name,
                              directory_slot *slot)
{
    uint8_t buffer[4096];
    uint32_t cluster = volume->geometry.root_cluster;
    uint32_t visited = 0u;

    slot->found = 0u;
    slot->sector = 0u;
    slot->offset = 0u;
    while (valid_cluster(volume, cluster)) {
        uint32_t within;
        uint32_t next;
        fat32_result result;
        if (++visited > volume->geometry.total_clusters) {
            return FAT32_BAD_CLUSTER;
        }
        for (within = 0u; within < cluster_size(volume); within += 32u) {
            uint32_t cluster_offset = within % cluster_size(volume);
            uint32_t sector = volume->geometry.data_sector +
                (cluster - 2u) * volume->geometry.sectors_per_cluster +
                (cluster_offset / volume->geometry.bytes_per_sector);
            uint32_t entry_offset = cluster_offset % volume->geometry.bytes_per_sector;
            uint8_t *entry;
            if (entry_offset + 32u > volume->geometry.bytes_per_sector) {
                return FAT32_UNSUPPORTED;
            }
            result = read_sectors(volume, sector, 1u, buffer);
            if (result != FAT32_OK) {
                return result;
            }
            entry = buffer + entry_offset;
            if (entry[0] == FAT32_DIRECTORY_END) {
                if (name == NULL && !slot->found) {
                    slot->found = 1u;
                    slot->sector = sector;
                    slot->offset = entry_offset;
                    return FAT32_OK;
                }
                return slot->found ? FAT32_OK : FAT32_NO_ENTRY;
            }
            if (name != NULL && entry[11u] != FAT32_ATTR_LONG_NAME &&
                (entry[11u] & (FAT32_ATTR_VOLUME | FAT32_ATTR_DIRECTORY)) == 0u &&
                short_name_equal((char *)entry, name)) {
                slot->found = 1u;
                slot->sector = sector;
                slot->offset = entry_offset;
                return FAT32_OK;
            }
            if (name == NULL && !slot->found &&
                entry[0] == FAT32_DELETED &&
                entry[11u] != FAT32_ATTR_LONG_NAME) {
                slot->found = 1u;
                slot->sector = sector;
                slot->offset = entry_offset;
            }
        }
        result = fat_entry(volume, cluster, &next, 0u);
        if (result != FAT32_OK) {
            return result;
        }
        if (next >= FAT32_EOC) {
            return slot->found ? FAT32_OK : FAT32_NO_ENTRY;
        }
        if (!valid_cluster(volume, next) || next == FAT32_BAD) {
            return FAT32_BAD_CLUSTER;
        }
        cluster = next;
    }
    return slot->found ? FAT32_OK : FAT32_BAD_CLUSTER;
}

static fat32_result update_directory(fat32_volume *volume, directory_slot *slot,
                                     const char *name, uint32_t first,
                                     uint32_t size, uint8_t create)
{
    uint8_t buffer[4096];
    uint8_t *entry;
    fat32_result result = read_sectors(volume, slot->sector, 1u, buffer);

    if (result != FAT32_OK) {
        return result;
    }
    entry = buffer + slot->offset;
    if (create) {
        uint32_t i;
        for (i = 0u; i < FAT32_SHORT_NAME_LENGTH; ++i) {
            entry[i] = (uint8_t)name[i];
        }
        entry[11u] = 0x20u;
        entry[12u] = 0u;
        entry[13u] = 0u;
        write_u16(entry + 14u, 0u);
        write_u16(entry + 16u, 0u);
        write_u16(entry + 18u, 0u);
        write_u16(entry + 22u, 0u);
        write_u16(entry + 24u, 0u);
    }
    write_u16(entry + 26u, (uint16_t)first);
    write_u16(entry + 20u, (uint16_t)(first >> 16));
    write_u32(entry + 28u, size);
    return translate(block_device_write(volume->device, slot->sector, buffer,
                                        volume->geometry.bytes_per_sector));
}

fat32_result fat32_open(fat32_volume *volume, const char *name,
                        fat32_file *file, uint8_t create)
{
    char normalized[FAT32_SHORT_NAME_LENGTH];
    directory_slot slot;
    directory_slot free_slot;
    uint8_t buffer[4096];
    fat32_result result;

    if (!fat32_is_mounted(volume) || name == NULL || file == NULL ||
        !normalize_name(name, normalized)) {
        return FAT32_INVALID;
    }
    if (create && volume->device->caps.read_only) {
        return FAT32_READ_ONLY;
    }
    result = find_slot(volume, normalized, &slot);
    if (result != FAT32_OK && result != FAT32_NO_ENTRY) {
        return result;
    }
    file->volume = volume;
    file->first_cluster = 0u;
    file->size = 0u;
    file->position = 0u;
    file->readable = 1u;
    file->writable = create;
    file->created = 0u;
    file->old_cluster = 0u;
    file->directory_sector = slot.sector;
    file->directory_offset = (uint16_t)slot.offset;
    copy_bytes((uint8_t *)file->name, (const uint8_t *)normalized,
               FAT32_SHORT_NAME_LENGTH);
    file->name[FAT32_SHORT_NAME_LENGTH] = '\0';
    if (slot.found) {
        result = read_sectors(volume, slot.sector, 1u, buffer);
        if (result != FAT32_OK) {
            return result;
        }
        file->first_cluster = ((uint32_t)read_u16(buffer + slot.offset + 20u) << 16) |
                              read_u16(buffer + slot.offset + 26u);
        file->size = read_u32(buffer + slot.offset + 28u);
        if (create) {
            file->old_cluster = file->first_cluster;
            file->first_cluster = 0u;
            file->size = 0u;
        }
        return FAT32_OK;
    }
    if (!create) {
        return FAT32_NO_ENTRY;
    }
    result = find_slot(volume, NULL, &free_slot);
    if (result != FAT32_OK) {
        return result;
    }
    file->directory_sector = free_slot.sector;
    file->directory_offset = (uint16_t)free_slot.offset;
    file->created = 1u;
    return FAT32_OK;
}

/* Read-modify-write only the sectors touched by a file range. */
static fat32_result file_io(fat32_volume *volume, fat32_file *file,
                            uint8_t *data, size_t size, uint8_t write,
                            size_t *transferred)
{
    size_t done = 0u;
    *transferred = 0u;
    uint32_t sector_size = volume->geometry.bytes_per_sector;
    uint32_t cluster_bytes = cluster_size(volume);

    while (done < size && file->position < file->size) {
        uint32_t absolute = file->position;
        uint32_t within = absolute % sector_size;
        uint32_t cluster_offset = absolute % cluster_bytes;
        uint32_t sector_in_cluster = cluster_offset / sector_size;
        uint32_t cluster = file->first_cluster;
        uint32_t index = absolute / cluster_bytes;
        uint32_t current;
        uint32_t sector;
        size_t chunk = sector_size - within;
        uint8_t buffer[4096];
        fat32_result result;

        for (current = 0u; current < index; ++current) {
            uint32_t next;
            result = fat_entry(volume, cluster, &next, 0u);
            if (result != FAT32_OK || next >= FAT32_EOC ||
                !valid_cluster(volume, next)) {
                *transferred = done;
                return done == 0u ? FAT32_BAD_CLUSTER : FAT32_OK;
            }
            cluster = next;
        }
        if (chunk > size - done) {
            chunk = size - done;
        }
        if (chunk > file->size - file->position) {
            chunk = file->size - file->position;
        }
        sector = volume->geometry.data_sector +
                 (cluster - 2u) * volume->geometry.sectors_per_cluster +
                 sector_in_cluster;
        result = read_sectors(volume, sector, 1u, buffer);
        if (result != FAT32_OK) {
            *transferred = done;
            return done == 0u ? result : FAT32_OK;
        }
        if (write) {
            copy_bytes(buffer + within, data + done, chunk);
            result = translate(block_device_write(volume->device, sector, buffer,
                                                  sector_size));
        } else {
            copy_bytes(data + done, buffer + within, chunk);
            result = FAT32_OK;
        }
        if (result != FAT32_OK) {
            *transferred = done;
            return done == 0u ? result : FAT32_OK;
        }
        done += chunk;
        file->position += (uint32_t)chunk;
        if (write && file->position > file->size) {
            file->size = file->position;
        }
    }
    *transferred = done;
    return FAT32_OK;
}

size_t fat32_read(fat32_file *file, void *buffer, size_t size)
{
    if (file == NULL || !fat32_is_mounted(file->volume) || !file->readable ||
        buffer == NULL || size == 0u || file->position >= file->size) {
        return 0u;
    }
    {
        size_t transferred = 0u;
        (void)file_io(file->volume, file, (uint8_t *)buffer, size, 0u,
                      &transferred);
        return transferred;
    }
}

size_t fat32_write(fat32_file *file, const void *buffer, size_t size)
{
    size_t done = 0u;

    if (file == NULL || !fat32_is_mounted(file->volume) || !file->writable ||
        buffer == NULL || size == 0u) {
        return 0u;
    }
    while (done < size) {
        uint32_t index = file->position / cluster_size(file->volume);
        uint32_t cluster = file->first_cluster;
        uint32_t current;
        size_t remaining = size - done;
        for (current = 0u; current < index; ++current) {
            uint32_t next;
            fat32_result result = fat_entry(file->volume, cluster, &next, 0u);
            if (result != FAT32_OK) {
                return done;
            }
            if (next >= FAT32_EOC) {
                break;
            }
            if (!valid_cluster(file->volume, next)) {
                return done;
            }
            cluster = next;
        }
        if (current < index) {
            uint32_t next;
            fat32_result result = allocate_cluster(file->volume, &next);
            if (result != FAT32_OK) {
                return done;
            }
            result = fat_entry(file->volume, cluster, &next, 1u);
            if (result != FAT32_OK) {
                return done;
            }
            cluster = next;
        } else if (current == index && file->first_cluster == 0u) {
            fat32_result result = allocate_cluster(file->volume, &cluster);
            if (result != FAT32_OK) {
                return done;
            }
            file->first_cluster = cluster;
        }
        if (file->position >= file->size) {
            file->size = file->position + (uint32_t)(remaining > UINT32_MAX - file->position
                ? UINT32_MAX - file->position : remaining);
        }
        {
            size_t chunk = file->size - file->position;
            fat32_result result;
            if (chunk > remaining) {
                chunk = remaining;
            }
            result = file_io(file->volume, file, (uint8_t *)buffer + done, chunk, 1u,
                             &chunk);
            if (result != FAT32_OK) {
                return done;
            }
            done += chunk;
        }
    }
    return done;
}

fat32_result fat32_close(fat32_file *file)
{
    directory_slot slot;
    fat32_result result;

    if (file == NULL || !fat32_is_mounted(file->volume)) {
        return FAT32_INVALID;
    }
    if (!file->writable) {
        file->readable = 0u;
        return FAT32_OK;
    }
    slot.sector = file->directory_sector;
    slot.offset = file->directory_offset;
    slot.found = 1u;
    result = update_directory(file->volume, &slot, file->name,
                              file->first_cluster, file->position, file->created);
    if (result != FAT32_OK) {
        return result;
    }
    if (file->old_cluster != 0u) {
        result = release_chain(file->volume, file->old_cluster);
        if (result != FAT32_OK) {
            return result;
        }
        file->old_cluster = 0u;
    }
    file->writable = 0u;
    file->readable = 0u;
    return translate(block_device_flush(file->volume->device));
}

fat32_result fat32_enumerate(fat32_volume *volume, fat32_visit_fn visit,
                             void *context)
{
    uint8_t buffer[4096];
    uint32_t cluster = volume != NULL ? volume->geometry.root_cluster : 0u;
    uint32_t visited = 0u;

    if (!fat32_is_mounted(volume) || visit == NULL) {
        return FAT32_INVALID;
    }
    while (valid_cluster(volume, cluster)) {
        uint32_t within;
        uint32_t next;
        fat32_result result;
        if (++visited > volume->geometry.total_clusters) {
            return FAT32_BAD_CLUSTER;
        }
        for (within = 0u; within < cluster_size(volume); within += 32u) {
            uint32_t sector = volume->geometry.data_sector +
                (cluster - 2u) * volume->geometry.sectors_per_cluster +
                (within / volume->geometry.bytes_per_sector);
            uint32_t entry_offset = within % volume->geometry.bytes_per_sector;
            uint8_t *entry;
            fat32_entry item;
            uint32_t i;
            result = read_sectors(volume, sector, 1u, buffer);
            if (result != FAT32_OK) {
                return result;
            }
            entry = buffer + entry_offset;
            if (entry[0] == FAT32_DIRECTORY_END) {
                return FAT32_OK;
            }
            if (entry[0] == FAT32_DELETED || entry[0] == 0x05u ||
                entry[11u] == FAT32_ATTR_LONG_NAME) {
                continue;
            }
            for (i = 0u; i < FAT32_SHORT_NAME_LENGTH; ++i) {
                item.name[i] = (char)entry[i];
            }
            item.name[FAT32_SHORT_NAME_LENGTH] = '\0';
            item.attributes = entry[11u];
            item.first_cluster = ((uint32_t)read_u16(entry + 20u) << 16) |
                                 read_u16(entry + 26u);
            item.size = read_u32(entry + 28u);
            result = visit(&item, context);
            if (result != FAT32_OK) {
                return result;
            }
        }
        result = fat_entry(volume, cluster, &next, 0u);
        if (result != FAT32_OK) {
            return result;
        }
        if (next >= FAT32_EOC) {
            return FAT32_OK;
        }
        if (!valid_cluster(volume, next) || next == FAT32_BAD) {
            return FAT32_BAD_CLUSTER;
        }
        cluster = next;
    }
    return FAT32_BAD_CLUSTER;
}
