#include "em10.h"

#if defined(EM10_CAMERA_PROFILE)
#include "camera.h"
#elif defined(EM10_INTERRUPT_PROFILE)
#include "interrupt.h"
#elif defined(EM10_STORAGE_PROFILE)
int storage_profile_main(void);
#elif defined(EM10_HARDWARE_PROFILE)
int hardware_main(void);
#else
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

static int integer_selftest(void)
{
    volatile uint32_t left = 0x12345678u;
    volatile uint32_t right = 0x0F0F0F0Fu;

    if ((left ^ right) != 0x1D3B5977u) {
        return 1;
    }
    if ((left + right) != 0x21436587u) {
        return 2;
    }
    if ((left - right) != 0x03254769u) {
        return 3;
    }
    return 0;
}

static void timer_selftest(void)
{
    REG32(EM10_TIMER_COUNTDOWN) = 0x1000u;
    while (REG32(EM10_TIMER_COUNTDOWN) != 0u) {
    }
}
#endif

int firmware_main(void)
{
#if defined(EM10_CAMERA_PROFILE)
    return camera_main();
#elif defined(EM10_INTERRUPT_PROFILE)
    return interrupt_main();
#elif defined(EM10_STORAGE_PROFILE)
    return storage_profile_main();
#elif defined(EM10_HARDWARE_PROFILE)
    return hardware_main();
#else
    int result;

    uart_puts("EM10-OpenFW " EM10_VERSION "\n");
    uart_puts("protocol EMFW/1\n");

    result = integer_selftest();
    if (result != 0) {
        uart_puts("selftest FAIL\n");
        return result;
    }

    uart_puts("selftest OK\n");
    timer_selftest();
    uart_puts("timer OK\n");
    uart_puts("halt\n");
    return 0;
#endif
}
