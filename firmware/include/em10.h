#ifndef EM10_H
#define EM10_H

#include <stdint.h>

#define REG32(address) (*(volatile uint32_t *)(address))
#define REG8(address) (*(volatile uint8_t *)(address))

#define EM10_UART_TXD 0x98700018u
#define EM10_TIMER_COUNTDOWN 0x98900050u
#define EM10_CPUM 0x8040u
#define EM10_CPUM_HALT 0x8u
#define EM10_RESULT 0x8044u

#ifndef EM10_VERSION
#define EM10_VERSION "0.1.0-dev"
#endif

int firmware_main(void);

#endif
