#include "capture.h"
#include "em10.h"
#include "fat32.h"
#include "sd_controller.h"
#include "text.h"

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

static void uart_putc(char value)
{
    REG8(EM10_UART_TXD) = (uint8_t)value;
}

static void uart_puts(const char *text)
{
    while (*text != '\0') {
        if (*text == '\n') {
            uart_putc('\r');
        }
        uart_putc(*text);
        ++text;
    }
}

static void zero_memory(void *buffer, size_t size)
{
    uint8_t *bytes = (uint8_t *)buffer;
    size_t index;

    for (index = 0u; index < size; ++index) {
        bytes[index] = 0u;
    }
}

int storage_profile_main(void)
{
    static block_device device;

    uart_puts("EM10-OpenFW " EM10_VERSION " storage\n");
    zero_memory(&device, sizeof(device));
    if (sd_controller_init(&device) != BLOCK_DEVICE_EVIDENCE_MISSING) {
        uart_puts("sd controller FAIL\n");
        return 1;
    }
    uart_puts("sd controller=evidence-missing\n");
    uart_puts("storage boundary OK\n");
    uart_puts("halt\n");
    return 0;
}
