#ifndef EM10_INTERRUPT_H
#define EM10_INTERRUPT_H

#include <stdint.h>

#include "em10.h"

#define EM10_IVAR(level) (0x8000u + 4u * (level))
#define EM10_IVAR_BASE 0x801Cu
#define EM10_GICR(group) (0x8900u + 4u * (group))
#define EM10_IAGR 0x8A00u
#define EM10_CPU0_BLOCK 0x99200000u

#define EM10_TIMER_BASE 0x98900000u
#define EM10_TIMER_CTRL(channel) (EM10_TIMER_BASE + 4u * (channel))
#define EM10_TIMER_CMP(channel) (EM10_TIMER_BASE + 0x28u + 4u * (channel))
#define EM10_TIMER_CNT(channel) (EM10_TIMER_BASE + 0x50u + 4u * (channel))
#define EM10_TIMER_IEN (EM10_TIMER_BASE + 0x78u)
#define EM10_TIMER_IST (EM10_TIMER_BASE + 0x7Cu)

#define EM10_TIMER_RUN 0x80u
#define EM10_TIMER_RESET 0x40u
#define EM10_TIMER_IRQ(channel) (57u + (channel))

#define EM10_IRQ_LEVEL1_GROUP 17u
#define EM10_IRQ_LEVEL1 1u
#define EM10_IRQ_TIMER1 EM10_TIMER_IRQ(1u)

void irq_enable(void);
void irq_disable(void);
int interrupt_main(void);

#endif
