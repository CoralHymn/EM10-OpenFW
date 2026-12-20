#include "em10.h"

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

    if ((left ^ right) != 0x1D3B5A77u) {
        return 1;
    }
    if ((left + right) != 0x21446587u) {
        return 2;
    }
    if ((left - right) != 0x03256669u) {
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

int firmware_main(void)
{
    int result;

    uart_puts("EM10-OpenFW 0.0.1-dev\n");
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
}
