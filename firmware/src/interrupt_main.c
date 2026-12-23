#include "interrupt.h"

volatile uint32_t irq_ticks;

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

void timer_isr(void)
{
    ++irq_ticks;
    REG32(EM10_TIMER_IST) = 1u;
    REG32(EM10_GICR(EM10_IRQ_LEVEL1_GROUP)) =
        (REG32(EM10_GICR(EM10_IRQ_LEVEL1_GROUP)) & 0xFF00u) | 1u;
}

int interrupt_main(void)
{
    extern void irq_vector1(void);

    uart_puts("EM10-OpenFW " EM10_VERSION " interrupts\n");
    uart_puts("irq init\n");

    REG32(EM10_IVAR_BASE) = (uint32_t)&irq_vector1 & 0xFFFF0000u;
    REG32(EM10_IVAR(EM10_IRQ_LEVEL1)) = (uint32_t)&irq_vector1 & 0xFFFFu;
    REG32(EM10_GICR(EM10_IRQ_LEVEL1_GROUP)) =
        (EM10_IRQ_LEVEL1 << 12) | (1u << 8);
    REG32(EM10_CPU0_BLOCK + 4u * EM10_IRQ_TIMER1) = 1u << EM10_IRQ_LEVEL1;

    REG32(EM10_TIMER_CMP(1u)) = 99u;
    REG32(EM10_TIMER_IST) = 1u;
    REG32(EM10_TIMER_IEN) = 1u;
    REG32(EM10_TIMER_CTRL(1u)) = EM10_TIMER_RESET | EM10_TIMER_RUN;

    irq_enable();
    while (irq_ticks < 5u) {
    }
    irq_disable();
    REG32(EM10_TIMER_CTRL(1u)) = 0u;
    uart_puts("irq OK\n");
    return 0;
}
