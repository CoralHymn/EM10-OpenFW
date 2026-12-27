#include "boot.h"
#include "em10.h"

#ifndef EM10_PROFILE_NAME
#define EM10_PROFILE_NAME "unknown"
#endif

#define BOOT_MEMORY_TEST_BYTES 0x100u

extern volatile uint32_t data_start[];
extern volatile uint32_t data_end[];
extern volatile uint32_t bss_start[];
extern volatile uint32_t bss_end[];
extern volatile uint8_t stack_start[];
extern volatile uint8_t stack_top[];
extern volatile uint32_t boot_memory_test_start[];
extern volatile uint32_t boot_memory_test_end[];

Em10BootInfo em10_boot_info;

static volatile uint32_t boot_data_probe = 0xE110B007u;
static volatile uint32_t boot_bss_probe;

#ifdef EM10_BOOT_PROFILE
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

static void uart_hex32(uint32_t value)
{
    static const char digits[] = "0123456789ABCDEF";
    int index;

    for (index = 7; index >= 0; --index) {
        uart_putc(digits[(value >> (index * 4)) & 0x0Fu]);
    }
}
#define BOOT_LOG uart_puts
#define BOOT_PUTC uart_putc
#define BOOT_HEX32 uart_hex32
#else
#define BOOT_LOG(text) ((void)0)
#define BOOT_PUTC(value) ((void)0)
#define BOOT_HEX32(value) ((void)0)
#endif

const char *em10_reset_cause_name(uint32_t cause)
{
    switch (cause) {
    case EM10_RESET_COLD:
        return "cold";
    case EM10_RESET_WARM:
        return "warm";
    case EM10_RESET_WATCHDOG:
        return "watchdog";
    default:
        return "unknown";
    }
}

static uint32_t normalize_reset_cause(uint32_t cause)
{
    if (cause == EM10_RESET_COLD || cause == EM10_RESET_WARM || cause == EM10_RESET_WATCHDOG) {
        return cause;
    }
    return EM10_RESET_UNKNOWN;
}

#ifdef EM10_BOOT_PROFILE
static int memory_selftest(uint32_t *bad_address)
{
    static const uint32_t patterns[] = {
        0x00000000u,
        0xFFFFFFFFu,
        0xAAAAAAAAu,
        0x55555555u,
        0x12345678u,
        0x87654321u,
    };
    volatile uint32_t *words = boot_memory_test_start;
    uint32_t count = (uint32_t)(boot_memory_test_end - boot_memory_test_start);
    uint32_t pattern_index;
    uint32_t index;

    if (count == 0u || count > BOOT_MEMORY_TEST_BYTES / 4u) {
        *bad_address = (uint32_t)(uintptr_t)boot_memory_test_start;
        return 1;
    }

    for (pattern_index = 0; pattern_index < sizeof(patterns) / sizeof(patterns[0]); ++pattern_index) {
        uint32_t pattern = patterns[pattern_index];
        for (index = 0; index < count; ++index) {
            words[index] = pattern;
        }
        for (index = 0; index < count; ++index) {
            if (words[index] != pattern) {
                *bad_address = (uint32_t)(uintptr_t)&words[index];
                return 1;
            }
        }
    }

    for (index = 0; index < count; ++index) {
        uint32_t selected;
        uint32_t probe;

        for (selected = 0; selected < count; ++selected) {
            words[selected] = 0u;
        }
        probe = 0x01010101u * (index + 1u);
        words[index] = probe;
        for (selected = 0; selected < count; ++selected) {
            uint32_t expected = selected == index ? probe : 0u;
            if (words[selected] != expected) {
                *bad_address = (uint32_t)(uintptr_t)&words[selected];
                return 1;
            }
        }
    }

    for (index = 0; index < count; ++index) {
        words[index] = 0u;
    }
    return 0;
}
#endif

int em10_boot_prepare(uint32_t reset_cause)
{
    uint32_t stack_base = (uint32_t)(uintptr_t)stack_start;
    uint32_t stack_limit = (uint32_t)(uintptr_t)stack_top;
#ifdef EM10_BOOT_PROFILE
    uint32_t bad_address = 0u;
#endif

    em10_boot_info.abi_version = EM10_BOOT_ABI_VERSION;
    em10_boot_info.reset_cause = normalize_reset_cause(reset_cause);
    em10_boot_info.data_start = (uint32_t)(uintptr_t)data_start;
    em10_boot_info.data_end = (uint32_t)(uintptr_t)data_end;
    em10_boot_info.bss_start = (uint32_t)(uintptr_t)bss_start;
    em10_boot_info.bss_end = (uint32_t)(uintptr_t)bss_end;
    em10_boot_info.stack_start = stack_base;
    em10_boot_info.stack_top = stack_limit;
    em10_boot_info.memory_test_start = (uint32_t)(uintptr_t)boot_memory_test_start;
    em10_boot_info.memory_test_end = (uint32_t)(uintptr_t)boot_memory_test_end;

    BOOT_LOG("boot begin\n");
    BOOT_LOG("boot version=" EM10_VERSION "\n");
    BOOT_LOG("boot profile=" EM10_PROFILE_NAME "\n");
    BOOT_LOG("boot reset=");
    BOOT_LOG(em10_reset_cause_name(em10_boot_info.reset_cause));
    BOOT_PUTC('\n');

    if (boot_data_probe != 0xE110B007u) {
        BOOT_LOG("boot data=FAIL\n");
        return EM10_BOOT_ERROR_DATA;
    }
    BOOT_LOG("boot data=OK\n");

    if (boot_bss_probe != 0u) {
        BOOT_LOG("boot bss=FAIL\n");
        return EM10_BOOT_ERROR_BSS;
    }
    BOOT_LOG("boot bss=OK\n");

    if (stack_limit <= stack_base || (stack_limit & 7u) != 0u ||
        (stack_limit - stack_base) < 16u) {
        BOOT_LOG("boot stack=FAIL\n");
        return EM10_BOOT_ERROR_STACK;
    }
    BOOT_LOG("boot stack=OK\n");

#ifdef EM10_BOOT_PROFILE
    if (memory_selftest(&bad_address) != 0) {
        BOOT_LOG("boot memory=FAIL address=0x");
        BOOT_HEX32(bad_address);
        BOOT_PUTC('\n');
        return EM10_BOOT_ERROR_MEMORY;
    }
    BOOT_LOG("boot memory=OK\n");
    BOOT_LOG("boot ready\n");
#endif
    return EM10_BOOT_OK;
}
