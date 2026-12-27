#include "em10.h"
#include "hardware.h"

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

int hardware_main(void)
{
    hw_driver_id_t driver;

    uart_puts("EM10-OpenFW " EM10_VERSION " hardware\n");
    for (driver = HW_DRIVER_SD; driver < HW_DRIVER_COUNT; ++driver) {
        if (hw_driver_init(driver, NULL) != HW_ERR_EVIDENCE_MISSING) {
            uart_puts("hardware boundary FAIL\n");
            return 1;
        }
        uart_puts(hw_driver_name(driver));
        uart_puts("=evidence-missing\n");
    }
    uart_puts("hardware boundary OK\n");
    uart_puts("halt\n");
    return 0;
}
