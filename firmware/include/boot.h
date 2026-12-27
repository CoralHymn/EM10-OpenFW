#ifndef EM10_BOOT_H
#define EM10_BOOT_H

#include <stdint.h>

#define EM10_BOOT_ABI_VERSION 1u

#define EM10_RESET_UNKNOWN 0u
#define EM10_RESET_COLD 1u
#define EM10_RESET_WARM 2u
#define EM10_RESET_WATCHDOG 3u

#define EM10_BOOT_OK 0
#define EM10_BOOT_ERROR_DATA 1
#define EM10_BOOT_ERROR_BSS 2
#define EM10_BOOT_ERROR_STACK 3
#define EM10_BOOT_ERROR_MEMORY 4

typedef struct {
    uint32_t abi_version;
    uint32_t reset_cause;
    uint32_t data_start;
    uint32_t data_end;
    uint32_t bss_start;
    uint32_t bss_end;
    uint32_t stack_start;
    uint32_t stack_top;
    uint32_t memory_test_start;
    uint32_t memory_test_end;
} Em10BootInfo;

extern Em10BootInfo em10_boot_info;

const char *em10_reset_cause_name(uint32_t cause);
int em10_boot_prepare(uint32_t reset_cause);

#endif
